# tesis-asistente

Antes de trabajar, leé `HANDOFF.md`: contexto del proyecto, decisiones tomadas, estado y próximos pasos.

Reglas rápidas:
- Nunca commitear ni pegar en el chat datos reales de pacientes (PDF, `.sqlite`, carpetas del Vault).
- Diagnósticos sobre PDF originales o texto sin anonimizar: mostrar SOLO texto enmascarado (letras → X,
  dígitos → 9), enmascarando dentro del propio script. No listar nombres de archivo de originales (llevan el
  nombre del paciente): solo cantidades, tamaños y páginas.
- Tests solo con datos inventados (`tests/ficticias.py`). Correr `.venv/bin/pytest` después de cada cambio.
- Pacientes como "Paciente 001". Sin siglas inventadas: solo siglas médicas establecidas.
- Textos para el usuario en español.
