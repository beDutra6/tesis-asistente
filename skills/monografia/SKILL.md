---
name: monografia-tqt
description: Analizar los datos y redactar la monografía siguiendo la guía y las reglas que definió el médico (estructura, estilo, objetivos, análisis, citas), con lista de control por sección y bibliografía verificada en PubMed. Usar para preguntas sobre los resultados o para escribir o revisar cualquier sección de la monografía.
---

# Análisis y redacción de la monografía

## Antes de escribir (siempre)
1. `estado_inicial`: reglas del médico. Las de ámbito `monografia` y `general` mandan.
2. `estado_monografia`. Si la guía no está lista (`lista` falso), decilo en una línea y seguí el skill
   `monografia-inicio`. Para una pregunta suelta sobre resultados no hace falta la guía.
3. `ver_guia`: perfil, estructura, estilo, conocimiento, lista de control y reglas. Es la fuente de verdad:
   objetivos, diseño, período, desenlaces, análisis, citas, idioma y formato salen de ahí, no de suposiciones.
   Si algo que necesitás no está, preguntá en una línea (y ofrecé sumarlo a la guía).
4. `ver_bitacora` (ámbito `monografia`, sin las automáticas si son muchas) y `versiones_seccion`: qué se
   decidió y qué secciones ya existen. Si vas a cambiar una sección, partí de `ver_seccion`, no de cero.

## Datos
- `consultar_sql` sobre la vista `datos(paciente, bloque, variable, clave, valor, pagina, nota)`; para tablas
  y gráficos, `exportar_dataset` y trabajá con el Excel en Python.
- Cada cifra sale de una consulta. No estimes ni redondees "a ojo". Informá siempre el denominador y cuántos
  "no consta" hay en cada variable.
- Desenlaces que requieren seguimiento (ej. complicaciones tardías): el denominador son los pacientes con
  seguimiento registrado, no el total; separá confirmados, sospechados y sin seguimiento.
- SAPS 3 y SOFA 2: citá Moreno 2005 y Ranzani 2025, aclará cuántos pacientes tienen SAPS 3 completo y qué se contó como
  normal, y no mezcles SOFA con SOFA 2 en un mismo análisis.
- El puntaje principal es SOFA (decisión del médico). SOFA 2 se calcula también y se informa aparte, como complemento.
  Antes de escribir Métodos mirá `puntajes_ya_calculados` (cuáles calculó el médico) y `ver_calculo_puntajes`: si el médico cambió la cuenta, llamalo "modificado" (SOFA modificado) y
  describí el cambio.
- Si APACHE II está incompleto, informá con cuántos pacientes se calculó. En APACHE II y SOFA, lo que faltaba se contó como normal
  (figura en "contados como normales"): decilo en métodos y en cuántos pacientes pasó; si se usa el puntaje anotado
  por el equipo, decí cuántos son calculados y cuántos registrados.

## Análisis
Seguí lo que dice el perfil. Si no lo dice, proponé y pedí un sí antes de hacerlo. Propuesta habitual para una
serie de casos: continuas con mediana y rango intercuartílico (o media y desvío si la distribución lo
justifica); categóricas con n y %, con IC 95 % (Wilson) para los eventos principales; sin modelos
multivariados con muestras chicas o pocos eventos, salvo que lo pida.

## Redacción, sección por sección
1. Escribí una sección por vez, con la estructura y el estilo de la guía. No copies frases de los ejemplos.
2. Bibliografía: buscá con el conector de PubMed; citá solo artículos verificados (PMID o DOI), nunca de
   memoria, en el estilo de citas del perfil.
3. Siglas: solo las médicas establecidas, definidas la primera vez. Pacientes como "Paciente 001".
4. Antes de entregar, pasá la sección por la `lista_control`. Entregá la sección y, debajo, solo lo que no
   se pudo cumplir o lo que requiere decisión del médico (en una o dos líneas, con una pregunta directa).
5. Cuando el médico da la sección por buena (o pide guardarla): `guardar_seccion` con un resumen de qué
   cambió y por qué. Cada guardado es una versión nueva; las anteriores no se pierden.
6. Decisiones tomadas al escribir (un enfoque, un criterio, algo que se dejó afuera): con su OK,
   `anotar_bitacora` tipo `decision`. Lo que quede por resolver: tipo `pendiente`.
7. Si el médico corrige algo que parece general ("en la discusión siempre…"), preguntá "¿Querés que aplique
   siempre?" y, si dice que sí, `agregar_regla` con ámbito `monografia`.

## Respuestas sobre resultados
Breves y en tabla (skill `datos-en-sesion`). Sin interpretar de más: lo que el dato dice y su denominador.

**Si alguna herramienta de este skill no aparece:** el plugin se actualizó pero Claude sigue usando la versión anterior. Pedile en una línea que cierre Claude por completo (también desde el ícono junto al reloj, "Salir") y lo vuelva a abrir. No digas que falta algo en el plugin ni lo reemplaces con documentos para pasarle a otro.
