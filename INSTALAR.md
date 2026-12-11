# Instalación para el usuario final

El médico abre Claude Desktop en **modo Cowork** y pega **este único mensaje**. Claude pide los permisos que
necesite, instala todo y le dice que abra una conversación nueva. Ahí arranca la bienvenida.

```
Estoy en modo Cowork. Instalá en esta computadora el asistente de mi monografía y dejalo listo para usar.
Soy médico, no técnico: hacé vos todo lo que puedas, contame en una línea qué estás haciendo y no me muestres
comandos ni rutas salvo que sea imprescindible.

Para hacerlo, pedime los permisos que necesites (usar la terminal, controlar la computadora o abrir apps)
y esperá a que los acepte. No te rindas sin antes pedírmelos.

1. Instalá el programa corriendo en esta computadora (no en un entorno aislado) el instalador oficial:
   - En Mac, en Terminal:
     curl -LsSf https://raw.githubusercontent.com/beDutra6/tesis-asistente/main/instalar/mac.sh | sh
     (al final la Mac muestra una ventana pidiendo la contraseña de la computadora: avisame para que la escriba yo).
   - En Windows, en PowerShell:
     irm https://raw.githubusercontent.com/beDutra6/tesis-asistente/main/instalar/windows.ps1 | iex
   Si con los permisos igual no podés correrlo vos, abrime la Terminal (Mac) o PowerShell (Windows),
   decime exactamente qué pegar y esperá a que te diga "listo".
2. Instalá el plugin: agregá el marketplace de GitHub beDutra6/tesis-asistente e instalá tesis-asistente.
   Si no podés hacerlo vos, guiame de a un clic por vez: Personalizar → Explorar plugins → Personal → + →
   Agregar marketplace desde GitHub → beDutra6/tesis-asistente → instalar tesis-asistente.
3. Cuando esté todo, decime en una frase que ya quedó listo y que, para empezar, cierre Claude por completo,
   lo vuelva a abrir, abra una conversación nueva en modo Cowork y escriba "Empezar".

Si algo falla, explicámelo en una frase y decime a quién pedirle ayuda.
```

El plugin se carga recién en una conversación nueva; por eso el paso final es abrir una y escribir **"Empezar"**.

## Si el mensaje no alcanza (instalación a mano, 3 pasos)

1. **Programa.**
   - Mac: doble clic en instalar/Instalar en Mac.command (si la Mac no lo deja abrir: clic derecho → Abrir), o abrir Terminal, pegar la línea de abajo y Enter. La contraseña la pide la Mac en una ventana.
     ```
     curl -LsSf https://raw.githubusercontent.com/beDutra6/tesis-asistente/main/instalar/mac.sh | sh
     ```
   - Windows: abrir PowerShell, pegar la línea de abajo y Enter (o hacer doble clic en
     `instalar/Instalar en Windows.cmd`).
     ```
     irm https://raw.githubusercontent.com/beDutra6/tesis-asistente/main/instalar/windows.ps1 | iex
     ```
2. **Plugin.** Cerrar Claude por completo y abrirlo. Personalizar → Explorar plugins → Personal → + →
   Agregar marketplace desde GitHub → `beDutra6/tesis-asistente` → instalar **tesis-asistente**.
3. **Empezar.** Conversación nueva en modo Cowork → escribir **"Empezar"**.

El instalador pone `uv` (que se encarga de Python y las dependencias) y deja el programa descargado, así el
primer arranque en Claude es rápido. En Mac además deja `uv` en `/usr/local/bin`, porque Claude abierto desde
el Dock no ve `~/.local/bin`.
