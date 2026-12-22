"""Carga del diccionario de variables y validación de los valores que guarda la IA."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import yaml

NO_CONSTA = "no_consta"
ESTADOS = ("si", "no", NO_CONSTA)
TIPOS = {"entero", "decimal", "texto", "categoria", "lista", "estado", "calculado", "fecha"}


@dataclass
class Variable:
    bloque: str
    nombre: str
    tipo: str
    unidad: str | None = None
    rango: list[float] | None = None
    valores: list[str] = field(default_factory=list)
    nota: str | None = None

    @property
    def clave(self) -> str:
        return f"{self.bloque}.{self.nombre}"


@dataclass
class Diccionario:
    reglas: list[str]
    bloques: list[dict]          # [{id, titulo, variables: [Variable]}]
    por_clave: dict[str, Variable]

    def variables(self) -> list[Variable]:
        return [v for b in self.bloques for v in b["variables"]]


def _sumar_nuevas(datos: dict) -> dict:
    """Si el diccionario del Vault es de una versión anterior a la plantilla, le agrega (solo en memoria) las
    variables y bloques nuevos de la plantilla. Lo que ya tiene el Vault no se toca."""
    from importlib import resources
    base = yaml.safe_load(resources.files("tesis_core.plantillas").joinpath("diccionario.yaml")
                          .read_text(encoding="utf-8"))
    if int(datos.get("version") or 0) >= int(base.get("version") or 0):
        return datos
    propios = {b["id"]: b for b in datos["bloques"]}
    version = int(datos.get("version") or 0)
    for b in base["bloques"]:
        # 'desde' = versión en que se agregó el bloque (sin marca: 3 o anterior). Lo que el Vault ya había recibido
        # no se vuelve a sumar, porque si falta es que el médico lo quitó.
        if version >= int(b.get("desde") or 3):
            continue
        if b["id"] not in propios:
            datos["bloques"].append(b)
            continue
        vs = propios[b["id"]].setdefault("variables", {})
        for nombre, spec in b["variables"].items():
            vs.setdefault(nombre, spec)
    return datos


def cargar(ruta: Path) -> Diccionario:
    datos = _sumar_nuevas(yaml.safe_load(ruta.read_text(encoding="utf-8")))
    bloques, por_clave = [], {}
    for b in datos["bloques"]:
        vs = []
        for nombre, spec in b["variables"].items():
            spec = spec or {}
            tipo = spec.get("tipo", "texto")
            if tipo not in TIPOS:
                raise ValueError(f"Tipo desconocido '{tipo}' en {b['id']}.{nombre}")
            v = Variable(b["id"], nombre, tipo, spec.get("unidad"), spec.get("rango"),
                         list(spec.get("valores", [])), spec.get("nota"))
            vs.append(v)
            por_clave[v.clave] = v
        bloques.append({"id": b["id"], "titulo": b.get("titulo", b["id"]), "variables": vs})
    return Diccionario(datos.get("reglas", []), bloques, por_clave)


def validar(v: Variable, valor):
    """Devuelve el valor normalizado o lanza ValueError con un mensaje claro."""
    if v.tipo == "calculado":
        raise ValueError(f"{v.clave} se calcula automáticamente; no se carga.")
    if isinstance(valor, str) and valor.strip().lower() in (NO_CONSTA, "no consta"):
        return NO_CONSTA
    if valor is None:
        raise ValueError(f"{v.clave}: valor vacío. Si no figura en la historia usá 'no_consta'.")

    if v.tipo in ("entero", "decimal"):
        try:
            num = float(str(valor).replace(",", "."))
        except ValueError:
            raise ValueError(f"{v.clave}: '{valor}' no es un número.") from None
        if v.tipo == "entero":
            if num != int(num):
                raise ValueError(f"{v.clave}: debe ser entero (recibido {valor}).")
            num = int(num)
        if v.rango and not (v.rango[0] <= num <= v.rango[1]):
            raise ValueError(f"{v.clave}: {num} fuera de rango {v.rango} {v.unidad or ''}. "
                             "Revisá la unidad o anotá la duda en 'nota'.")
        return num

    if v.tipo == "fecha":
        return _fecha(v, valor)

    if v.tipo == "estado":
        s = str(valor).strip().lower()
        s = {"sí": "si", "yes": "si", "true": "si", "false": "no"}.get(s, s)
        if s not in ESTADOS:
            raise ValueError(f"{v.clave}: debe ser si / no / no_consta (recibido '{valor}').")
        return s

    if v.tipo == "categoria":
        s = str(valor).strip()
        if s not in v.valores:
            raise ValueError(f"{v.clave}: '{s}' no es válido. Opciones: {', '.join(v.valores)}.")
        return s

    if v.tipo == "lista":
        items = valor if isinstance(valor, list) else [x.strip() for x in str(valor).split(",")]
        malos = [x for x in items if x not in v.valores]
        if malos:
            raise ValueError(f"{v.clave}: {malos} no válidos. Opciones: {', '.join(v.valores)}.")
        return items

    return str(valor).strip()  # texto


def _fecha(v: Variable, valor) -> str:
    """Fecha real: acepta 24/06/2023, 24-6-23 o 2023-06-24 y la guarda como AAAA-MM-DD (así ordena y filtra bien)."""
    s = str(valor).strip()
    m = re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", s)
    if m:
        y, mth, d = (int(x) for x in m.groups())
    else:
        m = re.fullmatch(r"(\d{1,2})[/\-.](\d{1,2})[/\-.](\d{4}|\d{2})", s)
        if not m:
            raise ValueError(f"{v.clave}: '{valor}' no es una fecha. Usá día/mes/año, por ejemplo 24/06/2023.")
        d, mth, y = (int(x) for x in m.groups())
        if y < 100:
            y += 2000
    try:
        f = date(y, mth, d)
    except ValueError:
        raise ValueError(f"{v.clave}: '{valor}' no es una fecha válida.") from None
    if not 2000 <= f.year <= 2100:
        raise ValueError(f"{v.clave}: el año {f.year} no parece correcto.")
    return f.isoformat()
