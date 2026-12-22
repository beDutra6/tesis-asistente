---
name: datos-en-sesion
description: Mostrar datos en el chat de forma breve y en tabla cuando el médico pide valores o resultados ("dame edad, APACHE y días de IOT del paciente 1", "qué complicaciones tuvo el 4", "cuántos tuvieron hemorragia", "comparame el 2 y el 7", "cuántos están completos"). Vale para datos de pacientes y para cualquier otro dato del trabajo (conteos, estado de la carga, diccionario).
---

# Datos en el chat: breve y en tabla

El médico sabe leer datos clínicos. No expliques lo que muestra la tabla.

## Cómo responder
1. Buscá el dato con la herramienta justa:
   - Valores de pacientes → `tabla_valores` (variables por nombre, ej. `["edad", "apache", "dias_iot_hasta_tqt"]`;
     pacientes por número o vacío para todos). Pedí `con_pagina` solo si quiere saber de dónde salió.
   - Conteos o cruces → `consultar_sql` sobre `datos`.
   - Estado de la carga → `estado_inicial` o `listar_pacientes`.
2. Respondé con la tabla y nada más, o con una línea si es un solo dato ("Paciente 001: APACHE II 14.").
3. Si la tabla es grande (más de 15 filas o 8 columnas), mostrá lo pedido y ofrecé en una línea abrir la
   pantalla de pacientes (skill `visor-pacientes`).

## Formato
- Si pide "SOFA" sin aclarar, es el SOFA original. Si pide los dos, SOFA y SOFA 2 van en columnas separadas.
- Tablas markdown. Una fila por paciente, encabezados cortos con la unidad: `APACHE II`, `IOT→TQT (d)`.
- "Paciente 001" se puede abreviar a `001` dentro de la tabla.
- Sí / No / s/d (no consta en la historia) / — (todavía no cargado). Sin decimales de más.
- Conteos: `n (%)` y el denominador: `Hemorragia: 3/41 (7 %) · s/d en 5`.
- Sin títulos, sin introducciones ("Acá tenés…"), sin repetir la pregunta, sin cierres ("¿Querés algo más?").
- Siglas médicas establecidas únicamente.

## Cuándo sí explicar
Solo si hay algo abierto que necesita una decisión del médico (un dato contradictorio, un criterio sin
definir, un puntaje que no se pudo calcular y se puede completar). Entonces, debajo de la tabla:
- Una o dos líneas con el problema, concretas (con paciente y página).
- Una pregunta directa con las opciones.

Ejemplo:

| Paciente | APACHE II | SOFA | IOT→TQT (d) |
|---|---|---|---|
| 001 | 14 (reg.) | 2* | 13 |

*SOFA con plaquetas y bilirrubina contadas como normales (no están en la historia). ¿Los cargás del laboratorio o queda así?

## No hacer
- No mostrar rutas, comandos ni nombres de herramientas.
- No inventar ni estimar valores: lo que no está cargado va como —.
- No volcar la historia ni párrafos de texto clínico; si pide el texto de una página, un fragmento corto.
