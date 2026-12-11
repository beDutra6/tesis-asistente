#!/bin/sh
# Instalador del asistente de la monografía para Mac.
# Formas de usarlo (todas hacen lo mismo):
#   - doble clic en "Instalar en Mac.command"
#   - que Claude lo corra (sin Terminal para el médico)
#   - en Terminal:  curl -LsSf https://raw.githubusercontent.com/beDutra6/tesis-asistente/main/instalar/mac.sh | sh
# No usa sudo en la Terminal: cuando hace falta la contraseña, la pide la Mac en su propia ventana.
set -e
REPO="git+https://github.com/beDutra6/tesis-asistente"

aviso() {  # ventana de la Mac (si no se puede, solo texto)
  osascript -e "display dialog \"$1\" buttons {\"OK\"} default button 1 with title \"Asistente de la monografía\"" >/dev/null 2>&1 || true
}

echo ""
echo "Instalando el asistente de la monografía. Tarda uno o dos minutos..."

# 1. uv (instala Python y las dependencias solo). Sin sudo: queda en ~/.local/bin
if command -v uv >/dev/null 2>&1; then
  UV="$(command -v uv)"
elif [ -x "$HOME/.local/bin/uv" ]; then
  UV="$HOME/.local/bin/uv"
elif [ -x /opt/homebrew/bin/uv ]; then
  UV=/opt/homebrew/bin/uv
else
  curl -LsSf https://astral.sh/uv/install.sh | sh >/dev/null 2>&1
  UV="$HOME/.local/bin/uv"
fi
[ -x "$UV" ] || { aviso "No se pudo descargar el instalador. Revisá la conexión a internet y probá de nuevo."; exit 1; }

# 2. Python y el programa: deja todo descargado para que Claude arranque rápido la primera vez
"$UV" python install 3.12 >/dev/null 2>&1 || true
"$UV" tool install --force --quiet "$REPO"

# 3. Claude abierto desde el Dock no ve ~/.local/bin: dejamos uv en /usr/local/bin, que sí ve.
#    La contraseña la pide la Mac en una ventana propia (no hace falta escribir nada en la Terminal).
if [ "$(readlink /usr/local/bin/uv 2>/dev/null || true)" != "$UV" ] && [ "$UV" != /usr/local/bin/uv ]; then
  if ! osascript -e "do shell script \"mkdir -p /usr/local/bin && ln -sf '$UV' /usr/local/bin/uv\" with prompt \"El asistente de la monografía necesita tu contraseña de la Mac (la de encender la computadora) para terminar de instalarse.\" with administrator privileges" >/dev/null 2>&1; then
    aviso "Falta un paso: hay que volver a abrir el instalador y escribir la contraseña de la Mac cuando la pida."
    exit 1
  fi
fi

"$("$UV" tool dir --bin)/tesis" --help >/dev/null
echo ""
echo "Listo, el programa quedó instalado."
aviso "Listo, el asistente quedó instalado. Ahora cerrá Claude por completo (Cmd+Q) y volvé a abrirlo."
