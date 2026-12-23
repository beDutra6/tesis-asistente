# Instrucciones para la IA — Vault de la monografía

Estudio: traqueostomía percutánea guiada por FBC en UCI. Serie de 63 casos, observacional, descriptivo,
retrospectivo (agosto 2021 – mayo 2026). Objetivo: describir complicaciones precoces y tardías.

## Qué hay en este Vault
- `tesis.sqlite`: texto ANONIMIZADO de cada historia, por página, y las variables extraídas.
- `diccionario.yaml`: variables a extraer, tipos, unidades y valores válidos.
- `exportes/`: `dataset.xlsx`, `dataset.json` y un resumen por paciente.

## Cómo acceder
- Con el plugin (MCP): herramientas `listar_pacientes`, `ver_diccionario`, `mapa_paciente`, `leer_paginas`,
  `buscar_texto`, `guardar_variables`, `ver_paciente`, `marcar_paciente`, `calcular_puntajes`,
  `reporte_calidad`, `consultar_sql`, `exportar_dataset`.
- Con terminal: el comando `tesis` tiene los mismos comandos (`tesis --help`).
- Sin ninguno de los dos (IA web): usar `exportes/dataset.xlsx` y `exportes/resumenes/`.

## Reglas
1. No inventar datos. Si no figura en la historia: `no_consta`.
2. En complicaciones, `no` solo si la historia dice explícitamente que no ocurrió. Sin registro = `no_consta`.
3. Todo dato lleva la página de origen. Al citar en la monografía: "Paciente 001, p. 34".
4. Pacientes: "Paciente 001". Nunca intentar reidentificar a un paciente.
5. Fechas: aparecen reales con el día desde el ingreso al lado ("24/06/2023 [Día n]", día 0 = ingreso).
6. No inventar siglas. Solo siglas médicas establecidas (UCI, VM, IOT, FBC, ORL, TQT, SOFA, APACHE II, PaFi,
   PEEP, FiO2, INR, IMC, HTA, EPOC). Lo demás, escrito completo.
7. APACHE II, SAPS 3, SOFA, SOFA 2, PaFi e IMC los calcula el programa. APACHE II: se calcula con lo que haya; queda "incompleto" solo si no se buscó la edad, el Glasgow o la enfermedad crónica. SAPS 3: queda "incompleto" sin edad, tipo de ingreso, situación quirúrgica o motivo. En los cuatro, lo demás que falta se cuenta como normal y queda anotado.
8. Complicaciones tardías: solo algunos pacientes tuvieron consulta ORL. No calcular incidencia sobre los 63
   como si todos hubieran tenido el mismo seguimiento; usar `nivel_confirmacion`.
9. Nunca abrir la carpeta privada (`TesisPrivado`): tiene los originales y la tabla de identidades.
