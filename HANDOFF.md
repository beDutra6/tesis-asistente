# HANDOFF — tesis-asistente (para Claude Code)

Leé este archivo entero antes de tocar código. Es el contexto de una sesión previa donde se diseñó y construyó
la primera versión.

## 1. Qué es y para quién

- **Cliente:** médico residente de Medicina Intensiva (Uruguay). Monografía: *"Traqueostomía percutánea guiada
  por fibrobroncoscopía en UCI: análisis retrospectivo de 63 casos y evaluación de complicaciones precoces y
  tardías (2021–2026)"*. Estudio observacional, descriptivo, retrospectivo. Mismo equipo operador en todos los casos.
- **Datos:** 63 historias clínicas en PDF **digital** (texto seleccionable), exportadas del sistema Geo Salud,
  de hasta ~600 páginas cada una. Traen nombre y cédula del paciente. Algunas tienen descripción operatoria.
  Un subgrupo tiene consultas ORL posteriores (búsqueda individual en Geo Salud).
- **Desarrollador:** Bruno (dueño del repo). Construye la herramienta; el médico la usa.

## 2. Decisiones tomadas (no reabrir sin motivo)

1. **Caja cerrada e independiente de la IA.** Núcleo = CLI `tesis` + Vault local (archivos y SQLite).
   Arriba, una capa fina para Claude: MCP local + skills, empaquetado como **plugin de Claude instalable desde
   este repo de GitHub** (el repo es a la vez marketplace y plugin). Un plugin de ChatGPT es opción futura sobre
   el mismo núcleo (ChatGPT Desktop también soporta plugins con MCP local).
2. **IA elegida por el médico: Claude** (Claude Desktop, con carpeta conectada). Requiere macOS 13+; su Mac
   tenía Monterey 12 → él tiene que actualizar (problema del médico, ya avisado).
3. **Extracción de variables la hace la IA del médico** dentro de su suscripción (sin API key), vía MCP + skill
   `extraccion-historias`, un paciente a la vez, con progreso persistente en SQLite (retomable).
4. **Anonimización local, antes de que cualquier IA vea el texto.** Determinística (regex + etiquetas
   configurables), sin IA. Originales y tabla de identidades en una carpeta **separada** del Vault
   (`~/TesisPrivado`), que nunca se conecta a la IA.
5. **Identificadores:** `001`–`063`; en texto "Paciente 001". **No** usar "TQT001" (lo pidió Bruno).
6. **Regla de siglas:** no inventar siglas; solo siglas médicas establecidas (UCI, VM, IOT, FBC, ORL, TQT,
   SOFA, APACHE II, PaFi, PEEP, FiO2, INR, IMC, HTA, EPOC, PAM, FC, FR). Aplica a código visible, skills y textos.
7. **"no" ≠ "no_consta".** En complicaciones, `no` solo si la historia lo dice explícitamente.
8. **Puntajes por código, no por la IA.** La IA extrae componentes; `calculos.py` calcula APACHE II (peores
   valores primeras 24 h de UCI), SOFA (24 h previas a la TQT), PaFi e IMC. APACHE II: lo que falta cuenta como normal y se anota; se calcula con lo que haya (0.5.6, pedido de Bruno; a confirmar con el
   médico: sodio, potasio y hematocrito casi nunca figuran). "incompleto" solo si no se buscó la edad, el Glasgow o la enfermedad crónica. `signos.py` busca el peor valor de cada período. SOFA: lo que falta cuenta como normal (0) y se anota
   en "contados_como_normales" (decisión con el médico, 0.4.8).
9. **Fechas reales + día relativo**: "24/06/2023 [Día n]", día 0 = ingreso. Decisión de Bruno (0.4.6): las
   fechas exactas no se borran. La fecha de nacimiento sí se cambia por la edad.
10. **Motor de PDF por defecto: pypdfium2** (rápido; los PDF son digitales). Docling queda opcional
    (`--motor docling`) porque en CPU sería lentísimo para ~38.000 páginas.
    **Planilla de paraclínicas** (0.4.10, `paraclinicas.py`): Excel del médico con nombre y cédula. Se lee solo
    localmente, se une con `claves.csv` y al Vault pasan solo números, con origen "planilla". Ante la duda
    (identidad o momento) no se carga y se informa hoja y fila. **Decisiones de Bruno:** cada fila se une solo por
    la cédula completa (los números y nombres de los archivos no coinciden con el Excel, no usarlos); un paciente
    puede tener n renglones: ingreso, TQT 1, TQT 2..., y una TQT puede traer su propio ingreso (dos renglones con el
    mismo rótulo). Van todas a la tabla `paraclinicas`; en variables y puntajes, una sola, que confirma el médico.
    Probado con el Excel real y 6 historias en la máquina de Bruno; si algo no se reconoce, el resultado trae su
    forma enmascarada. Lo que lee los originales lo corre Bruno.
11. **Datos reales nunca en la nube ni en el repo.** La prueba con historias reales se hace en la máquina de Bruno.

## 3. Estado actual

Todo construido y probado **solo con historias ficticias** (`tests/ficticias.py`). `pytest` → 10 tests OK.

| Componente | Archivo | Estado |
|---|---|---|
| Rutas Vault / Privado, init | `src/tesis_core/vault.py` | OK |
| SQLite (páginas + FTS5 sin tildes, valores, vista `datos`) | `db.py` | OK |
| Diccionario (carga + validación de tipos/rangos/categorías) | `diccionario.py`, `plantillas/diccionario.yaml` | OK — falta revisión del médico |
| Anonimización | `anonimizar.py`, `plantillas/anonimizacion.yaml` | OK con ficticias — **sin probar con Geo Salud real** |
| Ingesta | `ingesta.py` | OK (pypdfium2). Docling **sin probar** |
| APACHE II, SOFA, PaFi, IMC | `calculos.py` | OK, verificado con casos calculados a mano |
| Historias con aviso o repetidas (0.5.4) | `ingesta.py`, `duplicados.py` | Decisión de Bruno (23/12/2026): la anonimización no frena la extracción. Tapa lo que detecta, avisa y sigue (`con_aviso`; `sin_texto` = PDF escaneado); se acepta que alguna vez se escape un dato. Si una carpeta mezcla personas, el número y los datos quedan en la historia que corresponde. La misma historia en dos pacientes se une con el sí del médico (`unir_pacientes`); dos internaciones no se unen, y la planilla se reparte entre ellas por fecha. Las repetidas sin nada cargado se juntan solas al cargar. Cargar de nuevo actualiza: la historia se reconoce por contenido (`_Carga`: mismos PDF, o misma cédula y al menos la mitad de las páginas iguales), no por nombre de archivo ni carpeta; hasta la 0.5.3 la clave era la ruta y mover un PDF creaba otro paciente. Un informe corto de la misma persona se suma a su historia; con otra cédula queda aparte y se pregunta |
| Carga en paralelo | `paralelo.py`, `ingesta.py` | Hasta 3 procesos (no hilos: no ganan casi nada) leen y anonimizan; decidir el paciente y escribir lo hace uno solo, en orden. Si un proceso falla, esa historia se hace de a una. Cada proceso carga `anonimizacion.yaml` al abrirse (las etiquetas son globales). `TESIS_PROCESOS=1` lo apaga. `test_paralelo.py` exige la misma base que de a una |
| "No consta" (0.5.4) | `revision.py` | Un paciente no queda completo mientras haya un `no_consta` que la historia menciona y nadie revisó (nota "revisado:"). Salió de comparar la extracción del médico con 6 historias: la diuresis, anotada por turno, y la técnica se perdían. Un paciente sin extraer no tiene puntajes |
| SAPS 3, SOFA 2 (0.5.0) | `calculos.py` | Se calculan SOFA y SOFA 2; el principal es SOFA, por decisión del médico. Si pide otra cuenta de cualquiera de los tres (0.5.1, `criterios.py`, skill `puntajes`), el asistente la pregunta, la guarda como reglas en `criterios_puntajes.yaml` del Vault y la calcula el programa. Los puntajes que ya tenía un paciente completo no cambian sin preguntar (0.5.3, `previos.py`): se dejan, se recalculan o se cargan los que hizo aparte. Tablas tomadas de los artículos originales; probado con casos inventados. SAPS 3: `otro_digestivo` suma 3 (tabla 2 del artículo; otra calculadora pone 0), y venir de block quirúrgico suma 0 (el artículo no lo lista): a confirmar con el médico |
| Operaciones (mapa, leer, buscar, guardar, ver, marcar, calcular, reporte, consultar, exportar) | `servicio.py` | OK |
| CLI | `cli.py` (`tesis`) | OK |
| MCP stdio (14 herramientas) | `mcp_server.py` (`tesis-mcp`, SDK `mcp` 2.x: `MCPServer`) | OK, probado con cliente stdio |
| Skills | `skills/extraccion`, `skills/monografia` | Escritas, **sin probar en Claude Desktop** |
| Plugin + marketplace | `.claude-plugin/plugin.json`, `.claude-plugin/marketplace.json`, `.mcp.json` | Escritos, **sin probar instalación** |
| Guía genérica para cualquier IA | `plantillas/INSTRUCCIONES.md` (se copia al Vault) | OK |

## 4. Próximos pasos (en orden)

### 4.1 Subir a GitHub
- Repo **público** (el código no tiene datos; Cowork/Claude Desktop falla con marketplaces privados).
- Reemplazar `<usuario>` en `README.md`. Revisar `.gitignore` (PDF, `.sqlite`, carpetas del Vault).

### 4.2 Prueba con historias reales en la máquina de Bruno (2–3 PDF de Geo Salud)
```bash
uv venv && uv pip install -e '.[dev]'
export TESIS_VAULT=~/TesisPruebaVault TESIS_PRIVADO=~/TesisPruebaPrivado
.venv/bin/tesis init
cp <pdfs> ~/TesisPruebaPrivado/originales/
.venv/bin/tesis ingestar
```
Revisar **a mano**, y cuidando no pegar datos reales en ningún chat:
1. **Anonimización** — es lo más importante. Mirar cómo viene el encabezado de Geo Salud (`tesis leer 1 1 3`).
   Ajustar etiquetas en `~/TesisPruebaPrivado/anonimizacion.yaml` y, si hace falta, los defaults en
   `plantillas/anonimizacion.yaml`. Buscar restos: nombres sin etiqueta (familiares, "Sr. X"), médicos,
   direcciones, números de historia con otro formato, fechas en formatos no cubiertos (ej. "12/05" sin año,
   "12-may-2023"). Agregar un test por cada formato nuevo, **con datos inventados**.
   Si `tesis pacientes` marca `con_aviso`, ver el motivo (la verificación reporta tipo y página, sin el dato).
2. **Calidad del texto** — tablas de laboratorio y controles: ¿se leen bien con pypdfium2? Si no, probar
   `--motor docling` en un PDF y medir tiempo por página.
3. **Fecha de referencia (día 0)** — ¿detecta "Fecha de ingreso" de Geo Salud? Si no, ajustar `etiquetas_ingreso`.
4. **Mapa** — ¿las secciones (`SECCIONES` en `servicio.py`) reconocen los títulos reales de Geo Salud?
   Ajustar palabras clave.
5. **Extracción de 1–2 pacientes completos** con el plugin en Claude Desktop (o con Claude Code usando el CLI)
   y comparar contra el PDF a mano. Medir consumo del plan.

### 4.3 Plugin en Claude Desktop
- Instalar desde el repo (Customize → Browse plugins → Personal → + → Add marketplace from GitHub).
- **Riesgo conocido:** apps de escritorio lanzadas desde el Dock en macOS no siempre tienen `~/.local/bin` en el
  PATH, y `.mcp.json` llama a `uv`. Si el MCP no arranca, usar ruta absoluta a `uv` o un script `bin/tesis-mcp`
  que la busque. Verificar también que `${CLAUDE_PLUGIN_ROOT}` se expanda en `.mcp.json`.
- Primer arranque: `uv run` crea `.venv` en la carpeta del plugin (puede tardar). Ver si conviene un `uv.lock`.
- Confirmar que las skills se activan ("extraé el paciente 001", "seguí con los pendientes").

### 4.4 Ajustes con el médico
- Revisión del `diccionario.yaml` (listas de valores, variables que no se registran nunca).
- El diccionario se copia al Vault en `init`; si cambia después, actualizar la copia del Vault.
- El `diccionario.yaml` que se le mandó antes a Bruno (formato viejo) quedó reemplazado por
  `plantillas/diccionario.yaml` (mismo contenido, formato legible por el programa).

### 4.5 Pendientes menores / ideas
- `tesis verificar`: comando que reporte la anonimización (hoy se ve en `pacientes` / `reporte`).
- Instalador simple para el médico (script que instale `uv`, haga `init` y explique dónde poner los PDF).
- Plugin de ChatGPT (`.codex-plugin/plugin.json`) reusando skills y MCP, si alguna vez hace falta.
- Estadística: hoy la hace la IA con `consultar` + `exportar`; se podría agregar `tesis estadistica`
  (frecuencias con IC 95 % Wilson, medianas/RIC) para que las cifras sean reproducibles.

## 5. Cosas a respetar
- No commitear ni pegar en chats datos reales de pacientes. Tests solo con datos inventados.
- La carpeta privada nunca dentro del Vault (`inicializar` lo impide).
- Las herramientas del MCP nunca devuelven contenido de la carpeta privada (la ingesta devuelve solo resumen).
- Mensajes, skills y documentación en español rioplatense neutro; sin siglas inventadas.
- `consultar` es solo lectura (bloquea escrituras y abre la base en modo `ro`).
