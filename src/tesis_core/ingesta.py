"""Ingesta: PDF -> texto por página -> anonimización -> SQLite.

Motores de extracción:
  rapido  (por defecto) pypdfium2: texto digital, muy rápido. Ideal para los PDF de Geo Salud.
  docling              Docling: mejor con tablas y PDFs escaneados (OCR), bastante más lento.
"""
from __future__ import annotations

import csv
import unicodedata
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


def _leer_claves(r: Rutas) -> dict[str, dict]:
    if not r.claves.exists():
        return {}
    with r.claves.open(encoding="utf-8") as f:
        return {fila["archivo"]: fila for fila in csv.DictReader(f)}


def _escribir_claves(r: Rutas, claves: dict[str, dict]) -> None:
    campos = ["id", "archivo", "nombre_detectado", "documento_detectado", "anio_referencia"]
    with r.claves.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=campos)
        w.writeheader()
        for fila in sorted(claves.values(), key=lambda x: x["id"]):
            w.writerow({k: fila.get(k, "") for k in campos})


def ingestar(r: Rutas, carpeta: Path | None = None, motor: str = "rapido", rehacer: bool = False,
             progreso=print) -> list[dict]:
    """Procesa todos los PDF de la carpeta (por defecto la de originales). Devuelve un resumen SIN datos personales."""
    carpeta = Path(carpeta or r.originales).expanduser()
    pdfs = sorted(p for p in carpeta.iterdir() if p.suffix.lower() == ".pdf")
    if not pdfs:
        raise FileNotFoundError(f"No hay PDF en {carpeta}")
    cfg = Config.cargar(r.anonimizacion)
    claves = _leer_claves(r)
    usados = {int(c["id"]) for c in claves.values()}
    con = db.conectar(r)
    ya = {f["id"] for f in con.execute("SELECT id FROM pacientes")}
    resumen = []
    try:
        for pdf in pdfs:
            if pdf.name in claves:
                pid = claves[pdf.name]["id"]
            else:
                n = max(usados, default=0) + 1
                usados.add(n)
                pid = f"{n:03d}"
            if pid in ya and not rehacer:
                resumen.append({"paciente": pid, "resultado": "ya ingresado"})
                continue
            res = anonimizar(extraer_paginas(pdf, motor), cfg)
            db.guardar_paciente(con, pid, res.paginas, res.estado)
            claves[pdf.name] = {
                "id": pid, "archivo": pdf.name,
                "nombre_detectado": res.identidad.nombre_completo,
                "documento_detectado": " ".join(sorted(res.identidad.documentos)),
                "anio_referencia": res.identidad.referencia.year if res.identidad.referencia else "",
            }
            _escribir_claves(r, claves)
            item = {"paciente": pid, "paginas": len(res.paginas), "anonimizacion": res.estado,
                    "restos": res.restos, "nombre_detectado": bool(res.identidad.nombres),
                    "dia0_detectado": res.identidad.referencia is not None}
            resumen.append(item)
            progreso(f"Paciente {pid}: {len(res.paginas)} páginas, anonimización {res.estado}")
    finally:
        con.close()
    return resumen
