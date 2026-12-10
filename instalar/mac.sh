#!/bin/sh
# Instalador del asistente de la monografía para Mac.
# Uso (en Terminal):  curl -LsSf https://raw.githubusercontent.com/beDutra6/tesis-asistente/main/instalar/mac.sh | sh
set -e
REPO="git+https://github.com/beDutra6/tesis-asistente"

echo ""
echo "Instalando el asistente de la monografía. Tarda uno o dos minutos..."

# 1. uv (instala Python y las dependencias solo)
if command -v uv >/dev/null 2>&1; then
  UV="$(command -v uv)"
elif [ -x "$HOME/.local/bin/uv" ]; then
  UV="$HOME/.local/bin/uv"
else
  curl -LsSf https://astral.sh/uv/install.sh | sh >/dev/null
  UV="$HOME/.local/bin/uv"
fi

# 2. El programa (deja todo descargado para que Claude arranque rápido)
"$UV" tool install --force --quiet "$REPO"

# 3. Claude abierto desde el Dock no ve ~/.local/bin: dejamos uv donde sí lo encuentra
if [ ! -x /usr/local/bin/uv ]; then
  echo ""
  echo "La Mac te va a pedir tu contraseña (la de encender la computadora) para terminar."
  echo "Mientras la escribís no se ven los caracteres; es normal. Después tocá Enter."
  sudo mkdir -p /usr/local/bin
  sudo ln -sf "$UV" /usr/local/bin/uv
fi

"$("$UV" tool dir --bin)/tesis" --help >/dev/null
echo ""
echo "Listo, el programa quedó instalado."
echo "Ahora cerrá Claude por completo (Cmd+Q) y seguí con el paso 2 de las instrucciones."
