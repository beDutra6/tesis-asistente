"""Ingesta: PDF -> texto por página -> anonimización -> SQLite.

Motores de extracción:
  rapido  (por defecto) pypdfium2: texto digital, muy rápido. Ideal para los PDF de Geo Salud.
  docling              Docling: mejor con tablas y PDFs escaneados (OCR), bastante más lento.

Cómo se arman los pacientes a partir de la carpeta de originales:
  - Cada subcarpeta es un paciente: se unen todos sus PDF en una sola historia.
  - Los PDF sueltos con el mismo nombre base son un paciente: "Historia.pdf" + "Historia (DO).pdf"
    (lo que va entre paréntesis al final del nombre indica una parte, como la descripción operatoria).
  - Primero va el archivo principal (sin paréntesis, o el más grande) y después las partes.
  - Las referencias no se ingresan: la subcarpeta "referencias" y los archivos cuyo nombre empieza con
    "registro" (por ejemplo, un registro de complicaciones hecho a mano para comparar).
"""
from __future__ import annotations

import csv
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path

from . import db
from .anonimizar import Config, anonimizar
from .vault import Rutas


def extraer_paginas(pdf: Path, motor: str = "rapido") -> list[str]:
    if motor == "docling":
        return _docling(pdf)
    import pypdfium2 as pdfium

    doc = pdfium.PdfDocument(str(pdf))
    try:
        paginas = []
        for i in range(len(doc)):
            tp = doc[i].get_textpage()
            paginas.append(tp.get_text_range().replace("\r\n", "\n").replace("\r", "\n"))
        return [unicodedata.normalize("NFC", p) for p in paginas]
    finally:
        doc.close()


def _docling(pdf: Path) -> list[str]:
    try:
        from docling.document_converter import DocumentConverter
    except ImportError as e:
        raise RuntimeError("Docling no está instalado. Instalá con: pip install 'tesis-asistente[docling]'") from e
    documento = DocumentConverter().convert(str(pdf)).document
    return [unicodedata.normalize("NFC", documento.export_to_markdown(page_no=n))
            for n in sorted(documento.pages)]


CARPETA_REFERENCIAS = "referencias"
PREFIJOS_REFERENCIA = ("registro",)
_SUFIJO_PARTE = re.compile(r"\s*\([^()]*\)\s*$")


def _plano(t: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", t) if unicodedata.category(c) != "Mn").lower().strip()


def _es_pdf(p: Path) -> bool:
    return p.is_file() and p.suffix.lower() == ".pdf"


def es_referencia(pdf: Path) -> bool:
    return _plano(pdf.stem).startswith(PREFIJOS_REFERENCIA)


def _es_parte(pdf: Path) -> bool:
    return bool(_SUFIJO_PARTE.search(pdf.stem))


def _ordenar(pdfs: list[Path]) -> list[Path]:
    """Principal primero (sin paréntesis; entre iguales, el más grande), después las partes por nombre."""
    return sorted(pdfs, key=lambda p: (_es_parte(p), -p.stat().st_size, p.name.lower()))


@dataclass
class Grupo:
    clave: str          # identifica al paciente en claves.csv
    archivos: list[Path]

    @property
    def nombres(self) -> str:
        return " + ".join(p.name for p in self.archivos)


def agrupar(carpeta: Path) -> tuple[list[Grupo], int]:
    """Arma un grupo de PDF por paciente. Devuelve (grupos, cantidad de referencias que no se ingresan)."""
    grupos: list[Grupo] = []
    referencias = 0
    sueltos: dict[str, list[Path]] = {}
    for item in sorted(carpeta.iterdir(), key=lambda p: p.name.lower()):
        if item.is_dir():
            pdfs = [p for p in item.iterdir() if _es_pdf(p)]
            if _plano(item.name) == CARPETA_REFERENCIAS:
                referencias += len(pdfs)
                continue
            propios = [p for p in pdfs if not es_referencia(p)]
            referencias += len(pdfs) - len(propios)
            if propios:
                grupos.append(Grupo(item.name + "/", _ordenar(propios)))
        elif _es_pdf(item):
            if es_referencia(item):
                referencias += 1
            else:
                base = _plano(_SUFIJO_PARTE.sub("", item.stem))
                sueltos.setdefault(base, []).append(item)
    for pdfs in sueltos.values():
        pdfs = _ordenar(pdfs)
        grupos.append(Grupo(pdfs[0].name, pdfs))
    grupos.sort(key=lambda g: g.clave.lower())
    return grupos, referencias


def _leer_claves(r: Rutas) -> dict[str, dict]:
    if not r.claves.exists():
        return {}
    with r.claves.open(encoding="utf-8") as f:
        return {(fila.get("grupo") or fila["archivo"]): fila for fila in csv.DictReader(f)}


def _escribir_claves(r: Rutas, claves: dict[str, dict]) -> None:
    campos = ["id", "grupo", "archivo", "nombre_detectado", "documento_detectado", "anio_referencia"]
    with r.claves.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=campos)
        w.writeheader()
        for fila in sorted(claves.values(), key=lambda x: x["id"]):
            w.writerow({k: fila.get(k, "") for k in campos})


def ingestar(r: Rutas, carpeta: Path | None = None, motor: str = "rapido", rehacer: bool = False,
             progreso=print) -> list[dict]:
    """Procesa los PDF de la carpeta (por defecto la de originales), un paciente por grupo (ver arriba).
    Devuelve un resumen SIN datos personales."""
    carpeta = Path(carpeta or r.originales).expanduser()
    grupos, referencias = agrupar(carpeta)
    if not grupos:
        raise FileNotFoundError(f"No hay PDF de historias en {carpeta}")
    if referencias:
        progreso(f"{referencias} archivo(s) de referencia sin ingresar (carpeta '{CARPETA_REFERENCIAS}' "
                 f"o nombre que empieza con 'registro').")
    cfg = Config.cargar(r.anonimizacion)
    claves = _leer_claves(r)
    usados = {int(c["id"]) for c in claves.values()}
    con = db.conectar(r)
    ya = {f["id"] for f in con.execute("SELECT id FROM pacientes")}
    resumen = []
    try:
        for g in grupos:
            anterior = claves.get(g.clave)
            if anterior:
                pid = anterior["id"]
            else:
                n = max(usados, default=0) + 1
                usados.add(n)
                pid = f"{n:03d}"
            cambiaron = bool(anterior) and anterior.get("archivo") != g.nombres
            if pid in ya and not rehacer and not cambiaron:
                resumen.append({"paciente": pid, "resultado": "ya ingresado"})
                continue
            paginas: list[str] = []
            for pdf in g.archivos:
                paginas.extend(extraer_paginas(pdf, motor))
            res = anonimizar(paginas, cfg)
            db.guardar_paciente(con, pid, res.paginas, res.estado)
            claves[g.clave] = {
                "id": pid, "grupo": g.clave, "archivo": g.nombres,
                "nombre_detectado": res.identidad.nombre_completo,
                "documento_detectado": " ".join(sorted(res.identidad.documentos)),
                "anio_referencia": res.identidad.referencia.year if res.identidad.referencia else "",
            }
            _escribir_claves(r, claves)
            item = {"paciente": pid, "archivos": len(g.archivos), "paginas": len(res.paginas),
                    "anonimizacion": res.estado, "restos": res.restos,
                    "nombre_detectado": bool(res.identidad.nombres),
                    "dia0_detectado": res.identidad.referencia is not None}
            if cambiaron and pid in ya:
                item["aviso"] = "cambiaron los archivos: revisar las páginas citadas en variables ya cargadas"
            resumen.append(item)
            partes = f" ({len(g.archivos)} archivos)" if len(g.archivos) > 1 else ""
            progreso(f"Paciente {pid}: {len(res.paginas)} páginas{partes}, anonimización {res.estado}"
                     + (" — cambiaron los archivos, revisar páginas citadas" if "aviso" in item else ""))
    finally:
        con.close()
    return resumen
