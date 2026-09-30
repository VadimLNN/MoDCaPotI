FROM python:3.13-slim-bookworm

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    chromium \
    chromium-driver \
    ca-certificates fonts-liberation \
    xvfb x11vnc novnc websockify nginx \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .

RUN pip install --no-cache-dir -r requirements.txt

ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 \
    CHROMIUM_BINARY=/usr/bin/chromium CHROMEDRIVER_PATH=/usr/bin/chromedriver \
    IN_DOCKER=1 DISPLAY=:99

COPY . .

RUN python -c 'import json, subprocess; from pathlib import Path; Path("/usr/share/novnc/package.json").write_text(json.dumps({"name": "noVNC", "version": subprocess.check_output(["dpkg-query", "-W", "-f=${Version}", "novnc"], text=True).strip()}))'

CMD ["bash", "start-web.sh"]
