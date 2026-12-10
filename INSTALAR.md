# Instalación para el usuario final

El médico pega **este único mensaje** en Claude (pestaña Code de Claude Desktop, o Claude Code).
Claude instala todo y le dice que abra una conversación nueva. Ahí arranca la bienvenida, que lo guía paso a paso.

```
Instalá el asistente de mi monografía y dejalo listo para usar. Hacé vos todos los pasos técnicos sin
mostrarme comandos ni rutas, y contame solo en una línea qué estás haciendo:
1. Si no está instalado "uv" (de Astral), instalalo con su instalador oficial.
2. Agregá el marketplace de plugins beDutra6/tesis-asistente e instalá el plugin tesis-asistente.
3. Cuando esté instalado, decime en una frase simple que ya quedó listo y que, para empezar, abra una
   conversación nueva y escriba "Empezar". Soy médico, no técnico.
Si algo falla, explicámelo en una frase y decime a quién pedirle ayuda.
```

El plugin se carga recién en una conversación nueva; por eso el paso final es abrir una y escribir **"Empezar"**.
En esa conversación arranca la bienvenida.

Instalación manual desde Claude Desktop: Personalizar → Plugins → Agregar marketplace → `beDutra6/tesis-asistente`
→ instalar **tesis-asistente**. Después, en una conversación nueva: **"Empezar"**.
