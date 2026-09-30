#!/usr/bin/env bash
set -euo pipefail
children=()
cleanup() {
    trap - EXIT INT TERM
    # Give the application time to finish the current bounded browser operation.
    if [[ -n "${app_pid:-}" ]]; then
        kill -TERM "$app_pid" 2>/dev/null || true
        wait "$app_pid" 2>/dev/null || true
    fi
    for child in "${children[@]}"; do kill -TERM "$child" 2>/dev/null || true; done
    wait 2>/dev/null || true
}
trap cleanup EXIT INT TERM
Xvfb :99 -screen 0 1440x1000x24 -nolisten tcp >/dev/null 2>&1 &
children+=("$!")
for attempt in {1..50}; do
    [[ -S /tmp/.X11-unix/X99 ]] && break
    sleep 0.1
done
[[ -S /tmp/.X11-unix/X99 ]] || { echo 'Не удалось запустить экран браузера.'; exit 1; }
x11vnc -display :99 -listen 127.0.0.1 -rfbport 5900 -nopw -forever -shared -quiet >/dev/null 2>&1 &
children+=("$!")
websockify 127.0.0.1:6080 127.0.0.1:5900 >/dev/null 2>&1 &
children+=("$!")
python webapp.py &
app_pid=$!
children+=("$app_pid")
python - <<'PY'
import os
from pathlib import Path
port = int(os.getenv('WEB_PORT', '8080'))
if not 1 <= port <= 65535:
    raise ValueError('WEB_PORT должен быть от 1 до 65535')
Path('/tmp/lab5-nginx.conf').write_text(Path('/app/nginx.conf').read_text().replace(
    'listen 127.0.0.1:8080;', f'listen 127.0.0.1:{port};'))
PY
nginx -c /tmp/lab5-nginx.conf -g 'daemon off;' &
children+=("$!")
echo "Лабораторная №5: откройте http://localhost:${WEB_PORT:-8080} в своём браузере."
wait -n "${children[@]}"
