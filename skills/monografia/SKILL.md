---
name: monografia-tqt
description: Analizar los datos y redactar la monografía de traqueostomía percutánea guiada por FBC a partir del Vault (estadística descriptiva, tablas, marco teórico con PubMed, discusión, referencias Vancouver). Usar para preguntas sobre los resultados o para escribir cualquier sección de la monografía.
---

# Análisis y redacción de la monografía

**Estudio:** observacional, descriptivo, retrospectivo. Serie de 63 casos de traqueostomía percutánea guiada
por FBC en UCI, agosto 2021 – mayo 2026. Mismo equipo operador en todos los casos. Objetivo: describir
complicaciones precoces (procedimiento y UCI) y tardías (consultas ORL posteriores).

## Datos
- Consultá con `consultar_sql` sobre la vista `datos(paciente, bloque, variable, clave, valor, pagina, nota)`.
- Para tablas y gráficos usá `exportar_dataset` y trabajá con `exportes/dataset.xlsx` en Python.
- Cada cifra que escribas tiene que salir de una consulta. No estimes ni redondees "a ojo".

## Análisis
- Variables continuas: mediana y rango intercuartílico (o media y desvío si la distribución lo justifica).
- Categóricas: n y %, con intervalo de confianza del 95 % (Wilson) para las complicaciones.
- Siempre informar el denominador y cuántos `no_consta` hay en cada variable.
- No hacer regresión multivariada salvo que el médico lo pida: muestra chica y pocos eventos.
- **Complicaciones tardías:** el denominador son los pacientes con seguimiento ORL registrado, no los 63.
  Usar `seguimiento_orl.nivel_confirmacion` para separar confirmadas por endoscopía, diagnóstico clínico,
  síntomas sin confirmación y sin seguimiento.
- Si APACHE II o SOFA están incompletos en algunos pacientes, informar con cuántos se calculó.
  Si en un paciente el calculado quedó incompleto pero hay `apache_ii_registrado` (o `sofa_registrado`),
  se puede usar ese valor siempre que se informe cuántos valores son calculados y cuántos registrados.

## Redacción
- Español formal médico. Pacientes como "Paciente 001"; nunca intentar reidentificar.
- Sin siglas inventadas: solo las médicas establecidas, definidas la primera vez que aparecen.
- Bibliografía: buscar con el conector de PubMed. Citar solo artículos verificados en PubMed (con PMID o DOI),
  nunca de memoria. Formato Vancouver.
- Discusión: comparar con series internacionales de traqueostomía percutánea (con y sin guía broncoscópica),
  señalando las limitaciones: retrospectivo, centro único, registro incompleto, seguimiento ORL parcial.
- La homogeneidad del equipo operador reduce variabilidad, pero no demuestra por sí sola mayor seguridad.
