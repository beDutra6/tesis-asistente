"""Bitácora del trabajo y versiones de la monografía. Vive en el Vault del médico.

Vault/
  bitacora.jsonl            una línea por entrada (la fuente)
  bitacora.md               la misma bitácora para leer (se regenera)
  monografia/borrador/
    <seccion>.md            última versión de cada sección
    versiones/<seccion>/v001.md, v002.md…

Tipos de entrada:
  decision   algo que el médico definió (con el motivo)
  cambio     un cambio en variables, reglas, guía o datos (se anotan solos)
  avance     se terminó o guardó algo (una sección, una tanda de pacientes)
  consulta   una duda que se discutió con el tutor y qué se concluyó
  pendiente  algo que quedó por decidir o hacer
"""
from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path

from .vault import Rutas

TIPOS = ("decision", "cambio", "avance", "consulta", "pendiente")
AMBITOS = ("general", "extraccion", "datos", "monografia")


class ErrorBitacora(ValueError):
    pass


def _jsonl(r: Rutas) -> Path:
    return r.vault / "bitacora.jsonl"


def _leer(r: Rutas) -> list[dict]:
    p = _jsonl(r)
    if not p.exists():
        return []
    return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()]


def _md(entradas: list[dict]) -> str:
    out = ["# Bitácora de la monografía", "",
           "Registro de decisiones, cambios y avances. Lo más nuevo arriba.", ""]
    for e in reversed(entradas):
        marca = " · resuelto" if e.get("resuelto") else ""
        out.append(f"## {e['id']}. {e['fecha']} · {e['tipo']} · {e['ambito']}{marca}")
        out.append(e["texto"])
        if e.get("motivo"):
            out.append(f"*Por qué:* {e['motivo']}")
        if e.get("origen") == "automatico":
            out.append("*(anotado automáticamente)*")
        out.append("")
    return "\n".join(out)


def _guardar(r: Rutas, entradas: list[dict]) -> None:
    r.vault.mkdir(parents=True, exist_ok=True)
    _jsonl(r).write_text("".join(json.dumps(e, ensure_ascii=False) + "\n" for e in entradas), encoding="utf-8")
    (r.vault / "bitacora.md").write_text(_md(entradas), encoding="utf-8")


def anotar(r: Rutas, tipo: str, texto: str, motivo: str | None = None, ambito: str = "general",
           origen: str = "medico") -> str:
    if tipo not in TIPOS:
        raise ErrorBitacora(f"Tipo no válido. Opciones: {', '.join(TIPOS)}.")
    if ambito not in AMBITOS:
        raise ErrorBitacora(f"Ámbito no válido. Opciones: {', '.join(AMBITOS)}.")
    texto = " ".join(str(texto).split())
    if not texto:
        raise ErrorBitacora("La entrada está vacía.")
    entradas = _leer(r)
    n = max((e["id"] for e in entradas), default=0) + 1
    entradas.append({"id": n, "fecha": datetime.now().strftime("%Y-%m-%d %H:%M"), "tipo": tipo, "ambito": ambito,
                     "texto": texto, "motivo": " ".join(str(motivo).split()) if motivo else None, "origen": origen})
    _guardar(r, entradas)
    return f"Anotado en la bitácora (#{n})."


def auto(r: Rutas, texto: str, ambito: str = "general", tipo: str = "cambio") -> None:
    """Anotación automática desde otras operaciones. Nunca hace fallar la operación principal."""
    try:
        if r.vault.exists():
            anotar(r, tipo, texto, ambito=ambito, origen="automatico")
    except Exception:  # noqa: BLE001
        pass


def resolver(r: Rutas, id: int, como: str) -> str:
    entradas = _leer(r)
    e = next((e for e in entradas if e["id"] == int(id)), None)
    if e is None:
        raise ErrorBitacora(f"No existe la entrada #{id}.")
    e["resuelto"] = True
    _guardar(r, entradas)
    return anotar(r, "decision", f"Resuelto #{id}: {como}", ambito=e["ambito"])


def ver(r: Rutas, tipo: str | None = None, ambito: str | None = None, buscar: str | None = None,
        ultimas: int = 30, incluir_automaticas: bool = True) -> str:
    es = _leer(r)
    if tipo:
        es = [e for e in es if e["tipo"] == tipo]
    if tipo == "pendiente":
        es = [e for e in es if not e.get("resuelto")]
    if ambito:
        es = [e for e in es if e["ambito"] in (ambito, "general")]
    if not incluir_automaticas:
        es = [e for e in es if e.get("origen") != "automatico"]
    if buscar:
        q = buscar.lower()
        es = [e for e in es if q in (e["texto"] + " " + (e.get("motivo") or "")).lower()]
    if not es:
        return "La bitácora no tiene entradas con ese filtro."
    es = es[-max(1, int(ultimas)):]
    out = ["| # | Fecha | Tipo | Ámbito | Qué | Por qué |", "|---|---|---|---|---|---|"]
    for e in reversed(es):
        tipo_txt = e["tipo"] + (" ✓" if e.get("resuelto") else "") + (" (auto)" if e.get("origen") == "automatico" else "")
        out.append(f"| {e['id']} | {e['fecha']} | {tipo_txt} | {e['ambito']} | {e['texto'].replace('|', '/')} | "
                   f"{(e.get('motivo') or '').replace('|', '/')} |")
    return "\n".join(out)


# ---------- versiones de las secciones de la monografía ----------

def _seccion_id(nombre: str) -> str:
    import unicodedata
    s = "".join(c for c in unicodedata.normalize("NFD", nombre) if unicodedata.category(c) != "Mn")
    s = re.sub(r"[^a-z0-9]+", "_", s.lower()).strip("_")
    if not s:
        raise ErrorBitacora("Falta el nombre de la sección.")
    return s[:50]


def _borrador(r: Rutas) -> Path:
    return r.vault / "monografia" / "borrador"


def guardar_seccion(r: Rutas, seccion: str, texto: str, cambios: str) -> str:
    sid = _seccion_id(seccion)
    if not texto.strip():
        raise ErrorBitacora("El texto está vacío.")
    base = _borrador(r)
    vdir = base / "versiones" / sid
    vdir.mkdir(parents=True, exist_ok=True)
    n = len(list(vdir.glob("v*.md"))) + 1
    contenido = texto.strip() + "\n"
    actual = base / f"{sid}.md"
    if actual.exists() and actual.read_text(encoding="utf-8") == contenido:
        return f"La sección '{sid}' no cambió; no se creó una versión nueva."
    (vdir / f"v{n:03d}.md").write_text(contenido, encoding="utf-8")
    actual.write_text(contenido, encoding="utf-8")
    palabras = len(contenido.split())
    anotar(r, "avance", f"Sección '{sid}' versión {n} ({palabras} palabras): {cambios}", ambito="monografia",
           origen="automatico")
    return f"Guardada la sección '{sid}', versión {n} ({palabras} palabras)."


def versiones(r: Rutas, seccion: str | None = None) -> str:
    vroot = _borrador(r) / "versiones"
    if not vroot.exists():
        return "Todavía no hay secciones guardadas."
    secs = [_seccion_id(seccion)] if seccion else sorted(p.name for p in vroot.iterdir() if p.is_dir())
    cambios = {}
    for e in _leer(r):
        m = re.match(r"Sección '(\w+)' versión (\d+) \((\d+) palabras\): (.*)", e["texto"])
        if m:
            cambios[(m.group(1), int(m.group(2)))] = (e["fecha"], m.group(3), m.group(4))
    out = ["| Sección | Versión | Fecha | Palabras | Cambios |", "|---|---|---|---|---|"]
    for s in secs:
        for p in sorted((vroot / s).glob("v*.md")):
            n = int(p.stem[1:])
            fecha, pal, txt = cambios.get((s, n), ("", str(len(p.read_text(encoding="utf-8").split())), ""))
            out.append(f"| {s} | {n} | {fecha} | {pal} | {txt.replace('|', '/')} |")
    return "\n".join(out) if len(out) > 2 else "Esa sección no tiene versiones."


def ver_seccion(r: Rutas, seccion: str, version: int | None = None) -> str:
    sid = _seccion_id(seccion)
    p = (_borrador(r) / "versiones" / sid / f"v{int(version):03d}.md") if version else _borrador(r) / f"{sid}.md"
    if not p.exists():
        raise ErrorBitacora(f"No existe la sección '{sid}'" + (f" versión {version}." if version else "."))
    return p.read_text(encoding="utf-8")
