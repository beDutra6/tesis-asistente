#!/bin/sh
# Arranque del asistente en Mac (y Linux) directamente desde el plugin, sin instalador aparte.
# Lo lanza la app de Claude (conector "tesis-mac"), no el chat.
#
# - Si Claude ya encuentra `uv` en su PATH, arranca el conector "tesis" normal: este se retira para no
#   duplicar herramientas.
# - Si `uv` está instalado en otra carpeta conocida, lo usa por ruta completa.
# - Si no está, lo instala en segundo plano en la carpeta del usuario (sin contraseña) junto con Python y las
#   dependencias. La primera vez puede no llegar a tiempo: al reabrir Claude ya está listo.
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
LOG="$HOME/Library/Logs/tesis-asistente-instalacion.log"
LOCK="$HOME/.tesis-asistente-instalando"
mkdir -p "$HOME/Library/Logs" 2>/dev/null || LOG="/tmp/tesis-asistente-instalacion.log"

if command -v uv >/dev/null 2>&1; then
  echo "uv está en el PATH: el asistente arranca por el conector 'tesis'." >&2
  exit 0
fi

buscar_uv() {
  for c in "$HOME/.local/bin/uv" /opt/homebrew/bin/uv /usr/local/bin/uv "$HOME/.cargo/bin/uv"; do
    [ -x "$c" ] && { echo "$c"; return 0; }
  done
  return 1
}

listo() {  # uv instalado y el entorno del plugin ya armado
  UV="$(buscar_uv)" && [ -d "$ROOT/.venv" ] && [ ! -e "$LOCK" ]
}

if ! listo; then
  # instalación en segundo plano (una sola a la vez; un candado de más de 15 min se considera abandonado)
  if [ -e "$LOCK" ] && [ -z "$(find "$LOCK" -mmin -15 2>/dev/null)" ]; then rm -f "$LOCK"; fi
  if [ ! -e "$LOCK" ]; then
    touch "$LOCK"
    nohup sh -c '
      ROOT="$1"; LOCK="$2"
      UV=""
      for c in "$HOME/.local/bin/uv" /opt/homebrew/bin/uv /usr/local/bin/uv "$HOME/.cargo/bin/uv"; do
        [ -x "$c" ] && { UV="$c"; break; }
      done
      if [ -z "$UV" ]; then
        curl -LsSf https://astral.sh/uv/install.sh | sh && UV="$HOME/.local/bin/uv"
      fi
      [ -n "$UV" ] && "$UV" sync --project "$ROOT" --quiet
      rm -f "$LOCK"
    ' sh "$ROOT" "$LOCK" >>"$LOG" 2>&1 </dev/null &
  fi
  # esperar un rato por si es rápido (Claude no espera mucho a que arranque)
  i=0
  while [ $i -lt 25 ]; do
    listo && break
    sleep 1
    i=$((i + 1))
  done
fi

if listo; then
  exec "$UV" run --project "$ROOT" --quiet tesis-mcp
fi
echo "El asistente se está terminando de instalar. Cerrá Claude por completo (Cmd+Q) y abrilo de nuevo en unos minutos." >&2
exit 1
