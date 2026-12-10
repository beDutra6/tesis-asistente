"""Servidor MCP local (stdio). Capa fina sobre `servicio`: mismas operaciones que el CLI.

No expone la carpeta privada ni la ingesta de originales con datos: la ingesta devuelve solo un resumen.
"""
from __future__ import annotations

import json

from mcp.server import MCPServer

from . import servicio as s
from .ingesta import ingestar
from .vault import inicializar, rutas

INSTRUCCIONES = """Vault local de la monografía (traqueostomía percutánea guiada por FBC, serie de casos en UCI).
Todo el texto está anonimizado. Los pacientes se nombran "Paciente 001". Las fechas son días relativos
("[Día 5]" = 5 días después del ingreso). Reglas: no inventar datos (usar no_consta), citar la página de origen,
no inventar siglas. Antes de extraer, leé el diccionario con `diccionario`. Usá `mapa` y `buscar` para ubicar
páginas en lugar de leer la historia completa."""

app = MCPServer("tesis", instructions=INSTRUCCIONES)


def _r():
    return rutas()


def _ok(fn, *a, **k) -> str:
    try:
        res = fn(*a, **k)
    except (s.ErrorTesis, FileNotFoundError, ValueError) as e:
        return f"Error: {e}"
    return res if isinstance(res, str) else json.dumps(res, ensure_ascii=False, indent=1)


@app.tool()
def preparar_vault() -> str:
    """Crea el Vault y la carpeta privada si no existen. Devuelve las rutas."""
    r = _r()
    inicializar(r)
    return f"Vault: {r.vault}\nCopiar los PDF originales a: {r.originales}"


@app.tool()
def ingestar_historias(motor: str = "rapido", rehacer: bool = False) -> str:
    """Procesa y anonimiza los PDF de la carpeta privada de originales. Devuelve solo un resumen sin datos personales.
    motor: 'rapido' (texto digital) o 'docling' (tablas / escaneados, más lento)."""
    r = _r()
    inicializar(r)
    return _ok(ingestar, r, None, motor, rehacer, lambda *_: None)


@app.tool()
def listar_pacientes(estado: str | None = None) -> str:
    """Lista pacientes con estado (pendiente / en_proceso / completo), páginas y variables cargadas."""
    return _ok(s.pacientes, _r(), estado)


@app.tool()
def ver_diccionario(bloque: str | None = None) -> str:
    """Reglas y variables a extraer (bloque.variable, tipo, unidad, valores válidos)."""
    return _ok(s.diccionario, _r(), bloque)


@app.tool()
def mapa_paciente(paciente: str) -> str:
    """Índice de páginas de un paciente: primera línea y secciones detectadas (ingreso, TQT, FBC, laboratorio, ORL...)."""
    return _ok(s.mapa, _r(), paciente)


@app.tool()
def leer_paginas(paciente: str, desde: int, hasta: int | None = None) -> str:
    """Lee páginas anonimizadas de un paciente (máximo 25 por llamada)."""
    return _ok(s.leer, _r(), paciente, desde, hasta)


@app.tool()
def buscar_texto(consulta: str, paciente: str | None = None, limite: int = 20) -> str:
    """Busca palabras en las historias (sin importar tildes; 'traqueo' encuentra 'traqueostomía').
    Devuelve paciente, página y fragmento."""
    return _ok(s.buscar, _r(), consulta, paciente, limite)


@app.tool()
def guardar_variables(paciente: str, datos: dict) -> str:
    """Guarda variables de un paciente. datos = {"bloque.variable": {"valor": ..., "pagina": "12", "nota": "opcional"}}.
    Si no figura en la historia: {"valor": "no_consta"} (sin página). Devuelve las guardadas y los errores a corregir."""
    return _ok(s.guardar, _r(), paciente, datos)


@app.tool()
def ver_paciente(paciente: str) -> str:
    """Todo lo cargado de un paciente, con página de origen, y las variables que faltan."""
    return _ok(s.ver, _r(), paciente)


@app.tool()
def marcar_paciente(paciente: str, estado: str, nota: str | None = None) -> str:
    """Cambia el estado: pendiente | en_proceso | completo. Al completar se calculan los puntajes."""
    return _ok(s.marcar, _r(), paciente, estado, nota)


@app.tool()
def calcular_puntajes(paciente: str | None = None) -> str:
    """Calcula APACHE II, SOFA, PaFi e IMC desde los componentes (de un paciente o de todos)."""
    return _ok(s.calcular, _r(), paciente)


@app.tool()
def reporte_calidad() -> str:
    """Estado de todos los pacientes: variables cargadas, no_consta, puntajes y anonimización."""
    return _ok(s.reporte, _r())


@app.tool()
def consultar_sql(sql: str) -> str:
    """SQL de solo lectura. Vista principal: datos(paciente, bloque, variable, clave, valor, pagina, nota).
    También: pacientes(id, paginas, estado, anonimizacion, nota). Ej.:
    SELECT valor, count(*) FROM datos WHERE clave='complicaciones_procedimiento.hemorragia' GROUP BY valor"""
    return _ok(s.consultar, _r(), sql)


@app.tool()
def exportar_dataset() -> str:
    """Genera exportes/dataset.xlsx, dataset.json y un resumen por paciente en el Vault."""
    return _ok(s.exportar, _r())


def main() -> None:
    app.run("stdio")


if __name__ == "__main__":
    main()
