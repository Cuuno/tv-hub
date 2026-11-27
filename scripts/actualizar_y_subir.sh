#!/usr/bin/env bash
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
M3U_DIR="/home/cuuno/Documentos/NUVIO/Listas m3u"
SCRIPT="/home/cuuno/.gemini/antigravity/scratch/android-tv-toolkit/limpiar_m3u.py"

if [ -f "$SCRIPT" ] && [ -d "$M3U_DIR" ]; then
  echo "🔄 Limpiando listas M3U..."
  python3 "$SCRIPT" \
    --entrada "$M3U_DIR" \
    --salida "$REPO_DIR/iptv/maestra_nuvio.m3u" \
    --salida-horizon "$REPO_DIR/iptv/maestra_horizon.m3u" \
    --max-por-calidad 3
fi

cd "$REPO_DIR"
git add iptv/ collections/
if git diff --cached --quiet; then
  echo "✅ Sin cambios nuevos para subir."
else
  git commit -m "Actualización automática $(date '+%Y-%m-%d %H:%M')"
  git push origin main
  echo "🚀 Subido a GitHub correctamente."
fi
