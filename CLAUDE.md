# tesis-asistente

Antes de trabajar, leé `HANDOFF.md`: contexto del proyecto, decisiones tomadas, estado y próximos pasos.

Reglas rápidas:
- **No inventar ni asumir.** Al implementar, no agregar nada que Bruno no haya pedido ni decidir por él o por el médico
  (criterios de cálculo, qué variables o puntajes entran o quedan afuera, valores por defecto). Ante la duda, preguntar
  antes de cambiarlo; no hacerlo y avisar después.
- Nunca commitear ni pegar en el chat datos reales de pacientes (PDF, `.sqlite`, carpetas del Vault).
- Diagnósticos sobre PDF originales o texto sin anonimizar: mostrar SOLO texto enmascarado (letras → X,
  dígitos → 9), enmascarando dentro del propio script. No listar nombres de archivo de originales (llevan el
  nombre del paciente): solo cantidades, tamaños y páginas.
- Tests solo con datos inventados (`tests/ficticias.py`). Correr `.venv/bin/pytest` después de cada cambio.
- Pacientes como "Paciente 001". Sin siglas inventadas: solo siglas médicas establecidas.
- Textos para el usuario en español.
- Plataformas: tiene que andar en Mac Intel, Mac Apple Silicon y Windows (la Mac del médico es Intel). Toda
  dependencia nueva o actualizada debe tener paquete listo (wheel) para las tres: nada que haya que compilar.
  `tests/test_dependencias.py` lo controla sobre `uv.lock`; si falla, fijar una versión que tenga el paquete
  (ver la restricción de `cryptography` en `pyproject.toml`) en vez de quitar el test.
