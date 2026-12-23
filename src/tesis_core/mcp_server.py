"""Servidor MCP local (stdio). Capa fina sobre `servicio`: mismas operaciones que el CLI.

No expone la carpeta privada ni la ingesta de originales con datos: la ingesta devuelve solo un resumen.
"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from mcp.server import MCPServer

from . import db
from . import paraclinicas as pc
from . import servicio as s
from .ingesta import abrir_carpeta, buscar_numero, estado_general, importar, ingestar
from .vault import inicializar, rutas

INSTRUCCIONES = """Vault local de la monografía (traqueostomía percutánea guiada por FBC, serie de casos en UCI).
Todo el texto está anonimizado. Los pacientes se nombran "Paciente 001". Las fechas son las reales y llevan al lado
el día relativo ("24/06/2023 [Día 5]" = 5 días después del ingreso). Reglas: no inventar datos (usar no_consta), citar la página de origen,
no inventar siglas. Antes de extraer, leé el diccionario con `diccionario`. Usá `mapa` y `buscar` para ubicar
páginas en lugar de leer la historia completa.
Al comenzar cada conversación llamá a `estado_inicial`. Si no está configurado, seguí el skill `bienvenida`
antes que cualquier otra cosa. El usuario es médico y no técnico: nunca le muestres rutas, comandos ni
nombres de herramientas. Respuestas claras y concisas; preguntas directas, de a una.
Reglas del médico: `estado_inicial` trae las reglas que pidió aplicar siempre; respetalas en todo. Si en la
conversación dice algo que suena a regla general ("esto es obligatorio", "siempre", "nunca", una preferencia de
formato o de criterio), preguntale en una línea: "¿Querés que aplique siempre?". Solo si dice que sí, guardala con
`agregar_regla`. Si quiere calcular SOFA, SOFA 2 o SAPS 3 de otra forma, seguí el skill `puntajes`: esa cuenta la guarda y la
hace el programa, no vos. Ante la duda, preguntá; no asumas criterios clínicos ni de formato."""

app = MCPServer("tesis", instructions=INSTRUCCIONES)


def _version_en_disco() -> str | None:
    """Versión del plugin según su plugin.json en disco (cambia apenas se actualiza el plugin)."""
    import os
    raiz = os.environ.get("CLAUDE_PLUGIN_ROOT")
    candidatos = [Path(raiz)] if raiz else []
    candidatos.append(Path(__file__).resolve().parents[2])  # instalación editable: raíz del repo
    for c in candidatos:
        p = c / ".claude-plugin" / "plugin.json"
        if p.exists():
            try:
                return json.loads(p.read_text(encoding="utf-8")).get("version")
            except (OSError, ValueError):
                return None
    return None


def _version_cargada() -> str:
    try:
        from importlib.metadata import version
        return version("tesis-asistente")
    except Exception:  # noqa: BLE001
        return _version_en_disco() or "desconocida"


VERSION_CARGADA = _version_cargada()


def _r():
    return rutas()


def _con_copia():
    """Igual que _r(), pero deja una copia de la base antes del primer cambio del día."""
    r = _r()
    try:
        db.copia(r, VERSION_CARGADA)
    except (OSError, sqlite3.Error):             # sin espacio o en uso: no frena el trabajo
        pass
    return r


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
    def _estado():
        from . import monografia as m
        r = _r()
        e = estado_general(r)
        e["version_asistente"] = VERSION_CARGADA
        nueva = _version_en_disco()
        if nueva and nueva != VERSION_CARGADA:
            e["ATENCION"] = (f"El plugin se actualizó a la versión {nueva}, pero sigue funcionando la {VERSION_CARGADA}: "
                             "faltan herramientas nuevas. Pedile al usuario que cierre Claude por completo (también "
                             "desde el ícono junto al reloj, 'Salir') y lo vuelva a abrir. No le digas que falta algo "
                             "en el plugin.")
        if e.get("configurado"):
            e["reglas"] = m.resumen_reglas(r) or "Sin reglas guardadas."
            e["monografia_guia_lista"] = m.estado(r)["lista"]
            from . import variables as v
            e["variables_revisadas_por_el_medico"] = v.revisadas(r)
            faltan = v.completos_con_faltantes(r)
            if faltan:
                e["pacientes_completos_con_variables_sin_cargar"] = faltan
            from . import criterios, previos
            if aviso := previos.aviso(r):
                e["puntajes_que_ya_tiene"] = aviso
            if aviso := criterios.aviso(r):
                e["como_calcular_puntajes"] = aviso
            from . import bitacora as b
            e["pendientes_en_bitacora"] = b.ver(r, tipo="pendiente", ultimas=10)
        return e
    return _ok(_estado)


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
    r = _con_copia()
    inicializar(r)

    def _ingestar():
        from .duplicados import unir_vacios
        pacientes = ingestar(r, None, motor, rehacer, lambda *_: None)
        juntados = unir_vacios(r)
        planilla = pc.cargar_si_hay(r)
        if not planilla and not juntados:
            return pacientes
        return {"pacientes": pacientes, **({"repetidos_que_se_juntaron": juntados} if juntados else {}),
                **({"planilla_de_paraclinicas": planilla} if planilla else {})}
    return _ok(_ingestar)


@app.tool()
def importar_historias(carpeta: str, motor: str = "rapido") -> str:
    """Trae las historias de un paciente (o de varios) e ingresa las nuevas, todo en un paso: crea el Vault si
    falta, copia los PDF de `carpeta` (una carpeta o un PDF) a la carpeta privada, los anonimiza y los carga.
    Varios PDF del mismo paciente se unen solos (subcarpeta propia o mismo nombre con una parte entre
    paréntesis, como "Historia (DO).pdf"). Los PDF que empiezan con "Registro" se guardan como referencia
    y no se ingresan. Si hay un Excel de paraclínicas, también lo suma. Devuelve el número de cada paciente y el estado de su anonimización, sin datos personales."""
    r = _con_copia()
    inicializar(r)

    def _importar():
        res = importar(r, Path(carpeta), motor, lambda *_: None)
        planilla = pc.cargar_si_hay(r)
        return {**res, "planilla_de_paraclinicas": planilla} if planilla else res
    return _ok(_importar)


@app.tool()
def cargar_paraclinicas(archivo: str | None = None, valores_sin_momento: str | None = None) -> str:
    """Lee el Excel de paraclínicas del médico (Hb, leucocitos, plaquetas, creatininemia, BT, TP, INR; al ingreso y
    el día de la TQT) y suma los valores a cada paciente. La planilla tiene nombres y cédulas: se lee solo en la
    computadora y acá llegan únicamente números de paciente y valores. Nunca abrir el Excel de otra forma.
    archivo: solo si el médico dijo dónde está; si ya la dejó en la carpeta de historias, no hace falta.
    valores_sin_momento: solo si el resultado trae `falta_saber_el_momento`, y con lo que contestó el médico:
    ingreso | tqt (un solo juego de valores) | ingreso_primero | tqt_primero (dos juegos). Queda recordado."""
    r = _con_copia()
    inicializar(r)

    def _cargar():
        if archivo:
            pc.traer(r, Path(archivo))
        return pc.cargar(r, valores_sin_momento)
    return _ok(_cargar)


@app.tool()
def revisar_no_consta(paciente: str | None = None) -> str:
    """Busca en la historia los datos que quedaron como no_consta y dice en qué páginas podrían estar. Sin paciente: cuántos
    tiene cada uno de los completos. Suma la diuresis anotada por turno. No carga nada."""
    from . import revision
    return _ok(revision.revisar, _r(), paciente)


@app.tool()
def peores_valores(paciente: str, desde: str, hasta: str) -> str:
    """El valor más bajo y el más alto de cada signo registrado con fecha y hora (temperatura, PAM, PAS, FC, FR, FiO2, PaO2, PaCO2,
    PaFi, pH, Glasgow) y la suma de la diuresis, con su página. desde/hasta: "15/01/2020 10:30". No carga nada.
    APACHE II: 24 h desde el ingreso a UCI. SOFA y SOFA 2: 24 h antes de la TQT. SAPS 3: 1 h antes y después del ingreso."""
    from . import signos
    return _ok(signos.peores, _r(), paciente, desde, hasta)


@app.tool()
def unir_pacientes(conservar: str, repetido: str, aplicar: bool = False) -> str:
    """Une dos pacientes que son la MISMA historia cargada dos veces (`historias_repetidas` en estado_inicial). Queda
    `conservar`, con lo que ya tenía más lo que solo tenga el otro. Con aplicar=False solo muestra qué pasaría;
    aplicar=True únicamente cuando el médico lo vio y dijo que sí. Dos internaciones de una persona no se unen."""
    from . import duplicados
    return _ok(duplicados.unir, _r(), conservar, repetido, aplicar)


@app.tool()
def listar_pacientes(estado: str | None = None) -> str:
    """Lista pacientes con estado (pendiente / en_proceso / completo), páginas y variables cargadas."""
    return _ok(s.pacientes, _r(), estado)


@app.tool()
def ver_diccionario(bloque: str | None = None) -> str:
    """Reglas y variables a extraer (bloque.variable, tipo, unidad, valores válidos)."""
    return _ok(s.diccionario, _r(), bloque)


@app.tool()
def tabla_variables(bloque: str | None = None) -> str:
    """Tabla breve de las variables (por sección) para mostrarle al médico: nombre, tipo, opciones o unidad y nota."""
    from . import variables as v
    return _ok(v.tabla, _r(), bloque)


@app.tool()
def agregar_variable(bloque: str, nombre: str, tipo: str, opciones: list[str] | None = None,
                     unidad: str | None = None, rango: list[float] | None = None, nota: str | None = None,
                     titulo_bloque: str | None = None) -> str:
    """Agrega una variable al diccionario del médico (solo con su confirmación explícita).
    tipo: entero | decimal | texto | estado (si/no) | categoria (una opción) | lista (varias opciones) | fecha (fecha real).
    bloque: id de una sección existente, o uno nuevo con titulo_bloque. nota: cómo se define o dónde buscarla.
    Devuelve en cuántos pacientes ya cargados falta completarla."""
    from . import variables as v
    return _ok(v.agregar, _r(), bloque, nombre, tipo, opciones, unidad, rango, nota, titulo_bloque)


@app.tool()
def cambiar_variable(clave: str, tipo: str | None = None, opciones: list[str] | None = None,
                     unidad: str | None = None, rango: list[float] | None = None, nota: str | None = None) -> str:
    """Cambia la definición de una variable (bloque.variable), solo con confirmación del médico. Solo se tocan los
    campos que se pasan. Avisa qué pacientes tienen valores que ya no cumplen la nueva definición."""
    from . import variables as v
    return _ok(v.cambiar, _r(), clave, tipo, opciones, unidad, rango, nota)


@app.tool()
def quitar_variable(clave: str) -> str:
    """Quita una variable del diccionario (solo con confirmación del médico). Los valores cargados no se borran."""
    from . import variables as v
    return _ok(v.quitar, _r(), clave)


@app.tool()
def confirmar_variables() -> str:
    """Anota que el médico revisó las variables y está de acuerdo. No se le vuelven a mostrar hasta que cambien."""
    from . import variables as v
    return _ok(v.confirmar, _r())


@app.tool()
def pacientes_sin_variable(clave: str) -> str:
    """Pacientes que todavía no tienen cargada esa variable (para completar una variable nueva)."""
    from . import variables as v
    return _ok(lambda: ", ".join(v.pacientes_sin(_r(), clave)) or "Todos la tienen cargada.")


@app.tool()
def agregar_regla(texto: str, ambito: str = "general", obligatoria: bool = True) -> str:
    """Guarda una regla del médico para aplicarla siempre. SOLO después de que el médico dijo que sí a
    "¿Querés que aplique siempre?". texto: la regla en una frase clara, en sus palabras.
    ambito: general | extraccion | datos | monografia. obligatoria=False si es una preferencia."""
    from . import monografia as m
    return _ok(m.agregar_regla, _r(), texto, ambito, obligatoria)


@app.tool()
def ver_reglas(ambito: str | None = None) -> str:
    """Reglas guardadas por el médico (todas, o las de un ámbito más las generales)."""
    from . import monografia as m
    return _ok(m.ver_reglas, _r(), ambito)


@app.tool()
def cambiar_regla(id: int, texto: str | None = None, ambito: str | None = None, obligatoria: bool | None = None) -> str:
    """Modifica una regla guardada, solo si el médico lo pide."""
    from . import monografia as m
    return _ok(m.cambiar_regla, _r(), id, texto, ambito, obligatoria)


@app.tool()
def quitar_regla(id: int) -> str:
    """Quita una regla guardada, solo si el médico lo pide."""
    from . import monografia as m
    return _ok(m.quitar_regla, _r(), id)


@app.tool()
def estado_monografia() -> str:
    """Qué documentos dejó el médico para la monografía (protocolo, ejemplos, bibliografía), qué secciones de la
    guía están armadas y cuántas reglas hay."""
    from . import monografia as m
    return _ok(m.estado, _r())


@app.tool()
def abrir_carpeta_monografia() -> str:
    """Crea y abre en la pantalla del médico la carpeta de la monografía, con las subcarpetas protocolo,
    ejemplos y bibliografia, para que deje ahí sus documentos (PDF, Word o texto)."""
    from . import monografia as m

    def _abrir():
        m.abrir_carpeta(_r())
        return "Listo: se abrió la carpeta de la monografía en la pantalla del usuario."
    return _ok(_abrir)


@app.tool()
def leer_documento(nombre: str, desde: int = 1, hasta: int | None = None) -> str:
    """Lee un documento de las carpetas de la monografía (nombre o parte del nombre), por partes.
    Los ejemplos sirven para estructura y estilo: nunca copiar su texto."""
    from . import monografia as m
    return _ok(m.leer_documento, _r(), nombre, desde, hasta)


@app.tool()
def guardar_guia(seccion: str, contenido: str) -> str:
    """Guarda una sección de la guía de la monografía (markdown), después de mostrársela al médico y que la apruebe.
    seccion: perfil | estructura | estilo | conocimiento | lista_control. Guarda la versión anterior."""
    from . import monografia as m
    return _ok(m.guardar_guia, _r(), seccion, contenido)


@app.tool()
def ver_guia(seccion: str | None = None) -> str:
    """La guía de la monografía (todas las secciones o una) más las reglas de la monografía. Leerla antes de
    escribir cualquier parte."""
    from . import monografia as m
    return _ok(m.ver_guia, _r(), seccion)


@app.tool()
def anotar_bitacora(tipo: str, texto: str, motivo: str | None = None, ambito: str = "general") -> str:
    """Anota en la bitácora del trabajo. tipo: decision (algo que el médico definió) | consulta (duda
    discutida y conclusión) | pendiente (quedó por decidir o hacer) | avance | cambio.
    ambito: general | extraccion | datos | monografia. texto: qué, en una o dos frases; motivo: por qué.
    Las decisiones se anotan después de que el médico las confirma. Cambios en variables, reglas, guía,
    secciones y correcciones de datos se anotan solos."""
    from . import bitacora as b
    return _ok(b.anotar, _r(), tipo, texto, motivo, ambito)


@app.tool()
def ver_bitacora(tipo: str | None = None, ambito: str | None = None, buscar: str | None = None,
                 ultimas: int = 30, incluir_automaticas: bool = True) -> str:
    """Bitácora (lo más nuevo primero): qué se decidió, cambió o avanzó y por qué. Leerla antes de decidir o
    escribir algo, para ser coherente con lo ya hecho. tipo='pendiente' da solo los abiertos."""
    from . import bitacora as b
    return _ok(b.ver, _r(), tipo, ambito, buscar, ultimas, incluir_automaticas)


@app.tool()
def resolver_pendiente(id: int, como: str) -> str:
    """Marca como resuelto un pendiente de la bitácora y anota cómo se resolvió."""
    from . import bitacora as b
    return _ok(b.resolver, _r(), id, como)


@app.tool()
def guardar_seccion(seccion: str, texto: str, cambios: str) -> str:
    """Guarda una sección de la monografía (markdown) como nueva versión, sin pisar las anteriores, y lo anota
    en la bitácora. seccion: ej. 'introduccion', 'metodos', 'resultados'. cambios: qué cambió y por qué."""
    from . import bitacora as b
    return _ok(b.guardar_seccion, _r(), seccion, texto, cambios)


@app.tool()
def versiones_seccion(seccion: str | None = None) -> str:
    """Versiones guardadas de las secciones de la monografía, con fecha, palabras y qué cambió."""
    from . import bitacora as b
    return _ok(b.versiones, _r(), seccion)


@app.tool()
def ver_seccion(seccion: str, version: int | None = None) -> str:
    """Texto de una sección de la monografía (la última versión, o una anterior)."""
    from . import bitacora as b
    return _ok(b.ver_seccion, _r(), seccion, version)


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
def guardar_variables(paciente: str, datos: dict, reemplazar: bool = False) -> str:
    """Guarda variables de un paciente. datos = {"bloque.variable": {"valor": ..., "pagina": "12", "nota": "opcional"}}.
    Si no figura en la historia: {"valor": "no_consta"} (sin página). Devuelve las guardadas y los errores a corregir.
    Lo que ya tenía un paciente completo, o lo corregido a mano, no se cambia: vuelve en `ya_cargadas_con_otro_valor`.
    reemplazar=True SOLO para esas variables y cuando el médico dijo que vale el valor nuevo."""
    return _ok(s.guardar, _con_copia(), paciente, datos, reemplazar)


@app.tool()
def ver_paciente(paciente: str) -> str:
    """Todo lo cargado de un paciente, con página de origen, y las variables que faltan."""
    return _ok(s.ver, _r(), paciente)


@app.tool()
def marcar_paciente(paciente: str, estado: str, nota: str | None = None) -> str:
    """Cambia el estado: pendiente | en_proceso | completo. Al completar se calculan los puntajes."""
    return _ok(s.marcar, _con_copia(), paciente, estado, nota)


@app.tool()
def calcular_puntajes(paciente: str | None = None) -> str:
    """Calcula APACHE II, SAPS 3, SOFA, SOFA 2, PaFi e IMC desde los componentes (de un paciente o de todos).
    Si un paciente completo ya tenía un puntaje y ahora da otro, queda el que tenía y vuelve en `a_confirmar`."""
    return _ok(s.calcular, _con_copia(), paciente, False)


@app.tool()
def puntajes_ya_calculados(accion: str = "ver", puntajes: list[str] | None = None, pacientes: list[str] | None = None,
                           valores: dict | None = None) -> str:
    """Qué hacer con los puntajes que el médico ya tiene (APACHE II, SOFA, SOFA 2, SAPS 3). Lo decide él: preguntale.
    accion: ver (lo guardado y lo que daría ahora; no cambia nada) | dejar (quedan como están y no se recalculan más) |
    recalcular (con los datos de ahora; también suelta los que se habían dejado) | cargar (los que él calculó aparte).
    puntajes: apache_ii, sofa, sofa_2, saps_3 (vacío = todos). pacientes: ["001", ...] (vacío = todos).
    valores, solo para cargar: {"001": {"saps_3": 54, "sofa": 8}}, con los números que dio el médico."""
    from . import previos
    if accion == "ver":
        return _ok(previos.ver, _r(), puntajes, pacientes)
    return _ok(previos.decidir, _con_copia(), accion, puntajes, pacientes, valores)


@app.tool()
def ver_calculo_puntajes(puntaje: str | None = None) -> str:
    """Cómo se calculan SOFA, SOFA 2 y SAPS 3 en este trabajo: la cuenta original y los cambios que pidió el médico.
    puntaje: sofa | sofa_2 | saps_3 (vacío = los tres)."""
    from . import criterios
    return _ok(criterios.explicar, _r(), puntaje)


@app.tool()
def cambiar_calculo_puntaje(puntaje: str, componente: str | None = None, reglas: list[dict] | None = None,
                            descripcion: str | None = None, quitar: bool = False, faltantes: str | None = None,
                            volver_al_original: bool = False, aplicar: bool = False) -> str:
    """Cambia la cuenta de SOFA, SOFA 2 o SAPS 3 según lo que explicó el médico (skill puntajes). Con aplicar=False no guarda:
    muestra el antes y el después por paciente. aplicar=True SOLO cuando el médico vio eso y dijo que sí.
    componente: respiratorio, coagulacion (hemostasia en sofa_2), higado, cardiovascular, neurologico, renal, o uno nuevo.
    En saps_3 cada dato es un componente (edad, motivos, creatinina, ...; PaO2 y PaO2/FiO2 son "oxigenacion").
    reglas: reemplazan el componente entero, de la más grave a la más leve; vale la primera que se cumple y si ninguna,
    0 puntos: [{"si": "creatinina >= 5 or sofa_2.dialisis == 'si'", "puntos": 4}, ...]. En 'si': datos del puntaje por su
    nombre, otros como bloque.variable, números, 'si'/'no' u opciones entre comillas, < <= > >= == !=, + - * /, and, or, not.
    descripcion: el cambio en palabras del médico. quitar=True: no contar ese componente.
    faltantes: normal (lo que falta suma 0 y se anota) | incompleto (no se da el puntaje).
    volver_al_original=True: deshace el cambio del componente, o todos si no se indica uno."""
    from . import criterios
    return _ok(criterios.cambiar, _r(), puntaje, componente, reglas, descripcion, quitar, faltantes,
               volver_al_original, aplicar)


@app.tool()
def confirmar_calculo_puntajes() -> str:
    """El médico dijo que SOFA, SOFA 2 y SAPS 3 se calculen como están. Evita volver a preguntárselo."""
    from . import criterios
    return _ok(criterios.confirmar, _r())


@app.tool()
def reporte_calidad() -> str:
    """Estado de todos los pacientes: variables cargadas, no_consta, puntajes y anonimización."""
    return _ok(s.reporte, _r())


@app.tool()
def consultar_sql(sql: str) -> str:
    """SQL de solo lectura. Vista principal: datos(paciente, bloque, variable, clave, valor, pagina, nota).
    También: pacientes(id, paginas, estado, anonimizacion, nota) y paraclinicas(paciente, momento, numero, fecha,
    examen, valor), con todas las filas de la planilla del médico (numero = nº de TQT; un paciente puede tener varias). Ej.:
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
