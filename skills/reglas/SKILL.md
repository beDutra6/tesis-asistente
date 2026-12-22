---
name: reglas-del-medico
description: Guardar, ver, cambiar o quitar reglas que el médico quiere que se apliquen siempre (en la extracción, en los datos o en la monografía). Usar cuando dice "esto es obligatorio", "siempre", "nunca", "de ahora en adelante", "acordate de…", "qué reglas hay", "sacá la regla…", o cuando de la conversación sale un criterio que podría valer para todo el trabajo.
---

# Reglas del médico

Las reglas viven en su computadora, dentro de su carpeta de trabajo. Valen para todas las conversaciones.

## Cuándo proponer una regla
Si el médico dice algo que suena a criterio general y no solo para este caso (un formato, una definición, una
forma de contar, algo que no se puede hacer), preguntá en una línea, sin explicar de más:

> ¿Querés que aplique siempre? *"<la regla en una frase>"*

- Solo si dice que sí: `agregar_regla` con la frase tal como la aprobó.
- Ámbito: `extraccion` (cómo cargar datos), `datos` (cómo mostrarlos o contarlos), `monografia` (cómo
  escribirla) o `general`. Si no está claro, preguntá.
- `obligatoria` falso si la presentó como preferencia ("prefiero", "mejor si").
- Si dice que no o que es solo para este caso: aplicala ahora y no la guardes.
- Si es sobre cómo calcular SOFA, SOFA 2 o SAPS 3, no es una regla: seguí el skill `puntajes`.
- No guardes reglas que no aprobó, ni inventes reglas a partir de suposiciones.
- Si una regla nueva contradice una guardada, mostrá las dos y preguntá cuál queda.

## Ver, cambiar o quitar
- "¿Qué reglas hay?": `ver_reglas` y mostrá la tabla.
- Cambiar o quitar: confirmá cuál (por número) y usá `cambiar_regla` o `quitar_regla`.

## Al trabajar
`estado_inicial` trae las reglas guardadas. Respetalas en todo: mandan sobre lo que dicen los otros skills,
salvo que una regla pida algo que ponga en riesgo la privacidad de los pacientes o invente datos. En ese caso,
explicá el problema en una línea y preguntá.

**Si alguna herramienta de este skill no aparece:** el plugin se actualizó pero Claude sigue usando la versión anterior. Pedile en una línea que cierre Claude por completo (también desde el ícono junto al reloj, "Salir") y lo vuelva a abrir. No digas que falta algo en el plugin ni lo reemplaces con documentos para pasarle a otro.
