"""Planilla de paraclínicas (Excel) del médico: Hb, leucocitos, plaquetas, creatininemia, BT, TP e INR por paciente,
al ingreso y el día de la TQT.

La planilla trae nombre y cédula, así que se lee SOLO acá, en la computadora. Cada fila se une a su paciente con la
tabla privada de claves y al Vault pasan únicamente números. Nada de lo que devuelven estas funciones incluye texto
de la planilla: ni nombres, ni documentos, ni nombres de archivo o de hoja, ni títulos (los que no se reconocen salen
enmascarados). Las filas que no se pudieron usar se informan por número de hoja y de fila.

Ante la duda no se adivina: una fila que no coincide con un único paciente, o un valor del que no se sabe si es del
ingreso o de la TQT, no se carga y se informa.
"""
from __future__ import annotations

import hashlib
import json
import re
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from pathlib import Path

from openpyxl.utils.datetime import to_excel

from . import db
from .anonimizar import sin_tildes
from .diccionario import NO_CONSTA, cargar as cargar_diccionario, validar
from .vault import Rutas

ORIGEN = "planilla"  # va en 'pagina', en lugar del número de página
VERSION_LECTOR = 3   # subir cuando cambia la lectura: la planilla ya cargada se vuelve a leer sola
EXTENSIONES = (".xlsx", ".xlsm")
EXTENSIONES_NO_LEGIBLES = (".xls", ".xlsb", ".ods", ".numbers", ".csv")

BLOQUES = {"ingreso": "paraclinica_ingreso", "tqt": "paraclinica_tqt"}

_EXAMENES = [  # el título de la columna, ya sin tildes ni signos, tiene que empezar así
    ("hemoglobina", r"hb|hgb|hemoglobina"),
    ("leucocitos", r"leucocitos?|leucos?|gb|globulos blancos|wbc"),
    ("plaquetas", r"plaquetas?|plaq|plt"),
    ("creatinina", r"creatininemia|creatinina|creat|crea|cr"),
    ("bilirrubina", r"bt|bilirrubinas?(?! directa| indirecta)|bili(?! directa| indirecta)|bil total"),
    ("tp", r"tp|tiempo de protrombina|tasa de protrombina|protrombina"),
    ("inr", r"inr|rin"),
]
_EXAMENES = [(k, re.compile(rf"(?:{p})\b")) for k, p in _EXAMENES]
_MOMENTOS = {"ingreso": re.compile(r"\b(?:ingresos?|ing|admision|basal)\b"),
             "tqt": re.compile(r"\b(?:tqt|traqueo\w*)\b")}
_N_TQT = re.compile(r"\b(?:tqt|traqueo\w*) ?(?:n|no|nro|numero)? ?([1-9])\b")
_T_NOMBRE = re.compile(r"\b(?:nombres?|apellidos?|pacientes?)\b")
_T_DOCUMENTO = re.compile(r"\b(?:cedulas?|ci|c i|documentos?|doc|dni)\b")
_T_IDENTIDAD = re.compile(f"{_T_NOMBRE.pattern}|{_T_DOCUMENTO.pattern}")
_T_FECHA = re.compile(r"\bfechas?\b")
_T_MOMENTO = re.compile(r"\b(?:momento|instancia|etapa|tiempo)\b")
_PARTICULAS = {"los", "las", "del", "van", "von", "dos"}

# Componentes de los puntajes y datos previos a la TQT que se completan con la planilla SOLO si están vacíos.
DESTINOS = {
    ("ingreso", "creatinina"): ["apache_ii.creatinina", "saps_3.creatinina"],
    ("ingreso", "leucocitos"): ["apache_ii.leucocitos", "saps_3.leucocitos"],
    ("ingreso", "plaquetas"): ["saps_3.plaquetas"],
    ("ingreso", "bilirrubina"): ["saps_3.bilirrubina"],
    ("tqt", "hemoglobina"): ["pre_tqt.hemoglobina"],
    ("tqt", "plaquetas"): ["pre_tqt.plaquetas", "sofa.plaquetas"],
    ("tqt", "inr"): ["pre_tqt.inr"],
    ("tqt", "creatinina"): ["sofa.creatinina"],
    ("tqt", "bilirrubina"): ["sofa.bilirrubina"],
}

RESPUESTAS = ("ingreso", "tqt", "ingreso_primero", "tqt_primero")


# ---------- lectura de celdas ----------

def _plano(v) -> str:
    if not isinstance(v, str):
        return ""
    return re.sub(r"[^a-z0-9]+", " ", sin_tildes(v).lower()).strip()


def _momento(*textos: str) -> str | None:
    """'ingreso' o 'tqt' si los textos nombran uno solo de los dos; None si ninguno o ambos."""
    hay = {k for k, p in _MOMENTOS.items() for t in textos if t and p.search(t)}
    return hay.pop() if len(hay) == 1 else None


def _examen(titulo: str) -> str | None:
    t = titulo
    for p in _MOMENTOS.values():
        t = p.sub(" ", t)
    t = re.sub(r"^(?:(?:de|del|al|dia|la|el|valor)\s+)+", "", " ".join(t.split()))
    return next((k for k, p in _EXAMENES if p.match(t)), None)


def enmascarar(v) -> str:
    """Forma de un texto, sin el texto: letras → X, dígitos → 9."""
    return re.sub(r"\d", "9", re.sub(r"[^\W\d_]", "X", str(v)))[:40]


def _a_numero(v, formato: str, examen: str) -> tuple[float | None, str | None]:
    """(número, None), (None, None) si la celda está vacía, o (None, motivo) si no se puede usar."""
    if v is None or isinstance(v, bool):
        return None, None
    if isinstance(v, (datetime, date, time, timedelta)):
        # número con formato de fecha (12,5 se ve como 12/1/1900): se recupera el número exacto. Si es una fecha
        # actual, Excel cambió lo que se escribió y no hay cómo saber qué era.
        v = round(to_excel(v), 4)
        if not 0 < v < 1000:
            return None, "Excel la convirtió en fecha"
    if isinstance(v, (int, float)):
        x = float(v)
        if examen == "tp" and "%" in (formato or ""):
            x *= 100
    else:
        t = str(v).strip().lower()
        if not re.search(r"\d", t):
            return None, None  # vacía, "-", "s/d", "no se hizo"
        m = re.fullmatch(r"(\d+(?:[.,]\d+)*)\s*(?:%|seg\w*\.?|s|g/dl|mg/dl|/?mm3|x?\s*10\s*\^?\s*3.*|mil)?", t)
        if not m:
            return None, "no es un número claro"
        n = m.group(1)
        if examen in ("plaquetas", "leucocitos") and re.fullmatch(r"\d{1,3}(?:[.,]\d{3})+", n):
            n = re.sub(r"[.,]", "", n)  # 150.000
        elif len(re.findall(r"[.,]", n)) > 1:
            return None, "no es un número claro"
        x = float(n.replace(",", "."))
    if examen == "tp" and 0.05 <= x <= 1.5:  # porcentaje guardado como fracción: 0,85 = 85 %
        x *= 100
    # unidades habituales -> unidad del diccionario
    if examen == "plaquetas" and x > 2000 or examen == "leucocitos" and x >= 500:
        x /= 1000
    elif examen == "hemoglobina" and 40 <= x <= 250:  # g/L
        x /= 10
    return round(x, 4), None


# ---------- estructura de la hoja ----------

@dataclass
class _Hoja:
    celdas: list[list]      # valores, con las celdas combinadas completadas
    formatos: list[list]
    titulo: str             # solo para reconocer el momento; nunca se informa


@dataclass
class _Tabla:
    fila: int                                        # índice de la fila de títulos
    fin: int = 0
    nombre: list[int] = field(default_factory=list)
    documento: list[int] = field(default_factory=list)
    fecha: list[int] = field(default_factory=list)
    momento: list[int] = field(default_factory=list)
    # un grupo por cada juego de exámenes: [(columna, examen, momento o None)]
    grupos: list[list[tuple[int, str, str | None]]] = field(default_factory=list)
    otras: list[str] = field(default_factory=list)   # títulos no reconocidos, enmascarados


def _abrir(ruta: Path) -> list[_Hoja]:
    from openpyxl import load_workbook

    with ruta.open("rb") as f:
        wb = load_workbook(f, data_only=True)
    hojas = []
    for ws in wb.worksheets:
        celdas = [[c.value for c in fila] for fila in ws.iter_rows()]
        formatos = [[c.number_format for c in fila] for fila in ws.iter_rows()]
        for rango in ws.merged_cells.ranges:
            v = ws.cell(rango.min_row, rango.min_col).value
            for i in range(rango.min_row - 1, min(rango.max_row, len(celdas))):
                for j in range(rango.min_col - 1, min(rango.max_col, len(celdas[i]))):
                    celdas[i][j] = v
        hojas.append(_Hoja(celdas, formatos, _plano(ws.title)))
    return hojas


def _tablas(h: _Hoja) -> list[_Tabla]:
    """Filas de títulos (dos exámenes distintos o más) y qué es cada columna."""
    tablas: list[_Tabla] = []
    for i, fila in enumerate(h.celdas):
        titulos = [_plano(v) for v in fila]
        examenes = [_examen(t) if t else None for t in titulos]
        if len({e for e in examenes if e}) < 2:
            continue
        t = _Tabla(i)
        arriba = range(tablas[-1].fila + 1 if tablas else max(0, i - 3), i)
        for j, tit in enumerate(titulos):  # título de dos renglones: "Nombre" quedó en el de arriba
            if not tit:
                titulos[j] = next((x for k in reversed(arriba) if j < len(h.celdas[k]) and not _es_dato(h.celdas[k])
                                   and _T_IDENTIDAD.search(x := _plano(h.celdas[k][j])) and len(x) <= 40), "")
        grupo: list[tuple[int, str]] = []
        grupos = []
        for j, (tit, ex) in enumerate(zip(titulos, examenes)):
            if ex:
                if ex in {e for _, e in grupo} and _momento(tit) is None:
                    grupos.append(grupo)
                    grupo = []
                grupo.append((j, ex))
            elif _T_FECHA.search(tit):
                if "nac" not in tit:
                    t.fecha.append(j)
            elif _T_DOCUMENTO.search(tit):
                t.documento.append(j)
            elif _T_NOMBRE.search(tit):
                t.nombre.append(j)
            elif _T_MOMENTO.search(tit):
                t.momento.append(j)
            elif fila[j] not in (None, ""):
                t.otras.append(enmascarar(fila[j]))
        grupos.append(grupo)
        # momento de cada grupo: lo que diga arriba o entre un grupo y otro
        desde, por_grupo = 0, []
        for g in grupos:
            hasta = g[-1][0]
            textos = [_plano(h.celdas[k][j]) for k in arriba for j in range(desde, hasta + 1)
                      if j < len(h.celdas[k]) and not _es_dato(h.celdas[k])]
            if len(grupos) > 1:
                textos += [titulos[j] for j in range(desde, g[0][0]) if not examenes[j]]
            por_grupo.append(_momento(*textos))
            desde = hasta + 1
        for m in _MOMENTOS:
            if por_grupo.count(m) > 1:  # dos juegos con el mismo momento: algo se leyó mal
                por_grupo = [None if x == m else x for x in por_grupo]
        for g, m in zip(grupos, por_grupo):
            t.grupos.append([(j, ex, _momento_columna(h, arriba, j, titulos[j]) or m) for j, ex in g])
        if tablas:
            tablas[-1].fin = i
        tablas.append(t)
    if tablas:
        tablas[-1].fin = len(h.celdas)
    for t in tablas:
        # "Nº de paciente" también dice "paciente", pero son números: no es la columna del nombre
        t.nombre = [j for j in t.nombre if any(j < len(f) and isinstance(f[j], str) and _tokens(f[j])
                                               for f in h.celdas[t.fila + 1:t.fin])]
        if not t.nombre or not t.documento:
            _columnas_por_contenido(h, t)
    return tablas


def _columnas_por_contenido(h: _Hoja, t: _Tabla) -> None:
    """Falta el título de nombre o el de cédula: se reconoce qué es cada columna por lo que tienen sus celdas. No hay riesgo
    de asignar mal: cada fila igual tiene que coincidir con un único paciente."""
    examenes = {j for g in t.grupos for j, _, _ in g}
    filas = [f for f in h.celdas[t.fila + 1:t.fin] if any(j < len(f) and f[j] not in (None, "") for j in examenes)]
    usadas = examenes | set(t.fecha) | set(t.momento) | set(t.nombre) | set(t.documento)
    falta_nombre, falta_documento = not t.nombre, not t.documento
    for j in range(max((len(f) for f in filas), default=0)):
        if j in usadas:
            continue
        vals = [f[j] for f in filas if j < len(f) and f[j] not in (None, "")]
        rotulo = lambda v: isinstance(v, str) and _momento(_plano(v)) is not None and len(_plano(v)) <= 40  # noqa: E731
        if any(rotulo(v) for v in vals):         # "*TQT nº1" escrito en la columna de la cédula: no la define
            vals = [v for v in vals if not rotulo(v)] or vals
        mayoria = lambda cond: vals and sum(bool(cond(v)) for v in vals) * 2 > len(vals)  # noqa: E731
        if mayoria(rotulo):
            t.momento.append(j)
        elif mayoria(lambda v: isinstance(v, (datetime, date))):
            t.fecha.append(j)
        elif falta_documento and mayoria(lambda v: not isinstance(v, (datetime, date)) and 6 <= len(_digitos(v)) <= 9
                     and not re.search(r"[^\W\d_]{3}", str(v))):
            t.documento.append(j)
        elif falta_nombre and j < min(examenes) and mayoria(lambda v: isinstance(v, str) and _tokens(v)):
            t.nombre.append(j)


def _estructura(h: _Hoja, tablas: list[_Tabla]) -> dict:
    """Cómo está armada la hoja, sin su texto: para ajustar la lectura cuando no se pudo usar."""
    def fila(i):
        return {str(j + 1): "fecha" if isinstance(v, (datetime, date)) else enmascarar(v)
                for j, v in enumerate(h.celdas[i][:40]) if v not in (None, "")}
    ini = max(0, tablas[0].fila - 3)
    return {"filas_de_titulos": [t.fila + 1 for t in tablas][:80], "total_filas": len(h.celdas),
            "columnas_de_examenes": {str(j + 1): ex for g in tablas[0].grupos for j, ex, _ in g},
            "filas_enmascaradas": {str(i + 1): fila(i) for i in range(ini, min(tablas[0].fila + 9, len(h.celdas)))}}


def _es_dato(fila: list) -> bool:
    """Fila con números: es de un paciente, no un título."""
    return sum(isinstance(v, (int, float)) and not isinstance(v, bool) for v in fila) >= 2


def _momento_columna(h: _Hoja, arriba, j: int, titulo: str) -> str | None:
    propio = _momento(titulo)
    if propio:
        return propio
    return _momento(*[_plano(h.celdas[k][j]) for k in arriba
                      if j < len(h.celdas[k]) and not _es_dato(h.celdas[k])])


# ---------- unir cada fila con su paciente ----------

def _digitos(v) -> str:
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return re.sub(r"\D", "", str(v)) if isinstance(v, (int, str)) and not isinstance(v, bool) else ""


def _tokens(texto: str) -> set[str]:
    return {t for t in re.findall(r"[a-zñ]{3,}", sin_tildes(texto).lower())} - _PARTICULAS


def _pistas(c: dict, no_encontrados: list[tuple[str, str]]) -> list[str]:
    """Filas sin usar con una cédula casi igual a la de este paciente, para que el médico las revise. No se cargan."""
    out = []
    for lugar, doc in no_encontrados:
        for d in c["docs"]:
            dif = sum(x != y for x, y in zip(doc, d)) if len(d) == len(doc) else 9
            if dif <= 2:
                out.append(f"{lugar}: la cédula tiene {dif} dígito{'s' if dif > 1 else ''} distinto{'s' if dif > 1 else ''}")
            elif len(doc) == len(d) - 1 and (d.startswith(doc) or d.endswith(doc)):
                out.append(f"{lugar}: a la cédula le falta un dígito")
    return out[:3]


def _agrupar_filas(filas: list[tuple[str, str, int]]) -> list[dict]:
    """[(hoja, motivo, fila)] -> un renglón por motivo: 'hoja 1, filas 24-25, 35'."""
    juntas: dict = defaultdict(list)
    for hoja, motivo, n in filas:
        juntas[(hoja, motivo)].append(n)
    out = []
    for (hoja, motivo), ns in juntas.items():
        tramos: list[list[int]] = []
        for n in sorted(ns):
            if tramos and n == tramos[-1][1] + 1:
                tramos[-1][1] = n
            else:
                tramos.append([n, n])
        texto = ", ".join(str(a) if a == b else f"{a}-{b}" for a, b in tramos)
        out.append({"donde": f"{hoja}, fila{'s' if len(ns) > 1 else ''} {texto}", "motivo": motivo})
    return out


VARIOS = "la cédula figura en más de un paciente"


def _emparejar(doc: str, claves: list[dict]) -> tuple[dict | None, str | None]:
    """(paciente, None) o (None, motivo). Manda la cédula completa (decisión de Bruno): los nombres de los archivos no
    coinciden con la planilla y el nombre puede estar escrito distinto."""
    if not doc:
        return None, "la fila no tiene cédula"
    hay = [c for c in claves if any(doc.lstrip("0") == d.lstrip("0") for d in c["docs"])]
    if len({c["id"] for c in hay}) > 1:
        return None, VARIOS
    return (hay[0], None) if hay else (None, "no coincide con ninguna historia cargada")


def _claves(r: Rutas) -> list[dict]:
    from .ingesta import _leer_claves
    return [{"id": f["id"], "docs": [d for d in (f.get("documento_detectado") or "").split() if len(d) >= 5]}
            for f in _leer_claves(r).values()]


# ---------- archivos y estado ----------

def _candidatos(r: Rutas, extensiones=EXTENSIONES) -> list[Path]:
    if not r.originales.exists():
        return []
    lugares = [r.originales] + [p for p in r.originales.iterdir() if p.is_dir()]
    return sorted(p for c in lugares for p in c.iterdir()
                  if p.is_file() and p.suffix.lower() in extensiones and not p.name.startswith(("~$", ".")))


def _ruta_estado(r: Rutas) -> Path:
    return r.privado / "planilla_estado.json"


def _leer_estado(r: Rutas) -> dict:
    try:
        return json.loads(_ruta_estado(r).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _huella(archivos: list[Path]) -> str:
    h = hashlib.sha1(str(VERSION_LECTOR).encode())
    for p in archivos:
        try:
            h.update(p.read_bytes())
        except OSError:
            h.update(b"?")
    return h.hexdigest()


def estado(r: Rutas) -> str | None:
    """None si no hay planilla; 'sin_cargar' (nueva o cambiada), 'cargada' o 'formato_no_legible'."""
    archivos = _candidatos(r)
    if not archivos:
        return "formato_no_legible" if _candidatos(r, EXTENSIONES_NO_LEGIBLES) else None
    return "cargada" if _leer_estado(r).get("huella") == _huella(archivos) else "sin_cargar"


def traer(r: Rutas, origen: Path) -> int:
    """Copia a la carpeta privada la planilla indicada (o las de una carpeta). Reemplaza la versión anterior del
    mismo archivo, esté donde esté, para que no queden dos."""
    from .ingesta import CARPETA_REFERENCIAS
    origen = Path(origen).expanduser()
    if not origen.exists():
        raise FileNotFoundError("No existe la carpeta o archivo indicado.")
    nuevos = [origen] if origen.is_file() else [
        p for p in origen.iterdir() if p.is_file() and re.search(r"registro|paraclin|laborat", _plano(p.stem))]
    nuevos = [p for p in nuevos if p.suffix.lower() in EXTENSIONES and not p.name.startswith(("~$", "."))]
    if not nuevos and origen.is_file():
        raise ValueError("El archivo indicado no es un Excel .xlsx.")
    actuales = {p.name.lower(): p for p in _candidatos(r)}
    for p in nuevos:
        destino = actuales.get(p.name.lower(), r.originales / CARPETA_REFERENCIAS / p.name)
        if destino.resolve() == p.resolve():
            continue
        destino.parent.mkdir(parents=True, exist_ok=True)
        datos = p.read_bytes()
        if destino.exists() and destino.read_bytes() != datos:
            destino.replace(destino.with_name(destino.name + ".anterior"))
        destino.write_bytes(datos)
    return len(nuevos)


# ---------- carga ----------

@dataclass
class _Lectura:
    # (paciente, momento, examen) -> [(valor, fecha, "hoja 1, fila 5", nº de TQT)]
    valores: dict = field(default_factory=lambda: defaultdict(list))
    sin_paciente: list[tuple[str, str, int]] = field(default_factory=list)
    no_encontrados: list = field(default_factory=list)  # con cédula: solo en memoria, nunca se informa
    descartados: list[dict] = field(default_factory=list)
    sin_momento: dict = field(default_factory=lambda: defaultdict(list))  # paciente -> lugares
    varios_sin_momento: bool = False
    fechas_malas: list[tuple[str, str, int]] = field(default_factory=list)
    renglones: dict = field(default_factory=lambda: defaultdict(list))  # paciente -> cómo se leyó cada renglón
    hojas: list[dict] = field(default_factory=list)
    nombrada: object = None      # (paciente, fecha) -> en cuántas páginas de su historia figura


def _cual_internacion(ids: list[str], f: date | None, fechas: dict, nombrada) -> str | None:
    """La misma persona cargada en dos pacientes, uno por internación: a cuál va un renglón, por su fecha. Primero por las
    fechas de ingreso y TQT ya extraídas; si no, por la historia que más la nombra. None si no alcanza para saberlo."""
    if not f:
        return None
    dist = sorted((min(abs((f - x).days) for x in fechas[p].values()), p) for p in ids if fechas.get(p))
    if dist and dist[0][0] <= 3 and (len(dist) == 1 or dist[1][0] > dist[0][0] + 3):
        return dist[0][1]
    if nombrada:
        veces = sorted(((nombrada(p, f), p) for p in ids), reverse=True)
        if veces[0][0] and veces[0][0] >= 2 * veces[1][0]:
            return veces[0][1]
    return None


def _leer_hoja(h: _Hoja, etiqueta: str, claves, fechas, respuesta, out: _Lectura) -> None:
    tablas = _tablas(h)
    info = {"hoja": etiqueta, "reconocida": bool(tablas)}
    out.hojas.append(info)
    if not tablas:
        filas = [f for f in h.celdas if any(v not in (None, "") for v in f)]
        if not filas:
            out.hojas.pop()
            return
        info["forma_enmascarada"] = [[enmascarar(v) for v in f if v not in (None, "")][:12] for f in filas[:4]]
        return
    info["examenes"] = sorted({ex for t in tablas for g in t.grupos for _, ex, _ in g})
    otras = [o for t in tablas for o in t.otras]
    if otras:
        info["columnas_no_reconocidas"] = otras[:20]
    de_hoja = _momento(h.titulo)
    antes = len(out.valores)
    for t in tablas:
        if not t.nombre and not t.documento:
            info["problema"] = "no se encontró la columna de cédula"
            continue
        _leer_tabla(h, t, etiqueta, de_hoja, claves, fechas, respuesta, out)
    if len(out.valores) == antes:
        info["estructura"] = _estructura(h, tablas)


def _a_fecha(v) -> date | None:
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    m = re.fullmatch(r"\s*(\d{1,2})[/\-.](\d{1,2})[/\-.](\d{4}|\d{2})\s*", v) if isinstance(v, str) else None
    try:
        return date(int(m[3]) + (2000 if len(m[3]) == 2 else 0), int(m[2]), int(m[1])) if m else None
    except ValueError:
        return None


def _leer_tabla(h, t, etiqueta, de_hoja, claves, fechas, respuesta, out: _Lectura) -> None:
    seccion = juego = None
    rotuladas = defaultdict(list)                # paciente -> [(fecha, nº del rótulo "TQT n", lugar)]
    previa = None                                # (nombre, doc, (momento, nº), fecha) del renglón anterior
    renglones = defaultdict(list)                # (paciente, juego) -> [(fecha, momento, nº de TQT, lugar, {grupo: [(examen, valor)]})]
    examenes = {j for g in t.grupos for j, _, _ in g}
    con_fecha = len(t.fecha) == 1 and not _momento(_plano(h.celdas[t.fila][t.fecha[0]]))
    for i in range(t.fila + 1, t.fin):
        fila, formatos = h.celdas[i], h.formatos[i]
        llenas = {str(v) for v in fila if v not in (None, "")}
        if not llenas:
            previa = None
            continue
        if len(llenas) == 1 and (m := _momento(_plano(next(iter(llenas))))):
            seccion, previa = m, None            # renglón de separación: "INGRESO"
            continue
        lugar = f"{etiqueta}, fila {i + 1}"
        celda = lambda j: fila[j] if j < len(fila) else None  # noqa: E731
        numeros, descartados = [], []
        for g, grupo in enumerate(t.grupos):
            for j, ex, m in grupo:
                x, motivo = _a_numero(celda(j), formatos[j] if j < len(formatos) else "", ex)
                if motivo:
                    descartados.append({"donde": lugar, "examen": ex, "motivo": motivo})
                elif x is not None:
                    numeros.append((g, ex, m, x))
        nombre = " ".join(str(celda(j)) for j in t.nombre if isinstance(celda(j), str))
        doc = next((d for j in t.documento if len(d := _digitos(celda(j))) >= 5), "")
        corridas = []                            # "Nombre Apellido (TQT 2)" escrito en la columna de la cédula
        if not nombre and not doc:
            corridas = [j for j in t.documento if _N_TQT.search(x := _plano(celda(j)))
                        and len(_tokens(_MOMENTOS["tqt"].sub(" ", x))) >= 2]
            nombre = " ".join(str(celda(j)) for j in corridas)
        if not doc:  # nombre y cédula en la misma celda
            m_doc = re.search(r"\d[\d.\-\s]{4,}\d", nombre)
            doc = _digitos(m_doc.group(0)) if m_doc else ""
        # "Nombre Apellido (TQT 2)", sin cédula, debajo de los renglones de esa persona: otro juego de ingreso y TQT
        otra = _N_TQT.search(_plano(nombre))
        nombre = _tokens(_MOMENTOS["tqt"].sub(" ", _plano(nombre)))
        if nombre:
            juego = int(otra.group(1)) if otra else None
            if not doc and previa and previa[1] and len(nombre & previa[0]) >= 2 and (
                    nombre <= previa[0] or previa[0] <= nombre):
                nombre, doc = previa[0], previa[1]
        elif doc:
            juego = None
        rotulos = [_plano(celda(j)) for j in range(len(fila)) if j not in examenes and j not in t.nombre + corridas]
        m_fila = _momento(*rotulos)
        num = next((int(m.group(1)) for x in rotulos if (m := _N_TQT.search(x))), None) if m_fila == "tqt" else None
        f_fila = celda(t.fecha[0]) if con_fecha else None
        f_fila = _a_fecha(f_fila)
        fecha_mala = bool(f_fila) and not date(2000, 1, 1) <= f_fila <= date.today()
        if fecha_mala:                           # "01/08/0203"
            f_fila = None
        motivo = "la fila no tiene nombre ni cédula"
        if not nombre and not doc and previa:
            # segundo renglón del mismo paciente, sin repetir el nombre: otro momento, o una fecha posterior
            if m_fila and (m_fila, num) != previa[2] or f_fila and (previa[4] or previa[3] and f_fila > previa[3]):
                nombre, doc = previa[0], previa[1]
            elif f_fila and previa[3]:
                motivo = "no tiene nombre ni cédula, y su fecha no es posterior a la del renglón de arriba"
        if not numeros and not descartados and not (f_fila and (nombre or doc)):
            previa = None
            continue
        previa = (nombre, doc, (m_fila, num), f_fila, fecha_mala)
        if not nombre and not doc:
            out.sin_paciente.append((etiqueta, motivo, i + 1))
            continue
        c, motivo = _emparejar(doc, claves)
        if c is None and motivo == VARIOS:
            ids = sorted({x["id"] for x in claves if any(doc.lstrip("0") == d.lstrip("0") for d in x["docs"])})
            if cual := _cual_internacion(ids, f_fila, fechas, out.nombrada):
                c = {"id": cual}
            else:
                motivo = f"la cédula figura en los Pacientes {' y '.join(ids)}, y la fecha no alcanza para saber en cuál va"
        if c is None:
            out.sin_paciente.append((etiqueta, motivo, i + 1))
            if doc:
                out.no_encontrados.append((lugar, doc))
            continue
        pid = c["id"]
        if fecha_mala:
            out.fechas_malas.append((etiqueta, "la fecha es imposible (revisar el año)", i + 1))
        out.descartados += [{**x, "paciente": pid} for x in descartados]
        m_fecha = _momento_por_fecha(f_fila, fechas.get(pid, {})) if f_fila else None
        sin = defaultdict(list)
        for g, ex, m, x in numeros:
            m = m or m_fila or seccion or de_hoja or m_fecha
            if m:
                out.valores[(pid, m, ex)].append((x, f_fila, lugar, num or juego))
            else:
                sin[g].append((ex, x))
        out.renglones[pid].append({"donde": lugar, "fecha": f"{f_fila:%d/%m/%Y}" if f_fila else None,
                                   "dice": f"TQT {num or juego}" if num or juego else m_fila,
                                   "rotulo_de_la_fila": m_fila, "valores": len(numeros),
                                   # nunca el texto real: letras -> X, dígitos -> 9
                                   "forma": [enmascarar(celda(j)) for j in range(len(fila))
                                             if j not in examenes and celda(j) not in (None, "")]})
        if numeros:
            rotuladas[pid].append((f_fila, num if m_fila == "tqt" else None, lugar))
        renglones[(pid, juego)].append((f_fila, m_fila or m_fecha, num, lugar, sin))
    varios = len(t.grupos) > 1                   # dos juegos de columnas en el mismo renglón
    if not varios:
        _ingreso_de_cada_tqt(rotuladas, out)
    for (pid, juego), filas in renglones.items():
        if not any(sin for *_, sin in filas):
            continue
        momentos = None if varios else ["tqt"] if juego and len(filas) == 1 else _por_orden(filas)
        if not momentos:
            momentos = None if juego else _por_respuesta(respuesta, len(t.grupos) if varios else len(filas))
            if varios or len(filas) > 1:
                out.varios_sin_momento = True
        for k, (f, _, num, lugar, sin) in enumerate(filas):
            for g, vals in sin.items():
                if momentos:
                    for ex, x in vals:
                        out.valores[(pid, momentos[g if varios else k], ex)].append((x, f, lugar, num or juego))
                else:
                    out.sin_momento[pid].append(lugar)


def _ingreso_de_cada_tqt(rotuladas: dict, out: _Lectura) -> None:
    """Dos renglones del mismo paciente con el mismo rótulo ("TQT 2" y "TQT 2") no son dos TQT: el más viejo es el
    ingreso de esa TQT. Si es la nº 1 y hay un renglón anterior, ese ya es el ingreso y no se toca nada."""
    for pid, filas in rotuladas.items():
        for n in {n for _, n, _ in filas if n}:
            suyas = sorted((f, lugar) for f, k, lugar in filas if k == n and f)
            if len(suyas) != 2 or sum(k == n for _, k, _ in filas) != 2 or suyas[0][0] == suyas[1][0]:
                continue
            if n == 1 and any(k != n and (f is None or f < suyas[0][0]) for f, k, _ in filas):
                continue
            for (p, m, ex), leidos in list(out.valores.items()):
                if p == pid and m == "tqt" and (mueve := [x for x in leidos if x[2] == suyas[0][1]]):
                    out.valores[(p, "ingreso", ex)] += mueve
                    if queda := [x for x in leidos if x not in mueve]:
                        out.valores[(p, m, ex)] = queda
                    else:
                        del out.valores[(p, m, ex)]


def _por_orden(filas: list[tuple]) -> list[str] | None:
    """Momento de cada renglón de un paciente (los que haga falta: puede haber varias TQT). El ingreso siempre es
    anterior a la TQT: el renglón más viejo es el ingreso y los demás, TQT. None si las fechas o los rótulos no cierran."""
    if len(filas) < 2:
        return None
    momentos = [m for _, m, *_ in filas]
    fechas = [f for f, *_ in filas]
    if None not in fechas and len(set(fechas)) == len(fechas):
        primero = fechas.index(min(fechas))
    elif momentos[0] in (None, "ingreso") and all(m == "tqt" for m in momentos[1:]):
        primero = 0                              # sin fechas, pero las demás dicen TQT
    else:
        return None
    if momentos[primero] == "tqt" or any(m == "ingreso" for k, m in enumerate(momentos) if k != primero):
        return None
    return ["ingreso" if k == primero else "tqt" for k in range(len(filas))]


def _por_respuesta(respuesta: str | None, n: int) -> list[str] | None:
    """Lo que contestó el médico, aplicado a los n juegos de valores de un paciente que no dicen de cuándo son."""
    if n == 1 and respuesta in ("ingreso", "tqt"):
        return [respuesta]
    if n == 2 and respuesta == "ingreso_primero":
        return ["ingreso", "tqt"]
    if n == 2 and respuesta == "tqt_primero":
        return ["tqt", "ingreso"]
    return None


def _momento_por_fecha(f: date, fechas: dict[str, date]) -> str | None:
    """El momento cuya fecha (ya extraída de la historia) coincide con la de la fila, con un día de margen."""
    if len(fechas) < 2:  # con una sola de las dos no se puede descartar la otra
        return None
    dist = {m: abs((f - x).days) for m, x in fechas.items()}
    cerca = [m for m, n in dist.items() if n <= 1 and n == min(dist.values())]
    return cerca[0] if len(cerca) == 1 else None


def _fechas_por_paciente(con) -> dict[str, dict[str, date]]:
    out: dict[str, dict[str, date]] = defaultdict(dict)
    for m, clave in (("ingreso", "generales.fecha_ingreso_uci"), ("tqt", "pre_tqt.fecha_tqt")):
        for f in con.execute("SELECT paciente, valor FROM datos WHERE clave=?", (clave,)):
            try:
                out[f["paciente"]][m] = date.fromisoformat(f["valor"])
            except (TypeError, ValueError):
                pass
    return out


def _reemplazable(x: dict | None) -> bool:
    """La planilla completa huecos y actualiza lo suyo. Nunca pisa lo leído de la historia ni lo corregido a mano."""
    from .visor import MARCA_MANUAL
    if x is None:
        return True
    if MARCA_MANUAL in (x["nota"] or ""):
        return False
    return x["valor"] == NO_CONSTA or x["pagina"] == ORIGEN


def cargar(r: Rutas, valores_sin_momento: str | None = None) -> dict:
    """Lee las planillas de la carpeta privada y guarda los valores. Devuelve un resumen SIN datos personales."""
    if valores_sin_momento and valores_sin_momento not in RESPUESTAS:
        raise ValueError(f"valores_sin_momento: {' | '.join(RESPUESTAS)}")
    archivos = _candidatos(r)
    if not archivos:
        if _candidatos(r, EXTENSIONES_NO_LEGIBLES):
            raise ValueError("La planilla está en un formato que no se puede leer. Hay que abrirla y guardarla como "
                             "'Libro de Excel (.xlsx)' en la misma carpeta.")
        raise FileNotFoundError("No hay ninguna planilla de Excel en la carpeta de historias.")
    previo = _leer_estado(r)
    respuesta = valores_sin_momento or previo.get("valores_sin_momento")
    claves = _claves(r)
    d = cargar_diccionario(r.diccionario)
    lectura = _Lectura()
    ilegibles = 0
    huella = _huella(archivos)
    con = db.conectar(r)
    try:
        fechas = _fechas_por_paciente(con)
        lectura.nombrada = lambda p, f: con.execute(
            "SELECT count(*) FROM paginas WHERE paciente=? AND (instr(texto, ?) OR instr(texto, ?))",
            (p, f"{f:%d/%m/%Y}", f"{f:%d/%m/%y} ")).fetchone()[0]
        n = 0
        for ruta in archivos:
            try:
                hojas = _abrir(ruta)
            except Exception:  # noqa: BLE001 - el mensaje original podría traer contenido o el nombre del archivo
                ilegibles += 1
                continue
            for h in hojas:
                n += 1
                _leer_hoja(h, f"hoja {n}", claves, fechas, respuesta, lectura)
        res = _guardar(con, d, lectura, fechas, limpiar=not ilegibles)
        pacientes = [f["id"] for f in con.execute("SELECT id FROM pacientes ORDER BY id")]
        completos = {f["id"] for f in con.execute("SELECT id FROM pacientes WHERE estado='completo'")}
    finally:
        con.close()
    from . import servicio
    duda = {x["paciente"]: x["a_confirmar"] for pid in sorted(res["cambiados"] & completos)
            for x in servicio.calcular(r, pid, recalcular=False) if "a_confirmar" in x}

    con_datos = {p for p, _, _ in lectura.valores}
    pendiente = bool(lectura.sin_momento)
    sin_fila = [p for p in pacientes if p not in con_datos | set(lectura.sin_momento)]
    pistas = {c["id"]: p for c in claves if c["id"] in sin_fila and (p := _pistas(c, lectura.no_encontrados))}
    if not ilegibles:
        _ruta_estado(r).write_text(json.dumps(
            {"huella": None if pendiente else huella, "valores_sin_momento": respuesta}), encoding="utf-8")
    salida = {
        "pacientes_con_datos_en_la_planilla": len(con_datos),
        "valores_por_momento": {m: sum(1 for _, mm, _ in lectura.valores if mm == m) for m in BLOQUES},
        "valores_nuevos_o_cambiados": res["escritos"],
        "puntajes_y_previos_completados": res["completados"],
        "distintos_a_lo_ya_cargado": res["distintos"],
        "no_cargados": lectura.descartados + res["descartados"],
        "filas_sin_paciente": _agrupar_filas(lectura.sin_paciente),
        "pacientes_sin_fila_en_la_planilla": sin_fila,
        "filas_que_podrian_ser_de": pistas,
        "fechas_a_corregir": _agrupar_filas(lectura.fechas_malas),
        "pacientes_con_varias_tqt": res["varias_tqt"],
        "fechas_distintas_a_la_historia": res["fechas_distintas"],
        "puntajes_que_darian_distinto": duda,    # quedaron los que tenía, hasta que el médico diga
        "hojas": lectura.hojas,
    }
    if ilegibles:
        salida["archivos_que_no_se_pudieron_abrir"] = ilegibles
    if lectura.sin_momento:
        opciones = "ingreso_primero o tqt_primero" if lectura.varios_sin_momento else "ingreso o tqt"
        salida["falta_saber_el_momento"] = {
            "pacientes": sorted(lectura.sin_momento),
            "renglones": {p: lectura.renglones[p] for p in sorted(lectura.sin_momento)},
            "que_hacer": "La planilla no dice si estos valores son del ingreso o del día de la TQT. Preguntale al "
                         f"médico y volvé a cargar con valores_sin_momento = {opciones}."}
    return {k: v for k, v in salida.items() if v not in ([], {}, None)}


def _numerar_tqt(lectura: _Lectura) -> dict[str, dict[tuple, tuple[int, date | None]]]:
    """Cada TQT de un paciente: {paciente: {(nº escrito, fecha): (nº, fecha)}}, en orden de fecha."""
    crudas = defaultdict(set)
    for (pid, momento, _), leidos in lectura.valores.items():
        if momento == "tqt":
            crudas[pid] |= {(num, f) for _, f, _, num in leidos}
    out = {}
    for pid, claves in crudas.items():
        orden = sorted(claves, key=lambda c: (c[1] or date.max, c[0] or 0))
        escritos = [n for n, _ in orden if n]
        if len(set(escritos)) < len(escritos):   # números repetidos: vale el orden de las fechas
            out[pid] = {c: (k, c[1]) for k, c in enumerate(orden, 1)}
            continue
        libres = (n for n in range(1, len(orden) + max(escritos, default=0) + 1) if n not in escritos)
        out[pid] = {c: (c[0] or next(libres), c[1]) for c in orden}
    return out


def _guardar(con, d, lectura: _Lectura, fechas: dict, limpiar: bool) -> dict:
    """Todas las filas van a la tabla 'paraclinicas' (una TQT o varias). Las variables del diccionario toman el ingreso
    y UNA TQT: la que coincide con la fecha de TQT extraída de la historia o, si no se sabe, la primera."""
    tqts = _numerar_tqt(lectura)
    elegida, varias = {}, {}
    for pid, t in tqts.items():
        f_hist = fechas.get(pid, {}).get("tqt")
        iguales = [n for n, f in t.values() if f and f_hist and abs((f - f_hist).days) <= 1]
        elegida[pid] = iguales[0] if len(iguales) == 1 else min(n for n, _ in t.values())
        if len(t) > 1:
            varias[pid] = {"tqt": {str(n): f"{f:%d/%m/%Y}" if f else "sin fecha" for n, f in t.values()},
                           "usada_en_variables_y_puntajes": elegida[pid],
                           "elegida_por": "coincide con la fecha de TQT de la historia" if len(iguales) == 1
                           else "es la primera: confirmar con el médico"}
    # ingreso 0 = el principal; ingreso n = el que acompaña a la TQT n, si la planilla trae uno propio
    ingresos = defaultdict(dict)
    for (pid, momento, _), leidos in lectura.valores.items():
        if momento == "ingreso":
            ingresos[pid].update({num or 0: f for _, f, _, num in leidos})
    for pid, x in varias.items():
        propios = {str(n): f"{f:%d/%m/%Y}" if f else "sin fecha" for n, f in sorted(ingresos[pid].items()) if n}
        if propios:
            x["con_ingreso_propio"] = propios
    distintas = defaultdict(dict)                # la fecha de la planilla no es la de la historia: se carga igual y se avisa
    for pid, hist in fechas.items():
        de_planilla = {"tqt": next((f for n, f in tqts.get(pid, {}).values() if n == elegida.get(pid)), None),
                       "ingreso": ingresos[pid].get(elegida.get(pid), ingresos[pid].get(0))}
        for m, f in de_planilla.items():
            if f and hist.get(m) and abs((f - hist[m]).days) > 1:
                distintas[pid][m] = {"planilla": f"{f:%d/%m/%Y}", "historia": f"{hist[m]:%d/%m/%Y}"}
    por_momento = defaultdict(list)              # (paciente, momento, nº, examen) -> leídos
    for (pid, momento, ex), leidos in lectura.valores.items():
        for x, f, lugar, num in leidos:
            por_momento[(pid, momento, tqts[pid][(num, f)][0] if momento == "tqt" else num or 0, ex)].append((x, f, lugar))
    if limpiar and lectura.valores:
        con.execute("DELETE FROM paraclinicas")
    res = {"varias_tqt": varias, "fechas_distintas": dict(distintas), "escritos": 0, "completados": 0, "distintos": [], "descartados": [], "cambiados": set()}
    vigentes = set()                 # (paciente, clave) que la planilla respalda hoy
    actuales: dict[str, dict] = {}
    existentes = {f["id"] for f in con.execute("SELECT id FROM pacientes")}
    for (pid, momento, num, ex), leidos in sorted(por_momento.items(), key=lambda x: x[0]):
        if pid not in existentes:
            continue
        donde = " y ".join(dict.fromkeys(l for _, _, l in leidos))
        if len({x for x, _, _ in leidos}) > 1:
            res["descartados"].append({"donde": donde, "paciente": pid, "examen": ex, "momento": momento,
                                       "motivo": "hay valores distintos para el mismo momento"})
            continue
        valor, fecha, _ = leidos[0]
        if pid not in actuales:
            actuales[pid] = db.valores_de(con, pid)
        cuando = "al ingreso" if momento == "ingreso" else "día de la TQT" + (f" nº {num}" if pid in varias else "")
        nota = f"planilla de paraclínicas, {cuando}" + (f" ({fecha:%d/%m/%Y})" if fecha else "")
        v = d.por_clave.get(f"{BLOQUES[momento]}.{ex}")
        try:
            limpio = validar(v, valor) if v else valor
        except ValueError:
            res["descartados"].append({"donde": donde, "paciente": pid, "examen": ex, "momento": momento,
                                       "motivo": "fuera del rango posible: revisar el valor o la unidad"})
            continue
        con.execute("INSERT OR REPLACE INTO paraclinicas VALUES (?,?,?,?,?,?)",
                    (pid, momento, num, fecha.isoformat() if fecha else None, ex, limpio))
        propia = elegida.get(pid, 0)
        if num != (propia if momento == "tqt" or propia in ingresos[pid] else 0):
            continue
        for clave in [f"{BLOQUES[momento]}.{ex}"] + DESTINOS.get((momento, ex), []):
            v = d.por_clave.get(clave)
            if v is None:            # el médico quitó esa variable
                continue
            try:
                val = validar(v, valor)
            except ValueError:
                continue
            vigentes.add((pid, clave))
            x = actuales[pid].get((v.bloque, v.nombre))
            if not _reemplazable(x):
                if x["valor"] != val:
                    res["distintos"].append({"paciente": pid, "variable": clave, "planilla": val,
                                             "ya_cargado": x["valor"], "origen": x["pagina"]})
                continue
            if x and x["valor"] == val and x["pagina"] == ORIGEN and x["nota"] == nota:
                continue
            db.guardar_valor(con, pid, v.bloque, v.nombre, val, ORIGEN, nota)
            res["cambiados"].add(pid)
            if v.bloque in BLOQUES.values():
                res["escritos"] += 1
            else:
                res["completados"] += 1
    if limpiar and lectura.valores:
        # lo que antes salió de la planilla y ya no está ahí (por ejemplo, una fila corregida a otro paciente)
        for f in con.execute("SELECT * FROM valores WHERE pagina=?", (ORIGEN,)).fetchall():
            clave = f"{f['bloque']}.{f['variable']}"
            if (f["paciente"], clave) not in vigentes and _reemplazable(
                    {"valor": None, "pagina": ORIGEN, "nota": f["nota"]}):
                con.execute("DELETE FROM valores WHERE paciente=? AND bloque=? AND variable=?",
                            (f["paciente"], f["bloque"], f["variable"]))
                res["cambiados"].add(f["paciente"])
    con.commit()
    return res


def otras_tqt(con) -> dict[str, dict[int, dict]]:
    """Las TQT que no son la usada en las variables: {paciente: {nº: {"fecha": ..., examen: valor}}}. Son las que
    tienen más de una; se devuelven todas, para poder compararlas."""
    out: dict = defaultdict(lambda: defaultdict(dict))
    for f in con.execute("SELECT * FROM paraclinicas WHERE momento='tqt' AND paciente IN (SELECT paciente FROM "
                         "paraclinicas WHERE momento='tqt' GROUP BY paciente HAVING count(DISTINCT numero) > 1) "
                         "ORDER BY paciente, numero"):
        out[f["paciente"]][f["numero"]].update({"fecha": f["fecha"], f["examen"]: f["valor"]})
    return {p: dict(x) for p, x in out.items()}


def cargar_si_hay(r: Rutas) -> dict | None:
    """Después de cargar historias: suma la planilla a las nuevas. Un problema acá no frena la carga de historias."""
    if estado(r) is None:
        return None
    try:
        return cargar(r)
    except (ValueError, OSError) as e:
        return {"problema": str(e) if isinstance(e, ValueError) else "no se pudo leer la planilla"}
