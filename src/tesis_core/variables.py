"""El médico puede agregar, cambiar o quitar variables del diccionario de SU Vault (no de la plantilla del
plugin). Antes de cada cambio se guarda una copia en Vault/historial/. Los valores ya cargados no se borran:
si se quita una variable, sus valores quedan en la base pero dejan de mostrarse y exportarse."""
from __future__ import annotations

import re
import shutil
from datetime import datetime

import yaml

from . import db
from .diccionario import NO_CONSTA, TIPOS, _sumar_nuevas, cargar
from .vault import Rutas

TIPOS_EDITABLES = sorted(TIPOS - {"calculado"})
_NOMBRE = re.compile(r"^[a-z][a-z0-9_]{1,40}$")


class ErrorVariable(ValueError):
    pass


def _sin_tildes(s: str) -> str:
    import unicodedata
    return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")


def nombre_valido(texto: str) -> str:
    """'Días de VM previa' -> 'dias_de_vm_previa'."""
    n = re.sub(r"[^a-z0-9]+", "_", _sin_tildes(str(texto)).lower()).strip("_")
    if not _NOMBRE.match(n):
        raise ErrorVariable(f"'{texto}' no sirve como nombre de variable: usá letras y números (máx. 40).")
    return n


def _leer(r: Rutas) -> dict:
    return _sumar_nuevas(yaml.safe_load(r.diccionario.read_text(encoding="utf-8")))


def _escribir(r: Rutas, datos: dict, motivo: str) -> None:
    from importlib import resources
    base = yaml.safe_load(resources.files("tesis_core.plantillas").joinpath("diccionario.yaml").read_text(encoding="utf-8"))
    # ya tiene todo lo nuevo de la plantilla: queda en su versión para no volver a sumar lo que el médico quitó
    datos["version"] = max(int(datos.get("version") or 0), int(base.get("version") or 0))
    hist = r.vault / "historial"
    hist.mkdir(parents=True, exist_ok=True)
    sello = datetime.now().strftime("%Y%m%d-%H%M%S")
    shutil.copy2(r.diccionario, hist / f"diccionario-{sello}.yaml")
    texto = yaml.safe_dump(datos, allow_unicode=True, sort_keys=False, width=110)
    r.diccionario.write_text(f"# Diccionario de variables. Último cambio ({sello}): {motivo}\n" + texto, encoding="utf-8")
    cargar(r.diccionario)  # verifica que quedó legible


def _spec(tipo: str, opciones=None, unidad=None, rango=None, nota=None, previa: dict | None = None) -> dict:
    spec = dict(previa or {})
    if tipo:
        if tipo not in TIPOS_EDITABLES:
            raise ErrorVariable(f"Tipo '{tipo}' no válido. Opciones: {', '.join(TIPOS_EDITABLES)}.")
        spec["tipo"] = tipo
    tipo = spec.get("tipo", "texto")
    if opciones is not None:
        ops = [nombre_valido(o) for o in (opciones if isinstance(opciones, list) else str(opciones).split(","))
               if str(o).strip()]
        spec["valores"] = ops
    if tipo in ("categoria", "lista") and not spec.get("valores"):
        raise ErrorVariable("Las variables de tipo categoría o lista necesitan sus opciones.")
    if tipo not in ("categoria", "lista"):
        spec.pop("valores", None)
    if unidad is not None:
        spec["unidad"] = unidad or None
    if rango is not None:
        if rango in ([], "", None):
            spec.pop("rango", None)
        else:
            try:
                a, b = (float(x) for x in (rango if isinstance(rango, list) else str(rango).split("-")))
            except (TypeError, ValueError):
                raise ErrorVariable("El rango va como dos números: mínimo y máximo.") from None
            if a > b:
                raise ErrorVariable("En el rango, el mínimo va primero.")
            spec["rango"] = [int(a) if a.is_integer() else a, int(b) if b.is_integer() else b]
    if tipo not in ("entero", "decimal"):
        spec.pop("rango", None)
    if nota is not None:
        spec["nota"] = nota or None
    return {k: v for k, v in spec.items() if v not in (None, "")}


def agregar(r: Rutas, bloque: str, nombre: str, tipo: str, opciones=None, unidad=None, rango=None, nota=None,
            titulo_bloque: str | None = None) -> str:
    datos = _leer(r)
    nombre = nombre_valido(nombre)
    b = next((x for x in datos["bloques"] if x["id"] == bloque), None)
    if b is None:
        if not titulo_bloque:
            ids = ", ".join(x["id"] for x in datos["bloques"])
            raise ErrorVariable(f"No existe la sección '{bloque}'. Secciones: {ids}. Para una nueva, dale un título.")
        b = {"id": nombre_valido(bloque), "titulo": titulo_bloque, "variables": {}}
        datos["bloques"].append(b)
    b.setdefault("variables", {})
    if nombre in b["variables"]:
        raise ErrorVariable(f"Ya existe {b['id']}.{nombre}. Para modificarla, usá cambiar.")
    b["variables"][nombre] = _spec(tipo, opciones, unidad, rango, nota)
    clave = f"{b['id']}.{nombre}"
    _escribir(r, datos, f"agregada {clave}")
    _auto(r, f"Variable agregada: {clave} ({b['variables'][nombre].get('tipo')})")
    return f"Agregada {clave}. Falta cargarla en {len(pacientes_sin(r, clave))} pacientes."


def cambiar(r: Rutas, clave: str, tipo=None, opciones=None, unidad=None, rango=None, nota=None) -> str:
    datos = _leer(r)
    bloque, _, nombre = clave.partition(".")
    b = next((x for x in datos["bloques"] if x["id"] == bloque), None)
    if b is None or nombre not in (b.get("variables") or {}):
        raise ErrorVariable(f"No existe la variable {clave}.")
    previa = b["variables"][nombre] or {}
    if previa.get("tipo") == "calculado":
        raise ErrorVariable(f"{clave} se calcula sola; no se puede cambiar desde acá.")
    b["variables"][nombre] = _spec(tipo or "", opciones, unidad, rango, nota, previa)
    _escribir(r, datos, f"cambiada {clave}")
    _auto(r, f"Variable cambiada: {clave} -> {b['variables'][nombre]}")
    # valores ya cargados que dejan de ser válidos con la nueva definición
    from .diccionario import validar
    v = cargar(r.diccionario).por_clave[clave]
    con = db.conectar(r)
    try:
        malos = []
        for f in con.execute("SELECT paciente, valor FROM datos WHERE clave=? ORDER BY paciente", (clave,)):
            import json
            val = f["valor"]
            try:
                val = json.loads(val) if isinstance(val, str) and val.startswith("[") else val
                if val != NO_CONSTA:
                    validar(v, val)
            except ValueError:
                malos.append(f["paciente"])
    finally:
        con.close()
    aviso = f" Quedan valores que no cumplen la nueva definición en: {', '.join(malos)}." if malos else ""
    return f"Cambiada {clave}.{aviso}"


def quitar(r: Rutas, clave: str) -> str:
    datos = _leer(r)
    bloque, _, nombre = clave.partition(".")
    b = next((x for x in datos["bloques"] if x["id"] == bloque), None)
    if b is None or nombre not in (b.get("variables") or {}):
        raise ErrorVariable(f"No existe la variable {clave}.")
    if (b["variables"][nombre] or {}).get("tipo") == "calculado":
        raise ErrorVariable(f"{clave} es un puntaje calculado; no se puede quitar.")
    del b["variables"][nombre]
    _escribir(r, datos, f"quitada {clave}")
    _auto(r, f"Variable quitada: {clave}")
    return (f"Quitada {clave}. Los valores que ya estaban cargados siguen guardados en la base y se pueden "
            "recuperar volviendo a agregarla con el mismo nombre.")


def _auto(r: Rutas, texto: str) -> None:
    from .bitacora import auto
    auto(r, texto, ambito="extraccion")


def pacientes_sin(r: Rutas, clave: str) -> list[str]:
    bloque, _, nombre = clave.partition(".")
    con = db.conectar(r)
    try:
        return [f["id"] for f in con.execute(
            "SELECT id FROM pacientes WHERE id NOT IN (SELECT paciente FROM valores WHERE bloque=? AND variable=?) "
            "ORDER BY id", (bloque, nombre))]
    finally:
        con.close()


def tabla(r: Rutas, bloque: str | None = None) -> str:
    """Tabla breve del diccionario para mostrarle al médico."""
    d = cargar(r.diccionario)
    out = []
    for b in d.bloques:
        if bloque and b["id"] != bloque:
            continue
        out += [f"\n**{b['titulo']}** (`{b['id']}`)", "", "| Variable | Tipo | Opciones / unidad | Nota |", "|---|---|---|---|"]
        for v in b["variables"]:
            det = ", ".join(v.valores) if v.valores else " ".join(
                x for x in (v.unidad or "", f"[{v.rango[0]}–{v.rango[1]}]" if v.rango else "") if x)
            nota = (v.nota or "").replace("|", "/").replace("\n", " ")
            out.append(f"| {v.nombre} | {v.tipo} | {det.replace('|', '/')} | {nota[:90]}{'…' if len(nota) > 90 else ''} |")
    if not out:
        raise ErrorVariable(f"No existe la sección '{bloque}'.")
    return "\n".join(out).strip()


# ---------- revisión de las variables por el médico ----------

def _huella(r: Rutas) -> str:
    import hashlib
    return hashlib.sha1(r.diccionario.read_bytes()).hexdigest()


def confirmar(r: Rutas) -> str:
    """El médico revisó las variables y está de acuerdo (no se le vuelve a preguntar hasta que cambien)."""
    (r.vault / ".variables_revisadas").write_text(_huella(r), encoding="utf-8")
    return "Anotado: variables revisadas."


def revisadas(r: Rutas) -> bool:
    p = r.vault / ".variables_revisadas"
    return r.diccionario.exists() and p.exists() and p.read_text(encoding="utf-8").strip() == _huella(r)


def completos_con_faltantes(r: Rutas) -> dict[str, list[str]]:
    """Pacientes marcados completos a los que les falta alguna variable del diccionario (por ejemplo, porque se
    agregó después de extraerlos, a mano o con una actualización del plugin)."""
    if not r.db.exists():
        return {}
    from .paraclinicas import BLOQUES  # esos datos vienen de la planilla, no de volver a leer la historia
    claves = [x.clave for x in cargar(r.diccionario).variables()
              if x.tipo != "calculado" and x.bloque not in BLOQUES.values()]
    con = db.conectar(r)
    try:
        out = {}
        for f in con.execute("SELECT id FROM pacientes WHERE estado='completo' ORDER BY id"):
            tiene = {f"{x['bloque']}.{x['variable']}" for x in
                     con.execute("SELECT bloque, variable FROM valores WHERE paciente=?", (f["id"],))}
            falta = [c for c in claves if c not in tiene]
            if falta:
                out[f["id"]] = falta
        return out
    finally:
        con.close()
