# Recipes Saver in a container.
# Build and start:  docker compose up -d --build      then open http://localhost:8000
FROM python:3.12-slim
LABEL org.opencontainers.image.source="https://github.com/Uroth/recipes_saver" \
      org.opencontainers.image.description="Save recipes from YouTube, Facebook and recipe sites, with videos, tags and macros" \
      org.opencontainers.image.licenses="MIT"

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    # listen on all interfaces inside the container, keep data in the /data volume, no browser to open
    HOST=0.0.0.0 \
    PORT=8000 \
    OPEN_BROWSER=no \
    DATA_DIR=/data \
    # drop cookies.txt files from the "Get cookies.txt LOCALLY" extension here when YouTube asks for them
    COOKIES_FOLDER=/data/cookies \
    # caches (yt-dlp, Deno) also go to /data, so the container works with any user (e.g. Unraid's 99:100)
    XDG_CACHE_HOME=/data/.cache \
    DENO_DIR=/data/.cache/deno

WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY app.py .
COPY recipes_saver ./recipes_saver

# run as an ordinary user, not root
RUN useradd --create-home --uid 1000 app \
    && mkdir -p /data/cookies \
    && chown -R app:app /data
USER app

VOLUME /data
EXPOSE 8000
HEALTHCHECK --interval=1m --timeout=5s --start-period=30s \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/settings/state', timeout=4)"

CMD ["python", "app.py"]
