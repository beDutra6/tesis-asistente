---
name: visor-pacientes
description: Mostrar los datos extraídos en una pantalla con el listado de pacientes (filtrable y ordenable, tipo tabla) y el detalle de cada paciente al hacer clic, donde también se pueden corregir valores a mano. Usar cuando el usuario quiera ver, revisar, recorrer o filtrar los datos cargados ("mostrame los datos", "quiero ver la tabla de pacientes", "abrí el visor", "cómo van los pacientes", "mostrame el paciente 3").
---

# Pantalla de pacientes

El usuario es médico y no es técnico: no le muestres rutas, comandos ni nombres de herramientas.

1. `estado_inicial`. Si no está configurado o no hay pacientes cargados, seguí el skill `bienvenida`.
2. `abrir_visor`. Se abre sola en el navegador de su computadora.
3. Contale en dos o tres líneas cómo se usa:
   - Arriba, un resumen (pacientes, completos, en proceso, con alguna complicación).
   - Tocar el título de una columna la ordena; debajo de cada título hay un filtro. En los números se puede
     escribir >10, <5 o 10-20. El buscador de arriba busca en todos los datos.
   - Clic en un paciente abre su detalle a la derecha, agrupado por secciones, con la página de la historia
     de donde salió cada dato. Las flechas ↑ ↓ pasan al paciente siguiente.
   - "Columnas" agrega a la tabla cualquier variable del diccionario.
   - Para corregir un dato: clic sobre el valor en el detalle, cambiarlo y "Guardar". Se guarda al momento en
     la base y queda marcado como "Corregido a mano en la pantalla" (con registro de valor anterior y nuevo).
     APACHE II y SOFA se recalculan solos; no se editan.
4. Si pidió un paciente puntual, decile que lo busque en la tabla o que escriba su número en el buscador.

Privacidad, si pregunta: la pantalla la sirve el mismo asistente, solo para el navegador de su computadora;
nada se sube a internet ni se puede abrir desde otra computadora. Mientras Claude esté abierto se puede editar;
si se cierra, la página deja de guardar (se vuelve a pedir y listo). Solo tiene los
datos ya extraídos (sin nombres ni documentos de pacientes) y no incluye el texto de las historias.

Si después se cargan más pacientes, alcanza con recargar la página del navegador.
