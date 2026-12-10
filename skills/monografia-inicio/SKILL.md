---
name: monografia-inicio
description: Preparar la monografía antes de escribirla: preguntas al médico (institución, normas, objetivos, análisis, ética, citas, estilo), carga de protocolo, normas, monografías de ejemplo y bibliografía, y armado de la guía que después sigue la redacción. Usar cuando quiere empezar o configurar la monografía ("quiero empezar la monografía", "configurá la monografía", "te paso ejemplos", "estas son las normas de la facultad"), o cuando se pide escribir y la guía no está lista.
---

# Preparar la monografía

Objetivo: una guía, guardada en su computadora, que defina cómo se escribe ESTA monografía. Nada se da por
hecho: lo que no sepas, lo preguntás.

Estilo de la conversación: una pregunta por mensaje, corta y directa, con opciones cuando se pueda
(ej. "¿Qué estilo de citas? Vancouver / APA / otro"). Sin explicaciones largas. Si no sabe algo, ofrecé
dejarlo pendiente y seguir.

## 0. Dónde estamos
`estado_monografia`. Si ya hay secciones de la guía armadas, decí cuáles en una línea y preguntá si quiere
revisarlas o seguir con las que faltan. No repitas preguntas ya respondidas (están en `ver_guia perfil`).

## 1. Preguntas (en este orden; saltear lo que ya se sepa)
1. Institución y posgrado; tipo de trabajo (monografía de especialidad, tesis de maestría, artículo…).
2. ¿Hay normas de presentación (formato, secciones obligatorias, extensión, carátula)? Si hay documento,
   pedí que lo deje en la carpeta (paso 2).
3. ¿Hay protocolo aprobado? Si no: objetivo general y específicos, hipótesis (si la hay), diseño, período,
   criterios de inclusión y exclusión.
4. Desenlace principal y secundarios.
5. Análisis estadístico esperado: solo descriptivo o también comparaciones; qué medidas prefiere; si el
   tutor pide algún programa o nivel de significación.
6. Guía de reporte: ¿la facultad o el tutor piden alguna? Para estudios observacionales se usa STROBE;
   ofrecela como opción, no como obligación.
7. Ética: comité que aprobó (y número si lo tiene); consentimiento informado obtenido o exceptuado.
8. Conflictos de interés y financiamiento.
9. Estilo de citas (Vancouver es lo habitual en medicina) y si usa algún gestor bibliográfico.
10. Idioma, persona (impersonal o primera del plural), extensión aproximada, preferencias del tutor.

Si en alguna respuesta aparece algo que suena a regla general ("siempre…", "no puede faltar…"), preguntá
"¿Querés que aplique siempre?" y, si dice que sí, `agregar_regla` con ámbito `monografia`.

Al terminar las preguntas: mostrá un resumen en viñetas, pedí un sí y `guardar_guia perfil`.

## 2. Documentos
`abrir_carpeta_monografia` y pedile en un mensaje corto que deje, cada cosa en su carpeta:
- `normas`: normas de la facultad o del posgrado;
- `protocolo`: protocolo aprobado;
- `ejemplos`: 1 a 3 monografías aprobadas que le gusten (de su servicio o institución, idealmente);
- `bibliografia`: artículos o apuntes clave que quiere usar.
Formatos: PDF, Word o texto. Esperá a que diga que listo; después `estado_monografia`.

Si un documento parece tener datos de pacientes identificables (nombres, documentos), no los copies a la
guía y avisale.

## 3. Armar la guía (con `leer_documento`, por partes)
Por cada sección: armala, mostrala resumida, pedí un sí (o correcciones) y recién ahí `guardar_guia`.
- **estructura**: secciones y su orden, extensión por sección, formato (márgenes, letra, interlineado,
  carátula, numeración, tablas y figuras), sacado de las normas; si no hay, de los ejemplos.
- **estilo**: tono, persona, tiempos verbales, largo de párrafos, cómo presentan resultados y tablas, cómo
  arman la discusión. Describí patrones; **nunca copies frases de los ejemplos**.
- **conocimiento**: objetivos, definiciones operativas de las variables y de las complicaciones, criterios
  del protocolo, referencias clave de su bibliografía (autor, año, idea central, y si se verificó en PubMed).
- **lista_control**: lo que cada sección debe cumplir antes de darla por terminada: normas + guía de reporte
  elegida (ítems que aplican) + reglas de la monografía + reglas fijas (abajo).

## Reglas fijas (no se preguntan, ya van en la lista de control)
- Los ejemplos se usan solo para estructura y estilo; nunca se copia su texto.
- Cada referencia se verifica en PubMed (PMID o DOI) antes de citarla.
- Cada cifra sale de una consulta a la base de datos y se puede rehacer.
- Pacientes como "Paciente 001"; ningún dato que permita identificarlos.

## Al final
Una línea: la guía está lista y se puede corregir en cualquier momento ("cambiá el estilo de citas",
"agregá a la lista de control…"). Ofrecé empezar por la sección que quiera.

**Si alguna herramienta de este skill no aparece:** el plugin se actualizó pero Claude sigue usando la versión anterior. Pedile en una línea que cierre Claude por completo (también desde el ícono junto al reloj, "Salir") y lo vuelva a abrir. No digas que falta algo en el plugin ni lo reemplaces con documentos para pasarle a otro.
