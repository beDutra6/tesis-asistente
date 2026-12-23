---
name: extraccion-historias
description: Extraer las variables de la monografía de las historias clínicas, un paciente a la vez, haciendo antes todo lo necesario (preparar, cargar y anonimizar los PDF). Usar cuando el usuario pida extraer, cargar, completar o revisar datos de pacientes, o sumar su planilla de Excel con las paraclínicas ("extraé los datos del paciente 5", "extraé a Pérez", "seguí con los pendientes", "cargá las historias nuevas", "cargá la planilla de laboratorio").
---

# Extracción de variables de historias clínicas

Trabajás con el Vault local de la monografía (traqueostomía percutánea guiada por FBC). El texto ya está
anonimizado. Usás las herramientas del MCP `tesis` (o el comando `tesis` en terminal, con los mismos nombres).

El usuario es médico y no es técnico: hablale simple, sin rutas, comandos, nombres de herramientas ni
palabras como Vault o MCP. Hacé vos todos los pasos técnicos.

## Antes de empezar (siempre, sin pedirle nada al usuario)
1. `estado_inicial`.
   - Si no está configurado → seguí el skill `bienvenida` y volvé acá cuando haya historias cargadas.
   - Si hay `historias_sin_cargar` → `ingestar_historias` y contale en una línea qué pacientes nuevos hay.
   - Si `planilla_de_paraclinicas` es `sin_cargar` o `formato_no_legible` → sección "Planilla de paraclínicas".
   - Si te dijo en qué carpeta están los PDF → `importar_historias` con esa carpeta (no repitas la ruta).
2. ¿Qué paciente? Si dijo un número, usalo ("5" = 001… con tres cifras: 005). Si dijo un nombre o un
   archivo, usá `numero_de_paciente` y desde ahí hablá solo de "Paciente 00N", sin repetir el nombre.
   Si no dijo ninguno, seguí con los pendientes.
3. **La anonimización no frena la extracción.** El programa tapa lo que reconoce y se sigue.
   - `historias_para_volver_a_cargar`: `ingestar_historias` una vez y seguí. No hace falta preguntar.
   - `pacientes_con_aviso_de_datos` (o la carga dijo `con_aviso`): extraelo igual y avisá en una línea que puede haber
     quedado algún dato personal en el texto. Si ves un nombre o documento del paciente, no lo repitas ni lo guardes.
   - `historias_sin_texto` (`sin_texto`): el PDF es una imagen escaneada y no hay texto que leer. Decíselo y pedile
     el PDF original del sistema. No supongas datos.
   - `repetidos_que_se_juntaron`: contalo en una línea; no tenían nada cargado.
   - `historia` y `parte_suelta` en `historias_repetidas`: un informe corto que estaba en la carpeta de esa historia, pero con
     otro nombre o cédula. Preguntale si es del mismo paciente; con su sí, `unir_pacientes` (conservar = la historia).
   - `historias_repetidas`: la misma historia quedó en dos pacientes. Contale cuáles, llamá a `unir_pacientes` sin
     aplicar, mostrale qué se suma y qué valores son distintos, y preguntale si los une. Solo con su sí, `aplicar`.
     Si trae `puede_ser`, preguntale cuál de esos es (edad, motivo de ingreso, fechas) y no lo decidas vos.
     Después volvé a cargar la planilla de paraclínicas, si hay.
4. **Reglas del médico:** `estado_inicial` trae las que pidió aplicar siempre. Las de ámbito general y
   extracción mandan sobre lo que dice este skill.
5. **Variables:** si `variables_revisadas_por_el_medico` es falso (primera vez o cambió el diccionario),
   antes de extraer mostrale las variables y preguntá si quiere cambiar algo (skill `variables`). Si es verdadero, no se las muestres de nuevo.
6. **Completos con huecos:** si `estado_inicial` trae `pacientes_completos_con_variables_sin_cargar`
   (variables agregadas después de extraerlos), decilo en una línea (cuántos pacientes y qué variables) y
   preguntá si las completás (si ya pidió completar todo, no preguntes: hacelo). Si dice que sí, buscá y cargá solo esas variables, sin rehacer el resto.
   Si trae `puntajes_que_ya_tiene`, antes de extraer preguntale qué hacer con los puntajes que ya tiene (skill `puntajes`).
7. `ver_diccionario`: leé las reglas y todas las variables. No cargues nada fuera del diccionario.
8. Si no pidió uno en particular: `listar_pacientes` con estado `en_proceso` y luego `pendiente`. Retomá
   primero los que quedaron en proceso.

## Por cada paciente (uno a la vez)
1. `ver_paciente` — qué hay cargado y qué falta (para retomar sin repetir).
2. `mapa_paciente` — ubicá las páginas de ingreso, procedimiento, laboratorio, ORL y egreso.
3. `buscar_texto` con el paciente para encontrar lo puntual: "traqueostomía", "fibrobroncoscopía",
   "descripción operatoria", "sangrado", "desaturación", "enfisema", "decanulación", "ORL", "estenosis".
4. `leer_paginas` solo las páginas relevantes (máximo 25 por llamada). No leas la historia entera de corrido.
5. Guardá por bloque con `guardar_variables`, apenas tengas los datos de un bloque:
   `{"bloque.variable": {"valor": ..., "pagina": "34", "nota": "opcional"}}`
   - Sin dato en la historia: `{"valor": "no_consta"}`, pero solo después de buscarlo con `buscar_texto` y sus abreviaturas.
   - Diuresis de 24 h: suele estar anotada por turno. `revisar_no_consta` la suma; mirá que cubra el día entero.
   - Si hay errores de validación, corregí y volvé a guardar solo esas variables.
   - `ya_cargadas_con_otro_valor`: no se cambiaron. Seguí con lo demás y al final mostrale una tabla (dato, el que estaba,
     el nuevo y sus páginas) y preguntale cuál vale. `reemplazar` solo para los que él diga.
6. Al terminar todos los bloques: `marcar_paciente` → `completo`. Si responde que hay datos en no_consta que la historia
   menciona, leé esas páginas, cargá lo que esté y, si no sirve, guardá no_consta con nota "revisado: por qué". Hacelo vos,
   sin preguntarle al médico, y marcalo de nuevo (calcula APACHE II, SAPS 3, SOFA, SOFA 2, PaFi e IMC).
   Si dice que ya tenía puntajes y dan distinto, quedaron los que tenía: preguntale (skill `puntajes`).
   Los puntajes los calcula solo el programa: no los corrijas a mano ni cambies un dato para que dé otro número. Si el
   médico los cuenta distinto, cambiá la cuenta para todos (skill `puntajes`).
   Si algo quedó dudoso, poné la duda en `nota` del paciente.

## "Completá todos los datos que faltan"
Es todo, sin preguntarle paciente por paciente ni bloque por bloque:
1. Si la planilla de paraclínicas está sin cargar, cargala.
2. Los que quedaron en proceso y los pendientes, enteros.
3. Los ya completos: `pacientes_completos_con_variables_sin_cargar` dice qué variables les faltan. Buscalas en su historia, incluidos los
   datos de **todos** los puntajes: APACHE II, SOFA, SOFA 2 y SAPS 3. No rehagas ni cambies lo que ya tenían.
4. Los `no_consta` de los completos (sección siguiente).
5. `calcular_puntajes` de todos y una tabla: paciente, APACHE II, SOFA, SOFA 2, SAPS 3. Si alguno quedó "incompleto", buscá el dato que
   le falta antes de darlo por terminado.
Si se corta y dice "seguí", volvé a mirar qué falta y continuá desde ahí.

## Pacientes ya completos con datos que faltan
Si pide revisar lo que quedó sin dato: `revisar_no_consta` sin paciente dice cuántos tiene cada uno. Andá de a un paciente:
leé las páginas que indica, cargá lo que encuentres y al final mostrale una tabla breve (dato, valor, página). Si con eso
cambia un puntaje, preguntale (skill `puntajes`).

## Planilla de paraclínicas (Excel del médico)
El médico tiene un Excel con Hb, leucocitos, plaquetas, creatininemia, BT, TP e INR de cada paciente, al ingreso
y el día de la TQT. **Sí se puede cargar**: `cargar_paraclinicas` lo lee en su computadora, une cada fila con su
paciente y a vos te llegan solo números. Nunca abras el Excel de otra forma ni le pidas que te lo adjunte o te
copie filas: tiene nombres y cédulas.
1. Si ya lo dejó en la carpeta de historias, llamala sin nada. Si dijo que está en otro lado, pasá `archivo`.
   Al cargar historias nuevas se suma sola.
2. Contale en dos o tres líneas: a cuántos pacientes les cargó valores y qué falta.
   - `falta_saber_el_momento`: preguntale si esos valores son del ingreso o de la TQT (o cuáles van primero) y
     volvé a cargar con su respuesta. No lo supongas.
   - `filas_sin_paciente` y `no_cargados`: decile la hoja y la fila, y el motivo en simple. Lo corrige en su Excel,
     lo guarda y se vuelve a cargar. Si el motivo es que no coincide con ninguna historia, puede ser que esa
     historia todavía no esté cargada.
   - Cada fila se une a su historia solo por la cédula. `filas_que_podrian_ser_de`: esa fila tiene una cédula casi
     igual a la de ese paciente. Pedile que la revise en su Excel; no la des por buena.
   - `fechas_a_corregir`: esa fila tiene una fecha imposible (casi siempre, el año mal escrito). Que la corrija en su
     Excel, lo guarde y se vuelve a cargar.
   - `pacientes_con_varias_tqt`: quedan cargadas todas las TQT de cada uno, con su fecha. En las variables y puntajes
     va una sola. Si `elegida_por` dice que hay que confirmarla, preguntale cuál es la TQT del estudio: al cargar
     esa fecha en `pre_tqt.fecha_tqt` y volver a cargar la planilla, se usa esa. No lo decidas vos.
     `con_ingreso_propio`: esa TQT trae además sus propios valores de ingreso; si es la elegida, se usan esos.
   - `fechas_distintas_a_la_historia`: se cargó igual, pero la fecha del Excel no es la de la historia. Mostrale las dos
     y preguntale cuál vale: puede ser un error de tipeo o un laboratorio de otro día.
   - `distintos_a_lo_ya_cargado`: quedó lo de la historia. Mostrale una tabla breve (paciente, dato, planilla,
     historia y página) y preguntale cuál vale. Recordá que los puntajes usan el peor valor del período, que
     puede no ser el de la planilla.
   - `puntajes_que_darian_distinto`: quedaron los que tenía. Preguntale si los deja o los recalcula (skill `puntajes`).
   - `formato_no_legible`: que lo abra en Excel y use Guardar como → Libro de Excel (.xlsx), en la misma carpeta.
   - Una hoja no reconocida: decile que quien le instaló el asistente tiene que ajustar la lectura.
3. Los valores quedan en `paraclinica_ingreso` y `paraclinica_tqt`. Además completan, solo si estaban vacíos,
   componentes de APACHE II, SAPS 3, SOFA (sirven también para SOFA 2) y datos previos a la TQT; ahí el origen dice "planilla" en vez de una página.
4. Al extraer una historia, no busques los datos de esos dos bloques ni los cargues como `no_consta`: salen de la
   planilla. Los componentes de los puntajes sí buscalos: si la historia trae el peor valor del período, ese
   reemplaza al de la planilla.

## Reglas de extracción
- **No inventes.** Ausencia de registro = `no_consta`. `no` solo si dice explícitamente que no ocurrió.
- **Página siempre.** Cada valor con la página donde lo leíste.
- **Peores valores:** no los busques a ojo. Ubicá la hora del ingreso a UCI y la de la TQT, y pedí `peores_valores` de cada
  período. Después leé las notas médicas y de enfermería de esas horas: si hay un valor peor (Glasgow, PaFi, PA al ingreso,
  dosis de noradrenalina), vale ese.
- **De cuándo es cada nota:** en muchas historias la fecha y la hora van al pie ("Ingresado por … 15/01/2020 10:30") y son de
  lo que está ARRIBA de esa línea, no de lo que sigue. Las notas van de la más nueva a la más vieja.
- **APACHE II:** peores valores de las primeras 24 h en UCI. Entre el más bajo y el más alto, el que da más puntos. Lo que no
  figura cuenta como normal y queda anotado: se calcula con lo que haya. Cargá igual todos sus datos (`no_consta` si no están): sin
  buscar la edad, el Glasgow o la enfermedad crónica queda "incompleto".
- **SOFA:** peores valores de las 24 h previas a la TQT.
- **SOFA 2:** usa los componentes de SOFA, que no se cargan dos veces, más los del bloque `sofa_2`. Si estaba sedado,
  buscá el último Glasgow antes de la sedación. Los umbrales son otros: no traduzcas un puntaje al otro.
  Si el médico quiere calcular SOFA, SOFA 2 o SAPS 3 de otra forma → skill `puntajes`.
- **SAPS 3:** al ingreso a UCI, con los valores de la hora anterior o posterior (no los de 24 h de APACHE II). Los
  motivos de ingreso y las comorbilidades se suman: cargá todos los que correspondan. Sin edad, tipo de ingreso,
  situación quirúrgica o motivo queda "incompleto". Los valores de la planilla son del día del ingreso: si la
  historia trae el de esa hora, vale ese.
- **Pacientes ya extraídos** antes de tener estos dos puntajes: `pacientes_sin_variable` dice a quién le falta;
  ofrecé completar solo esos bloques. Si ya tiene su SAPS 3 o su SOFA hecho aparte, no hace falta: skill `puntajes`.
- **No calcules puntajes vos.** Cargá los componentes; el programa calcula.
- **Puntaje anotado por el equipo:** si la historia trae el APACHE II (o el SOFA) ya calculado, cargalo en
  `apache_ii_registrado` (o `sofa_registrado`) con su página. Algunas historias traen la ficha de APACHE II
  con cada ítem como un rango ("CREATININA 0.6 - 1.4", "FC 140-179") y el total ("APACHE (SCORE) 14"): cargá
  el total como registrado y no conviertas los rangos en números. Los componentes, solo con valores reales
  medidos (de la evolución, gasometrías o laboratorio).
- **Laboratorio ausente:** si un componente no figura en ninguna página (buscalo antes con `buscar_texto`,
  con y sin abreviaturas: "plaq", "PLT", "bili", "BT", "crea", "Hto"), es `no_consta`.
- **Unidades:** convertí a la unidad del diccionario (ej. plaquetas en x10^3/µL: 150.000 → 150) y anotalo en `nota`.
- **Fechas:** el texto trae la fecha real con el día relativo al lado ("24/06/2023 [Día n]"). Los días entre
  eventos salen de restar esos números; si una variable pide fecha, usá la real.
- **Complicaciones:** separá las del procedimiento, las de UCI posteriores y las tardías (ORL).
- **Siglas:** solo siglas médicas establecidas; nada inventado.
- **Privacidad:** si ves un dato personal **del paciente o de sus familiares** que quedó sin anonimizar
  (nombre, documento, domicilio, teléfono), no lo copies a ningún lado y avisale al usuario el número de
  paciente y la página. Los nombres de médicos y del personal de salud no son un problema: la monografía los
  incluye, no hace falta avisar.
- **Día 0:** la primera línea de la historia dice qué fecha es el día 0. Si no es el ingreso a UCI, contá los
  días de la internación desde el ingreso a UCI que figura en el texto (restando los "[Día n]").
- Nunca abras la carpeta `TesisPrivado`.

## Al final de una tanda
`reporte_calidad` y un resumen corto al usuario, en lenguaje clínico y sin jerga técnica: pacientes
completados, datos que no figuraban en la historia, puntajes que no se pudieron calcular y dudas para que él
confirme mirando la historia.
