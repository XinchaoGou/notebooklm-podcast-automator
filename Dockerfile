# Playwright image ships with Chromium and system deps preinstalled.
FROM mcr.microsoft.com/playwright/python:v1.49.1-noble

RUN apt-get update && apt-get install -y --no-install-recommends \
    novnc \
    websockify \
    x11vnc \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY pyproject.toml .
COPY src/ src/
COPY docker/entrypoint.sh /usr/local/bin/entrypoint.sh

RUN pip install --no-cache-dir --break-system-packages --ignore-installed typing-extensions -e . \
    && chmod +x /usr/local/bin/entrypoint.sh

EXPOSE 8080 6080

ENTRYPOINT ["/usr/local/bin/entrypoint.sh"]
