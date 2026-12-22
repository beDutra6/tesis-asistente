---
name: bienvenida
description: Primera puesta en marcha (en la primera conversación después de instalar el plugin, o con "Empezar") del asistente de la monografía y ayuda para cargar historias clínicas nuevas. Usar cuando el usuario empieza ("empezar", "hola", "¿cómo empiezo?", "configurá todo", "quiero cargar historias"), cuando `estado_inicial` dice que no está configurado, o cuando no sabe dónde poner los PDF.
---

# Bienvenida y puesta en marcha

El usuario es médico y **no es técnico**. Hablale en español simple y cálido, en pasos cortos.
**Nunca** le muestres rutas de carpetas, comandos, nombres de herramientas, ni palabras como Vault, MCP,
SQLite, terminal o ingesta. Decí "la carpeta de historias", "cargar las historias", "tu monografía".
Hacé vos todo lo técnico con las herramientas; a él solo le pedís cosas que pueda hacer con el mouse.

## 1. Ver en qué punto está
Llamá a `estado_inicial`. Si la herramienta no existe o no responde, seguí "Si el asistente no arranca" (abajo).
- Si `configurado` es falso → seguí con el paso 2.
- Si ya está configurado → saltá al paso 3 o, si hay historias sin cargar, al paso 4.

## 2. Preparar todo (solo la primera vez)
1. Contale en dos o tres frases qué hace el asistente:
   - Lee las historias clínicas que descargó de Geo Salud y saca los datos de la monografía, un paciente a la vez.
   - Antes de que yo lea nada, el programa borra en su computadora nombres, cédulas y otros documentos, teléfonos y
     direcciones. Yo solo veo "Paciente 001", "Paciente 002"… Los originales nunca salen de su computadora.
2. Llamá a `abrir_carpeta_historias`. Se abre una carpeta en su pantalla.
   Si la herramienta no pudo abrirla, pedile ayuda a quien le instaló el asistente; no le dictes la ruta.

## 3. Explicarle cómo dejar los PDF
Decile, tal cual o con tus palabras:
- "Arrastrá a esa carpeta los PDF de las historias tal como los descargaste de Geo Salud."
- "Si un paciente tiene más de un PDF (por ejemplo, la descripción operatoria aparte), dejalos con el mismo
  nombre y agregale algo entre paréntesis al segundo, por ejemplo `Pérez (DO)`. O ponelos juntos en una
  carpetita con el nombre del paciente. Yo los uno solo."
- "Si tenés un Excel con las paraclínicas de cada paciente (Hb, plaquetas, creatininemia…), dejalo en la misma
  carpeta. El programa saca los valores en tu computadora y a mí no me llegan los nombres ni las cédulas."
- "Si tenés un PDF o registro tuyo para comparar, poné un nombre que empiece con **Registro**: lo guardo
  aparte y no lo mezclo con las historias."
- "Avisame cuando termines."
Si en algún momento te dice en qué carpeta tiene los PDF (por ejemplo "están en Descargas"), no hace falta que
los mueva: usá `importar_historias` con esa carpeta. No repitas la ruta en tu respuesta.

## 4. Cargar las historias
Cuando avise, llamá a `ingestar_historias` (o `importar_historias` si te dijo dónde están). Contale el
resultado en lenguaje simple: "Cargué 3 historias: Pacientes 001, 002 y 003."
- Si algún paciente sale con anonimización **revisar**: no lo uses todavía. Explicale que el programa no pudo
  confirmar que se borraron todos sus datos personales y que, antes de seguir con ese paciente, alguien de
  confianza tiene que revisarlo (quien le instaló el asistente). Seguí con los demás.
- Si no se cargó nada, preguntale si dejó los PDF en la carpeta que se abrió y ofrecé abrirla de nuevo.

## 5. Próximo paso
Proponele empezar: "¿Querés que extraiga los datos del Paciente 001?" A partir de ahí seguí el skill
`extraccion-historias`.

## Si el asistente no arranca
El plugin trae dos conectores, "tesis" y "tesis-mac"; en cada computadora funciona uno y el otro puede
figurar con error. Eso es normal: si las herramientas responden, ignoralo y no lo menciones.

Si ninguna responde, casi siempre es la primera vez en una computadora nueva: en Mac el asistente se
instala solo en segundo plano y puede no llegar a tiempo en el primer arranque.
1. Primera vez que pasa: "Me estoy terminando de instalar. Cerrá Claude por completo (en Mac: Cmd+Q; en
   Windows: clic derecho en el ícono junto al reloj → Salir), esperá unos tres minutos, abrilo de nuevo y
   escribime Empezar."
2. Si vuelve a pasar después de eso, seguí con el instalador de doble clic (abajo). Vos no lo corras
   (Claude no puede descargar programas desde el chat, y no hay que intentar saltear esa protección).
Instalador de doble clic:
- El instalador ya está en su computadora, dentro del plugin: en la carpeta `instalar` que está dos niveles
   arriba de la carpeta de este skill (la "base directory" de este skill, subir a la raíz del plugin):
   - Mac: `instalar/Instalar en Mac.command`
   - Windows: `instalar/Instalar en Windows.cmd`
- Mostráselo en pantalla: en Mac `open -R "<ruta del archivo>"` (abre el Finder con el archivo marcado);
   en Windows `explorer /select,"<ruta del archivo>"`. Si no podés, copialo a su Escritorio y decile que
   está ahí.
- Decile, corto:
   - "Falta instalar una parte del asistente. Te abrí una ventana con un archivo marcado: hacele doble clic."
   - Mac: "Se abre una ventana negra que trabaja sola uno o dos minutos. Cuando la Mac pida tu contraseña
     (la de encender la computadora) en una ventanita, escribila y tocá OK. Si la Mac dice que no puede
     abrir el archivo: clic derecho sobre él → Abrir → Abrir."
   - Windows: "Se abre una ventana que trabaja sola uno o dos minutos. Si Windows pregunta si querés
     ejecutarlo, tocá Más información → Ejecutar de todas formas."
   - "Cuando termine, cerrá Claude por completo (Mac: Cmd+Q; Windows: clic derecho en el ícono junto al
     reloj → Salir), abrilo de nuevo y escribime Empezar."
- Si no encontrás el archivo o no podés mostrárselo: que le pida a quien le instaló el asistente que lo
   instale en esa computadora. No le muestres el error técnico ni le pidas usar la Terminal.

## Privacidad
- Si te escribe el nombre de un paciente, no lo repitas; usá `numero_de_paciente` para saber su número y
  hablá siempre de "Paciente 00N". Podés decirle que no hace falta que te diga nombres.
- Nunca abras ni leas la carpeta de historias ni los PDF directamente: solo con las herramientas.
