---
name: extraccion-historias
description: Extraer las variables de la monografía de las historias clínicas anonimizadas del Vault, un paciente a la vez. Usar cuando el usuario pida extraer, cargar, completar o revisar datos de pacientes ("extraé el paciente 005", "seguí con los pendientes").
---

# Extracción de variables de historias clínicas

Trabajás con el Vault local de la monografía (traqueostomía percutánea guiada por FBC). El texto ya está
anonimizado. Usás las herramientas del MCP `tesis` (o el comando `tesis` en terminal, con los mismos nombres).

## Antes de empezar
1. `ver_diccionario` — leé las reglas y todas las variables. No cargues nada fuera del diccionario.
2. `listar_pacientes` con estado `en_proceso` y luego `pendiente`. Retomá primero los que quedaron en proceso.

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
- **Unidades:** convertí a la unidad del diccionario (ej. plaquetas en x10^3/µL: 150.000 → 150) y anotalo en `nota`.
- **Fechas:** el texto trae "[Día n]". Los días entre eventos salen de restar esos números.
- **Complicaciones:** separá las del procedimiento, las de UCI posteriores y las tardías (ORL).
- **Siglas:** solo siglas médicas establecidas; nada inventado.
- **Privacidad:** si ves un nombre, documento o dato personal que quedó sin anonimizar, no lo copies a ningún
  lado y avisale al usuario el número de paciente y la página.
- Nunca abras la carpeta `TesisPrivado`.

## Al final de una tanda
`reporte_calidad` y un resumen corto al usuario: pacientes completados, variables con muchos `no_consta`,
puntajes incompletos y dudas.
