# Instalación para el usuario final

El médico pega **este único mensaje** en Claude (pestaña Code de Claude Desktop, o Claude Code).
Claude instala todo y arranca la bienvenida, que lo guía paso a paso.

```
Instalá el asistente de mi monografía y dejalo listo para usar. Hacé vos todos los pasos técnicos sin
mostrarme comandos ni rutas, y contame solo en una línea qué estás haciendo:
1. Si no está instalado "uv" (de Astral), instalalo con su instalador oficial.
2. Agregá el marketplace de plugins beDutra6/tesis-asistente e instalá el plugin tesis-asistente.
3. Cuando esté instalado, empezá la bienvenida del asistente (skill "bienvenida") y guiame de a un paso por vez,
   en lenguaje simple: soy médico, no técnico.
Si algo falla, explicámelo en una frase y decime a quién pedirle ayuda.
```

Si la instalación termina pero la bienvenida no arranca (algunas versiones cargan el plugin recién en una
conversación nueva), abrir una conversación nueva y escribir: **"Empezar"**.

Instalación manual desde Claude Desktop: Personalizar → Plugins → Agregar marketplace → `beDutra6/tesis-asistente`
→ instalar **tesis-asistente**. Después, en una conversación nueva: **"Empezar"**.
