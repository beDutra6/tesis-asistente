"""Servidor MCP local (stdio). Capa fina sobre `servicio`: mismas operaciones que el CLI.

No expone la carpeta privada ni la ingesta de originales con datos: la ingesta devuelve solo un resumen.
"""
from __future__ import annotations

import json
from pathlib import Path

from mcp.server import MCPServer

from . import servicio as s
from .ingesta import abrir_carpeta, buscar_numero, estado_general, importar, ingestar
from .vault import inicializar, rutas

INSTRUCCIONES = """Vault local de la monografía (traqueostomía percutánea guiada por FBC, serie de casos en UCI).
Todo el texto está anonimizado. Los pacientes se nombran "Paciente 001". Las fechas son días relativos
("[Día 5]" = 5 días después del ingreso). Reglas: no inventar datos (usar no_consta), citar la página de origen,
no inventar siglas. Antes de extraer, leé el diccionario con `diccionario`. Usá `mapa` y `buscar` para ubicar
páginas en lugar de leer la historia completa.
Al comenzar cada conversación llamá a `estado_inicial`. Si no está configurado, seguí el skill `bienvenida`
antes que cualquier otra cosa. El usuario es médico y no técnico: nunca le muestres rutas, comandos ni
nombres de herramientas."""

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
def estado_inicial() -> str:
    """Llamar al comenzar. Dice si la herramienta ya está configurada, cuántas historias esperan ser cargadas y
    cómo van los pacientes (pendiente / en_proceso / completo). No crea nada ni muestra datos personales."""
    return _ok(estado_general, _r())


@app.tool()
def abrir_carpeta_historias() -> str:
    """Crea las carpetas si faltan y abre en la pantalla del usuario la carpeta donde tiene que dejar los PDF
    de las historias clínicas (en el Finder o el Explorador de archivos)."""
    r = _r()
    inicializar(r)
    try:
        abrir_carpeta(r)
    except OSError:
        return f"No pude abrir la carpeta. Está en: {r.originales}"
    return "Listo: se abrió la carpeta de historias en la pantalla del usuario."


@app.tool()
def numero_de_paciente(texto: str) -> str:
    """Si el usuario nombra a un paciente por su nombre o por el nombre del archivo, devuelve su número
    (ej. 004). La búsqueda se hace localmente y devuelve SOLO el número, nunca datos personales."""
    ids = buscar_numero(_r(), texto)
    return ", ".join(ids) if ids else "No encontré ningún paciente con eso."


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
def importar_historias(carpeta: str, motor: str = "rapido") -> str:
    """Trae las historias de un paciente (o de varios) e ingresa las nuevas, todo en un paso: crea el Vault si
    falta, copia los PDF de `carpeta` (una carpeta o un PDF) a la carpeta privada, los anonimiza y los carga.
    Varios PDF del mismo paciente se unen solos (subcarpeta propia o mismo nombre con una parte entre
    paréntesis, como "Historia (DO).pdf"). Los archivos que empiezan con "Registro" se guardan como referencia
    y no se ingresan. Devuelve el número de cada paciente y el estado de su anonimización, sin datos personales."""
    r = _r()
    inicializar(r)
    return _ok(importar, r, Path(carpeta), motor, lambda *_: None)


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


@app.tool()
def tabla_valores(variables: list[str], pacientes: list[str] | None = None, con_pagina: bool = False) -> str:
    """Tabla compacta (markdown) de los valores cargados: una fila por paciente, una columna por variable.
    variables: 'bloque.variable', el nombre ('edad') o parte ('apache' trae todas las de APACHE).
    pacientes: números ('1', '005') o None para todos. con_pagina agrega la página de origen.
    s/d = no consta en la historia; — = todavía no cargado."""
    return _ok(s.tabla, _r(), pacientes, variables, con_pagina)


@app.tool()
def abrir_visor() -> str:
    """Abre en el navegador de la computadora la pantalla de pacientes: listado filtrable y ordenable, detalle
    de cada uno y edición de valores (cada cambio se guarda en la base, marcado como corrección a mano).
    Todo queda en la computadora: la sirve este mismo proceso solo para el navegador local. Solo tiene los
    datos ya extraídos (anonimizados). Para ver datos cargados después, recargar la página o volver a llamarla."""
    from . import visor

    def _abrir():
        r = _r()
        url = visor.servir(r)
        visor.generar(r)  # copia de solo lectura, por si se cierra Claude
        if not visor.abrir_url(url):
            return ("No pude abrir el navegador solo. Pedile al usuario que copie esta dirección en su navegador "
                    f"(es local, de su computadora): {url}")
        return "Listo: se abrió la pantalla de pacientes en el navegador del usuario. Se puede editar mientras Claude esté abierto."
    return _ok(_abrir)


def main() -> None:
    app.run("stdio")


if __name__ == "__main__":
    main()
