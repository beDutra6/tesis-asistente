---
name: extraccion-historias
description: Extraer las variables de la monografía de las historias clínicas, un paciente a la vez, haciendo antes todo lo necesario (preparar, cargar y anonimizar los PDF). Usar cuando el usuario pida extraer, cargar, completar o revisar datos de pacientes ("extraé los datos del paciente 5", "extraé a Pérez", "seguí con los pendientes", "cargá las historias nuevas").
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
   - Si te dijo en qué carpeta están los PDF → `importar_historias` con esa carpeta (no repitas la ruta).
2. ¿Qué paciente? Si dijo un número, usalo ("5" = 001… con tres cifras: 005). Si dijo un nombre o un
   archivo, usá `numero_de_paciente` y desde ahí hablá solo de "Paciente 00N", sin repetir el nombre.
   Si no dijo ninguno, seguí con los pendientes.
3. **Anonimización:** si ese paciente figura en `anonimizacion_a_revisar` (o la carga dijo `revisar`), no lo
   leas. Explicale en simple que el programa no pudo confirmar que se borraron todos sus datos personales y
   que hay que revisarlo antes (quien le instaló el asistente). Ofrecé seguir con otro paciente.
4. **Reglas del médico:** `estado_inicial` trae las que pidió aplicar siempre. Las de ámbito general y
   extracción mandan sobre lo que dice este skill.
5. **Variables:** si `variables_revisadas_por_el_medico` es falso (primera vez o cambió el diccionario),
   antes de extraer seguí "Revisar variables" (abajo). Si es verdadero, no se las muestres de nuevo.
6. `ver_diccionario`: leé las reglas y todas las variables. No cargues nada fuera del diccionario.
7. Si no pidió uno en particular: `listar_pacientes` con estado `en_proceso` y luego `pendiente`. Retomá
   primero los que quedaron en proceso.

## Por cada paciente (uno a la vez)
1. `ver_paciente` — qué hay cargado y qué falta (para retomar sin repetir).
2. `mapa_paciente` — ubicá las páginas de ingreso, procedimiento, laboratorio, ORL y egreso.
3. `buscar_texto` con el paciente para encontrar lo puntual: "traqueostomía", "fibrobroncoscopía",
   "descripción operatoria", "sangrado", "desaturación", "enfisema", "decanulación", "ORL", "estenosis".
4. `leer_paginas` solo las páginas relevantes (máximo 25 por llamada). No leas la historia entera de corrido.
5. Guardá por bloque con `guardar_variables`, apenas tengas los datos de un bloque:
   `{"bloque.variable": {"valor": ..., "pagina": "34", "nota": "opcional"}}`
   - Sin dato en la historia: `{"valor": "no_consta"}`.
   - Si hay errores de validación, corregí y volvé a guardar solo esas variables.
6. Al terminar todos los bloques: `marcar_paciente` → `completo` (calcula APACHE II, SOFA, PaFi e IMC).
   Si algo quedó dudoso, poné la duda en `nota` del paciente.

## Reglas de extracción
- **No inventes.** Ausencia de registro = `no_consta`. `no` solo si dice explícitamente que no ocurrió.
- **Página siempre.** Cada valor con la página donde lo leíste.
- **APACHE II:** peores valores de las primeras 24 h en UCI (día 0–1). Peor = el que más se aleja de lo normal.
- **SOFA:** peores valores de las 24 h previas a la TQT.
- **No calcules puntajes vos.** Cargá los componentes; el programa calcula.
- **Puntaje anotado por el equipo:** si la historia trae el APACHE II (o el SOFA) ya calculado, cargalo en
  `apache_ii_registrado` (o `sofa_registrado`) con su página. Algunas historias traen la ficha de APACHE II
  con cada ítem como un rango ("CREATININA 0.6 - 1.4", "FC 140-179") y el total ("APACHE (SCORE) 14"): cargá
  el total como registrado y no conviertas los rangos en números. Los componentes, solo con valores reales
  medidos (de la evolución, gasometrías o laboratorio).
- **Laboratorio ausente:** si un componente no figura en ninguna página (buscalo antes con `buscar_texto`,
  con y sin abreviaturas: "plaq", "PLT", "bili", "BT", "crea", "Hto"), es `no_consta`.
- **Unidades:** convertí a la unidad del diccionario (ej. plaquetas en x10^3/µL: 150.000 → 150) y anotalo en `nota`.
- **Fechas:** el texto trae "[Día n]". Los días entre eventos salen de restar esos números.
- **Complicaciones:** separá las del procedimiento, las de UCI posteriores y las tardías (ORL).
- **Siglas:** solo siglas médicas establecidas; nada inventado.
- **Privacidad:** si ves un dato personal **del paciente o de sus familiares** que quedó sin anonimizar
  (nombre, documento, domicilio, teléfono), no lo copies a ningún lado y avisale al usuario el número de
  paciente y la página. Los nombres de médicos y del personal de salud no son un problema: la monografía los
  incluye, no hace falta avisar.
- **Día 0:** la primera línea de la historia dice qué fecha es el día 0. Si no es el ingreso a UCI, contá los
  días de la internación desde el ingreso a UCI que figura en el texto (restando los "[Día n]").
- Nunca abras la carpeta `TesisPrivado`.

## Revisar variables (agregar, cambiar o quitar)
También cuando el médico lo pide en cualquier momento ("quiero agregar una variable", "mostrame las variables").
1. `tabla_variables` y mostrale la tabla tal cual, por sección. Una línea arriba: cuántas variables y secciones hay.
   Si son muchas, mostrá las secciones con la cantidad y ofrecé abrir la que quiera.
2. Preguntá directo: "¿Querés agregar, cambiar o quitar alguna variable?"
3. Por cada cambio, preguntá solo lo que falte, de a una pregunta:
   - qué mide y cómo se define (va en la nota; ej. "peor valor de las primeras 24 h en UCI");
   - tipo: número (unidad y rango razonable), sí/no, una opción de una lista o varias opciones, o texto;
   - en qué sección va.
   No inventes definiciones clínicas ni rangos: si no lo dijo, preguntá.
4. Mostrá en una línea cómo quedaría (nombre, tipo, opciones o unidad, nota) y pedí un sí. Recién ahí
   `agregar_variable` / `cambiar_variable` / `quitar_variable`.
5. Si el cambio deja pacientes ya cargados sin esa variable (o con valores que ya no cumplen), decílo con el
   número de pacientes y preguntá si los completás ahora. Si dice que sí: `pacientes_sin_variable` y, por cada
   uno, buscá y cargá solo esa variable (sin rehacer el resto).
6. Cuando diga que está todo bien: `confirmar_variables`.
Quitar una variable no borra lo cargado: se puede recuperar volviéndola a agregar con el mismo nombre.

## Al final de una tanda
`reporte_calidad` y un resumen corto al usuario, en lenguaje clínico y sin jerga técnica: pacientes
completados, datos que no figuraban en la historia, puntajes que no se pudieron calcular y dudas para que él
confirme mirando la historia.
