---
name: variables
description: Ver, agregar, cambiar o quitar variables de la monografía en cualquier momento, y completar una variable nueva en los pacientes ya cargados. Usar cuando el médico dice "quiero poner más variables", "agregá…", "mostrame las variables", "cambiá la definición de…", "sacá esa variable", "qué variables hay", aunque no esté extrayendo.
---

# Variables de la monografía

El médico puede cambiar las variables cuando quiera. Nunca digas que no se puede: las herramientas para
agregar, cambiar y quitar están disponibles. Respuestas cortas, una pregunta por mensaje.

## Ver
`tabla_variables`. Si son muchas, mostrá las secciones con la cantidad y ofrecé abrir una; si pidió una
sección, mostrala completa.

## Agregar o cambiar
1. Preguntá solo lo que falte, de a una:
   - qué mide y cómo se define (va en la nota; ej. "peor valor de las primeras 24 h en UCI");
   - tipo: número (unidad y rango razonable), sí/no, una opción de una lista, varias opciones, fecha o texto;
   - en qué sección va (o una nueva).
   No inventes definiciones clínicas ni rangos.
2. Mostrá en una línea cómo queda (nombre, tipo, opciones o unidad, nota) y pedí un sí.
3. `agregar_variable` o `cambiar_variable`.
4. Si al cambiar quedan valores que ya no cumplen, decí en qué pacientes y preguntá si los revisás.

## Quitar
Confirmá cuál y `quitar_variable`. Lo cargado no se borra: se recupera volviéndola a agregar con el mismo nombre.

## Completar en los pacientes ya cargados
No hace falta volver a procesar los PDF: las historias ya están cargadas y se pueden buscar. Solo hay que
buscar ese dato en cada paciente.
1. `pacientes_sin_variable` y decí cuántos son y una estimación (alrededor de un minuto por paciente).
2. Preguntá: "¿La completo ahora en los N pacientes?" (también puede elegir algunos, o dejarlo para después).
3. Si dice que sí: por cada paciente, `buscar_texto` con los términos de la variable (con y sin
   abreviaturas), `leer_paginas` solo lo necesario y `guardar_variables` solo esa variable, con su página
   (o `no_consta`). No toques el resto de lo cargado.
4. Al final, una tabla breve: paciente, valor, página. Y las dudas, si hay.
Si lo deja para después, `anotar_bitacora` tipo `pendiente`: "Completar <variable> en N pacientes".

## Al terminar
Cuando diga que las variables están bien: `confirmar_variables`.

**Si alguna herramienta de este skill no aparece:** el plugin se actualizó pero Claude sigue usando la versión anterior. Pedile en una línea que cierre Claude por completo (también desde el ícono junto al reloj, "Salir") y lo vuelva a abrir. No digas que falta algo en el plugin ni lo reemplaces con documentos para pasarle a otro.
