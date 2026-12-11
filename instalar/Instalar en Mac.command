#!/bin/sh
# Doble clic para instalar el asistente de la monografía en la Mac.
# Usa el instalador que viene junto a este archivo; si no está, lo descarga.
AQUI="$(cd "$(dirname "$0")" && pwd)"
if [ -f "$AQUI/mac.sh" ]; then
  sh "$AQUI/mac.sh"
else
  curl -LsSf https://raw.githubusercontent.com/beDutra6/tesis-asistente/main/instalar/mac.sh | sh
fi
echo ""
echo "Ya podés cerrar esta ventana."
