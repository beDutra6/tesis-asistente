"""Reglas del médico y guía de la monografía. Todo vive en SU Vault (su computadora), nunca en el plugin:
así no se comparte y las actualizaciones del plugin no lo pisan.

Vault/
  reglas.yaml                 reglas que el médico pidió que se apliquen siempre
  monografia/
    normas/                   normas de presentación de la facultad o del posgrado
    protocolo/                protocolo aprobado, objetivos (lo sube el médico)
    ejemplos/                 monografías de ejemplo (solo para estilo y estructura)
    bibliografia/             artículos o apuntes que el médico quiere usar
    guia/                     lo que arma la inicialización (markdown, editable a mano):
      perfil.md  estructura.md  estilo.md  conocimiento.md  lista_control.md
"""
from __future__ import annotations

import re
import zipfile
from datetime import datetime
from pathlib import Path

import yaml

from .vault import Rutas

AMBITOS = ("general", "extraccion", "datos", "monografia")
CARPETAS = ("normas", "protocolo", "ejemplos", "bibliografia", "guia")
SECCIONES_GUIA = {
    "perfil": "Respuestas del médico: institución, tipo de trabajo, objetivos, desenlaces, análisis, ética, citas",
    "estructura": "Secciones obligatorias, orden, extensión y formato",
    "estilo": "Tono, persona, tiempos verbales, largo de párrafos, cómo presentar tablas (sacado de los ejemplos)",
    "conocimiento": "Conceptos, definiciones, referencias clave y criterios que el médico quiere usar",
    "lista_control": "Lista de control que cada sección debe cumplir antes de darla por terminada",
}
EXTENSIONES = (".pdf", ".docx", ".txt", ".md")
MAX_CARACTERES = 30_000


class ErrorMonografia(ValueError):
    pass


def carpeta(r: Rutas) -> Path:
    return r.vault / "monografia"


def preparar(r: Rutas) -> Path:
    base = carpeta(r)
    for c in CARPETAS:
        (base / c).mkdir(parents=True, exist_ok=True)
    return base


# ---------- reglas ----------

def _auto(r: Rutas, texto: str, ambito: str = "general") -> None:
    from .bitacora import auto
    auto(r, texto, ambito=ambito)


def _ruta_reglas(r: Rutas) -> Path:
    return r.vault / "reglas.yaml"


def _leer_reglas(r: Rutas) -> list[dict]:
    p = _ruta_reglas(r)
    if not p.exists():
        return []
    return list((yaml.safe_load(p.read_text(encoding="utf-8")) or {}).get("reglas") or [])


def _escribir_reglas(r: Rutas, reglas: list[dict]) -> None:
    r.vault.mkdir(parents=True, exist_ok=True)
    cabecera = ("# Reglas que el médico pidió aplicar siempre. Se pueden editar a mano.\n"
                "# ambito: general | extraccion | datos | monografia\n")
    _ruta_reglas(r).write_text(cabecera + yaml.safe_dump({"reglas": reglas}, allow_unicode=True, sort_keys=False,
                                                          width=110), encoding="utf-8")


def agregar_regla(r: Rutas, texto: str, ambito: str = "general", obligatoria: bool = True,
                  origen: str = "conversación") -> str:
    texto = " ".join(str(texto).split())
    if len(texto) < 5:
        raise ErrorMonografia("La regla está vacía.")
    if ambito not in AMBITOS:
        raise ErrorMonografia(f"Ámbito no válido. Opciones: {', '.join(AMBITOS)}.")
    reglas = _leer_reglas(r)
    if any(x["texto"].lower() == texto.lower() for x in reglas):
        return "Esa regla ya estaba guardada."
    n = max((int(x["id"]) for x in reglas), default=0) + 1
    reglas.append({"id": n, "texto": texto, "ambito": ambito, "obligatoria": bool(obligatoria),
                   "origen": origen, "fecha": datetime.now().strftime("%Y-%m-%d")})
    _escribir_reglas(r, reglas)
    _auto(r, f"Regla {n} agregada ({ambito}): {texto}", ambito)
    return f"Regla {n} guardada."


def cambiar_regla(r: Rutas, id: int, texto: str | None = None, ambito: str | None = None,
                  obligatoria: bool | None = None) -> str:
    reglas = _leer_reglas(r)
    x = next((x for x in reglas if int(x["id"]) == int(id)), None)
    if x is None:
        raise ErrorMonografia(f"No existe la regla {id}.")
    if texto:
        x["texto"] = " ".join(texto.split())
    if ambito:
        if ambito not in AMBITOS:
            raise ErrorMonografia(f"Ámbito no válido. Opciones: {', '.join(AMBITOS)}.")
        x["ambito"] = ambito
    if obligatoria is not None:
        x["obligatoria"] = bool(obligatoria)
    x["fecha"] = datetime.now().strftime("%Y-%m-%d")
    _escribir_reglas(r, reglas)
    _auto(r, f"Regla {id} modificada: {x['texto']}", x["ambito"])
    return f"Regla {id} actualizada."


def quitar_regla(r: Rutas, id: int) -> str:
    reglas = _leer_reglas(r)
    resto = [x for x in reglas if int(x["id"]) != int(id)]
    if len(resto) == len(reglas):
        raise ErrorMonografia(f"No existe la regla {id}.")
    _escribir_reglas(r, resto)
    _auto(r, f"Regla {id} quitada")
    return f"Regla {id} quitada."


def ver_reglas(r: Rutas, ambito: str | None = None) -> str:
    reglas = [x for x in _leer_reglas(r) if not ambito or x["ambito"] in (ambito, "general")]
    if not reglas:
        return "No hay reglas guardadas."
    out = ["| # | Regla | Ámbito | Tipo |", "|---|---|---|---|"]
    for x in reglas:
        out.append(f"| {x['id']} | {x['texto'].replace('|', '/')} | {x['ambito']} | "
                   f"{'obligatoria' if x.get('obligatoria', True) else 'preferencia'} |")
    return "\n".join(out)


def resumen_reglas(r: Rutas) -> str:
    """Para estado_inicial: las reglas en una lista corta."""
    reglas = _leer_reglas(r)
    if not reglas:
        return ""
    return "Reglas del médico (respetarlas siempre):\n" + "\n".join(
        f"- [{x['id']}·{x['ambito']}{'' if x.get('obligatoria', True) else '·preferencia'}] {x['texto']}" for x in reglas)


# ---------- guía ----------

def guardar_guia(r: Rutas, seccion: str, contenido: str) -> str:
    if seccion not in SECCIONES_GUIA:
        raise ErrorMonografia(f"Sección no válida. Opciones: {', '.join(SECCIONES_GUIA)}.")
    if not contenido.strip():
        raise ErrorMonografia("El contenido está vacío.")
    base = preparar(r) / "guia"
    destino = base / f"{seccion}.md"
    if destino.exists():
        hist = base / "anteriores"
        hist.mkdir(exist_ok=True)
        (hist / f"{seccion}-{datetime.now().strftime('%Y%m%d-%H%M%S')}.md").write_text(
            destino.read_text(encoding="utf-8"), encoding="utf-8")
    destino.write_text(contenido.strip() + "\n", encoding="utf-8")
    _auto(r, f"Guía de la monografía: sección '{seccion}' guardada", "monografia")
    return f"Guardada la sección '{seccion}' de la guía."


def ver_guia(r: Rutas, seccion: str | None = None) -> str:
    base = carpeta(r) / "guia"
    secs = [seccion] if seccion else list(SECCIONES_GUIA)
    out = []
    for s in secs:
        if s not in SECCIONES_GUIA:
            raise ErrorMonografia(f"Sección no válida. Opciones: {', '.join(SECCIONES_GUIA)}.")
        p = base / f"{s}.md"
        out.append(f"## {s}\n" + (p.read_text(encoding="utf-8").strip() if p.exists() else "(todavía no armada)"))
    reglas = ver_reglas(r, "monografia")
    return "\n\n".join(out) + "\n\n## reglas\n" + reglas


def _documentos(r: Rutas) -> dict[str, list[Path]]:
    base = carpeta(r)
    return {c: sorted(p for p in (base / c).glob("*") if p.is_file() and p.suffix.lower() in EXTENSIONES)
            if (base / c).exists() else [] for c in CARPETAS if c != "guia"}


def estado(r: Rutas) -> dict:
    docs = _documentos(r)
    guia = carpeta(r) / "guia"
    return {
        "documentos": {c: [p.name for p in ps] for c, ps in docs.items()},
        "guia": {s: (guia / f"{s}.md").exists() for s in SECCIONES_GUIA},
        "reglas": len(_leer_reglas(r)),
        "lista": all((guia / f"{s}.md").exists() for s in SECCIONES_GUIA),
    }


def _texto_docx(p: Path) -> list[str]:
    with zipfile.ZipFile(p) as z:
        xml = z.read("word/document.xml").decode("utf-8", errors="replace")
    parrafos = []
    for par in re.findall(r"<w:p[ >].*?</w:p>", xml, re.S):
        t = "".join(re.findall(r"<w:t[^>]*>(.*?)</w:t>", par, re.S))
        if t.strip():
            parrafos.append(t)
    import html
    texto = html.unescape("\n".join(parrafos))
    # el Word no tiene páginas: se corta en bloques de ~3000 caracteres
    return [texto[i:i + 3000] for i in range(0, len(texto), 3000)] or [""]


def _paginas(p: Path) -> list[str]:
    suf = p.suffix.lower()
    if suf == ".pdf":
        import pypdfium2 as pdfium
        doc = pdfium.PdfDocument(str(p))
        try:
            return [doc[i].get_textpage().get_text_range() for i in range(len(doc))]
        finally:
            doc.close()
    if suf == ".docx":
        return _texto_docx(p)
    texto = p.read_text(encoding="utf-8", errors="replace")
    return [texto[i:i + 3000] for i in range(0, len(texto), 3000)] or [""]


def leer_documento(r: Rutas, nombre: str, desde: int = 1, hasta: int | None = None) -> str:
    """Lee un documento que el médico dejó en las carpetas de la monografía (nunca fuera de ellas)."""
    candidatos = [p for ps in _documentos(r).values() for p in ps]
    elegido = next((p for p in candidatos if p.name == nombre), None) or next(
        (p for p in candidatos if nombre.lower() in p.name.lower()), None)
    if elegido is None:
        raise ErrorMonografia("No encontré ese documento en las carpetas de la monografía.")
    pags = _paginas(elegido)
    desde = max(1, int(desde))
    hasta = min(len(pags), int(hasta) if hasta else len(pags))
    out, total = [f"{elegido.parent.name}/{elegido.name} — {len(pags)} partes"], 0
    for i in range(desde, hasta + 1):
        t = pags[i - 1].strip()
        if total + len(t) > MAX_CARACTERES and i > desde:
            out.append(f"\n[Sigue desde la parte {i}: pedila con desde={i}]")
            break
        out.append(f"\n[Parte {i}]\n{t}")
        total += len(t)
    return "\n".join(out)


def abrir_carpeta(r: Rutas) -> Path:
    from .visor import abrir
    base = preparar(r)
    abrir(base)
    return base
