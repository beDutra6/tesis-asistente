"""Ingesta: PDF -> texto por página -> anonimización -> SQLite.

Motores de extracción:
  rapido  (por defecto) pypdfium2: texto digital, muy rápido. Ideal para los PDF de Geo Salud.
  docling              Docling: mejor con tablas y PDFs escaneados (OCR), bastante más lento.

Cómo se arman los pacientes a partir de la carpeta de originales:
  - Cada subcarpeta es un paciente: se unen todos sus PDF en una sola historia.
  - Los PDF sueltos con el mismo nombre base son un paciente: "Historia.pdf" + "Historia (DO).pdf"
    (lo que va entre paréntesis al final del nombre indica una parte, como la descripción operatoria).
    Un paréntesis solo con números, como "(1)", NO es una parte: es el duplicado que pone el navegador al
    descargar otro archivo con el mismo nombre, o sea otro paciente.
  - Antes de unir, se compara el nombre y el documento detectados en cada PDF. Si no coinciden, no se unen:
    cada PDF entra como un paciente aparte, marcado con anonimización "revisar".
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
from .anonimizar import VERSION_ANONIMIZACION, Config, Identidad, anonimizar, detectar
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
_SUFIJO_PARTE = re.compile(r"\s*\((?!\s*\d+\s*\))[^()]*\)\s*$")  # "(DO)" sí; "(1)" no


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


def _clave_separada(g: Grupo, pdf: Path) -> str:
    return f"{g.clave}#{pdf.name}"


def _palabras(nombre: str) -> set[str]:
    return set(re.findall(r"[a-zñ']{3,}", _plano(nombre)))


def _misma_persona(a: Identidad, b: Identidad) -> bool:
    """Falso solo si ambos PDF traen el dato y no coincide. Si a uno le falta (ej. una descripción operatoria
    sin encabezado), no hay con qué comparar y se acepta."""
    if a.documentos and b.documentos and not (a.documentos & b.documentos):
        return False
    na, nb = _palabras(a.nombre_completo), _palabras(b.nombre_completo)
    if na and nb and not (na & nb):
        return False
    return True


def _leer_claves(r: Rutas) -> dict[str, dict]:
    if not r.claves.exists():
        return {}
    with r.claves.open(encoding="utf-8") as f:
        return {(fila.get("grupo") or fila["archivo"]): fila for fila in csv.DictReader(f)}


def _escribir_claves(r: Rutas, claves: dict[str, dict]) -> None:
    campos = ["id", "grupo", "archivo", "nombre_detectado", "documento_detectado", "anio_referencia",
              "version_anonimizacion"]
    with r.claves.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=campos)
        w.writeheader()
        for fila in sorted(claves.values(), key=lambda x: x["id"]):
            w.writerow({k: fila.get(k, "") for k in campos})


def _nuevo_id(usados: set[int]) -> str:
    n = max(usados, default=0) + 1
    usados.add(n)
    return f"{n:03d}"


def _fila(pid: str, grupo: str, archivo: str, res) -> dict:
    return {"id": pid, "grupo": grupo, "archivo": archivo,
            "nombre_detectado": res.identidad.nombre_completo,
            "documento_detectado": " ".join(sorted(res.identidad.documentos)),
            "anio_referencia": res.identidad.referencia.year if res.identidad.referencia else "",
            "version_anonimizacion": VERSION_ANONIMIZACION}


AVISO_SEPARADOS = ("archivos agrupados como un mismo paciente pero con nombre o documento distintos: "
                   "se ingresaron por separado; revisar a qué paciente corresponde cada uno")


def _ingresar_separados(r: Rutas, con, g: Grupo, paginas_por: list[list[str]], cfg, claves: dict,
                        usados: set[int]) -> list[dict]:
    """Cada PDF del grupo como un paciente aparte, marcado 'revisar'."""
    salida = []
    for pdf, pp in zip(g.archivos, paginas_por):
        k = _clave_separada(g, pdf)
        pid = claves[k]["id"] if k in claves else _nuevo_id(usados)
        res = anonimizar(pp, cfg)
        db.guardar_paciente(con, pid, res.paginas, "revisar")
        claves[k] = _fila(pid, k, pdf.name, res)
        salida.append({"paciente": pid, "archivos": 1, "paginas": len(res.paginas), "anonimizacion": "revisar",
                       "restos": res.restos, "nombre_detectado": bool(res.identidad.nombres),
                       "dia0_detectado": res.identidad.referencia is not None, "aviso": AVISO_SEPARADOS})
    # si antes se había ingresado unido, esa fila ya no corresponde
    viejo = claves.pop(g.clave, None)
    if viejo and viejo["id"] not in {c["id"] for c in claves.values()}:
        con.execute("DELETE FROM paginas WHERE paciente=?", (viejo["id"],))
        con.execute("DELETE FROM paginas_fts WHERE paciente=?", (viejo["id"],))
        con.execute("UPDATE pacientes SET anonimizacion='revisar', nota=? WHERE id=?",
                    ("historia separada en otros pacientes por identidades distintas", viejo["id"]))
        con.commit()
    _escribir_claves(r, claves)
    return salida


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
    # los que quedaron en "revisar" se vuelven a procesar solos (por si se ajustó la anonimización)
    a_revisar = {f["id"] for f in con.execute("SELECT id FROM pacientes WHERE anonimizacion='revisar'")}
    resumen = []
    try:
        for g in grupos:
            separadas = [_clave_separada(g, p) for p in g.archivos] if len(g.archivos) > 1 else []
            if separadas and all(k in claves for k in separadas):
                # ya se había detectado que eran personas distintas
                if rehacer:
                    paginas_por = [extraer_paginas(p, motor) for p in g.archivos]
                    resumen += _ingresar_separados(r, con, g, paginas_por, cfg, claves, usados)
                else:
                    resumen += [{"paciente": claves[k]["id"], "resultado": "ya ingresado"} for k in separadas]
                continue
            anterior = claves.get(g.clave)
            cambiaron = bool(anterior) and anterior.get("archivo") != g.nombres
            # si mejoró la anonimización desde que se procesó, se rehace (las variables cargadas se conservan)
            vieja = bool(anterior) and str(anterior.get("version_anonimizacion") or "") != str(VERSION_ANONIMIZACION)
            if (anterior and anterior["id"] in ya and not rehacer and not cambiaron and not vieja
                    and anterior["id"] not in a_revisar):
                resumen.append({"paciente": anterior["id"], "resultado": "ya ingresado"})
                continue
            paginas_por = [extraer_paginas(p, motor) for p in g.archivos]
            if len(paginas_por) > 1:
                idents = [detectar("\n".join(pp), cfg) for pp in paginas_por]
                if not all(_misma_persona(idents[0], i) for i in idents[1:]):
                    resumen += _ingresar_separados(r, con, g, paginas_por, cfg, claves, usados)
                    continue
            if anterior:
                pid = anterior["id"]
            else:
                pid = _nuevo_id(usados)
            res = anonimizar([t for pp in paginas_por for t in pp], cfg)
            db.guardar_paciente(con, pid, res.paginas, res.estado)
            claves[g.clave] = _fila(pid, g.clave, g.nombres, res)
            _escribir_claves(r, claves)
            item = {"paciente": pid, "archivos": len(g.archivos), "paginas": len(res.paginas),
                    "anonimizacion": res.estado, "restos": res.restos,
                    "nombre_detectado": bool(res.identidad.nombres),
                    "dia0_detectado": res.identidad.referencia is not None}
            if res.tapados:
                item["datos_tapados_al_final"] = res.tapados
            if cambiaron and pid in ya:
                item["aviso"] = "cambiaron los archivos: revisar las páginas citadas en variables ya cargadas"
            resumen.append(item)
            partes = f" ({len(g.archivos)} archivos)" if len(g.archivos) > 1 else ""
            progreso(f"Paciente {pid}: {len(res.paginas)} páginas{partes}, anonimización {res.estado}"
                     + (" — cambiaron los archivos, revisar páginas citadas" if "aviso" in item else ""))
    finally:
        con.close()
    return resumen


def _mismo(a: Path, b: Path) -> bool:
    return a.stat().st_size == b.stat().st_size and a.read_bytes() == b.read_bytes()


def importar(r: Rutas, origen: Path, motor: str = "rapido", progreso=print) -> dict:
    """Copia a la carpeta privada de originales los PDF de `origen` (un PDF o una carpeta) e ingresa los
    pacientes nuevos. Respeta la misma organización que `agrupar` (subcarpetas, partes entre paréntesis,
    referencias). Devuelve un resumen SIN datos personales: ni nombres de archivo ni rutas."""
    origen = Path(origen).expanduser()
    if not origen.exists():
        raise FileNotFoundError("No existe la carpeta o archivo indicado.")
    r_orig = r.originales.resolve()
    o = origen.resolve()
    if o == r_orig or o.is_relative_to(r_orig) or o.is_relative_to(r.vault.resolve()):
        raise ValueError("Indicá la carpeta donde están los PDF descargados, no el Vault ni la carpeta privada.")
    # Cada paciente importado queda en su propia subcarpeta, para que no se mezcle con otros por el nombre.
    if origen.is_file():
        if origen.suffix.lower() != ".pdf":
            raise ValueError("El archivo indicado no es un PDF.")
        copias = [(origen, r.originales / origen.stem.strip() / origen.name)]
    else:
        copias = []
        grupos, _ = agrupar(origen)
        for g in grupos:
            sub = g.clave.rstrip("/") if g.clave.endswith("/") else g.archivos[0].stem.strip()
            copias += [(p, r.originales / sub / p.name) for p in g.archivos]
        for item in origen.iterdir():
            pdfs = ([item] if _es_pdf(item) and es_referencia(item) else
                    [p for p in item.iterdir() if _es_pdf(p) and
                     (_plano(item.name) == CARPETA_REFERENCIAS or es_referencia(p))] if item.is_dir() else [])
            copias += [(p, r.originales / CARPETA_REFERENCIAS / p.name) for p in pdfs]
        if not copias:
            raise FileNotFoundError("No hay PDF en la carpeta indicada.")
    choques = sum(1 for a, b in copias if b.exists() and not _mismo(a, b))
    if choques:
        raise ValueError(f"{choques} archivo(s) ya existen en originales con el mismo nombre y distinto contenido. "
                         "Renombralos antes de importar.")
    nuevos = 0
    for a, b in copias:
        if not b.exists():
            b.parent.mkdir(parents=True, exist_ok=True)
            b.write_bytes(a.read_bytes())
            nuevos += 1
    if origen.is_dir():  # planilla de paraclínicas que venga en la misma carpeta
        from .paraclinicas import traer
        traer(r, origen)
    # qué grupos de originales corresponden a lo importado
    destinos = {b.resolve() for _, b in copias}
    grupos, _ = agrupar(r.originales)
    claves_importadas = set()
    for g in grupos:
        if any(p.resolve() in destinos for p in g.archivos):
            claves_importadas |= {g.clave} | {_clave_separada(g, p) for p in g.archivos}
    resumen = ingestar(r, None, motor, False, progreso)
    ids = {fila["id"] for k, fila in _leer_claves(r).items() if k in claves_importadas}
    con = db.conectar(r)
    try:
        estado = {f["id"]: f for f in con.execute("SELECT id, paginas, anonimizacion FROM pacientes")}
    finally:
        con.close()
    pacientes = []
    for item in resumen:
        if item["paciente"] not in ids:
            continue
        if "resultado" in item:  # ya estaba ingresado
            f = estado[item["paciente"]]
            item = {"paciente": item["paciente"], "resultado": "ya ingresado", "paginas": f["paginas"],
                    "anonimizacion": f["anonimizacion"]}
        pacientes.append(item)
    return {"archivos_copiados": nuevos,
            "referencias_sin_ingresar": sum(1 for _, b in copias if b.parent.name == CARPETA_REFERENCIAS),
            "pacientes": pacientes}


def estado_general(r: Rutas) -> dict:
    """Resumen para el inicio de una sesión, SIN datos personales: si está configurado, cuántas historias
    esperan ser cargadas y cómo van los pacientes. No crea nada."""
    if not (r.vault.exists() and r.originales.exists()):
        return {"configurado": False}
    grupos, referencias = agrupar(r.originales)
    claves = _leer_claves(r)
    sin_cargar = sum(1 for g in grupos if g.clave not in claves
                     and not all(_clave_separada(g, p) in claves for p in g.archivos))
    pacientes: dict[str, int] = {}
    revisar = []
    if r.db.exists():
        con = db.conectar(r)
        try:
            for f in con.execute("SELECT id, estado, anonimizacion FROM pacientes ORDER BY id"):
                pacientes[f["estado"]] = pacientes.get(f["estado"], 0) + 1
                if f["anonimizacion"] == "revisar":
                    revisar.append(f["id"])
        finally:
            con.close()
    e = {"configurado": True, "historias_sin_cargar": sin_cargar, "referencias": referencias,
         "pacientes": pacientes, "anonimizacion_a_revisar": revisar}
    from .paraclinicas import estado as estado_planilla
    planilla = estado_planilla(r)
    if planilla:
        e["planilla_de_paraclinicas"] = planilla
    return e


def buscar_numero(r: Rutas, texto: str) -> list[str]:
    """Busca, en la tabla privada, qué número de paciente corresponde a un nombre o archivo que dijo el usuario.
    Devuelve SOLO los números (nunca el nombre ni el archivo)."""
    palabras = [w for w in re.split(r"\W+", _plano(texto)) if len(w) > 1]
    if not palabras:
        return []
    ids = []
    for fila in _leer_claves(r).values():
        base = _plano(" ".join(str(fila.get(k, "")) for k in ("grupo", "archivo", "nombre_detectado")))
        if all(w in base for w in palabras):
            ids.append(fila["id"])
    return sorted(set(ids))


def abrir_carpeta(r: Rutas) -> None:
    """Abre la carpeta de historias en el explorador de archivos del sistema."""
    import os
    import subprocess
    import sys

    r.originales.mkdir(parents=True, exist_ok=True)
    if sys.platform.startswith("win"):
        os.startfile(r.originales)  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        subprocess.run(["open", str(r.originales)], check=False)
    else:
        subprocess.run(["xdg-open", str(r.originales)], check=False)
