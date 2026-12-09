# Open House: API, stream engine, Alexa bridge, Spotify/AirPlay receivers in one container.
# Build:  docker compose build     (--build-arg SPOTIFY=0 to leave librespot out)
#
# librespot comes from the raspotify .deb (a prebuilt binary; its service isn't used).
# AirPlay needs the host's avahi: run with host networking and mount /run/dbus (see docker-compose.yml).

FROM python:3.12-slim
ARG SPOTIFY=1
ARG RASPOTIFY=0.48.4
ARG LIBRESPOT=v0.8.0-99b6088
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg shairport-sync ca-certificates curl \
    && if [ "$SPOTIFY" = "1" ]; then \
         arch=$(dpkg --print-architecture) && \
         curl -fsSL -o /tmp/r.deb "https://github.com/dtcooper/raspotify/releases/download/${RASPOTIFY}/raspotify_${RASPOTIFY}.librespot.${LIBRESPOT}_${arch}.deb" && \
         dpkg-deb -x /tmp/r.deb /tmp/r && install -m 755 /tmp/r/usr/bin/librespot /usr/local/bin/librespot && \
         rm -rf /tmp/r /tmp/r.deb; \
       fi \
    && apt-get purge -y curl && apt-get autoremove -y && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY pyproject.toml README.md ./
COPY openhouse ./openhouse
RUN pip install --no-cache-dir .
ENV DATA_DIR=/data PORT=8790
VOLUME ["/data"]
EXPOSE 8790
HEALTHCHECK --interval=30s --timeout=5s CMD python -c "import urllib.request,os;urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\",\"8790\")}/healthz',timeout=4)"
CMD ["python", "-m", "openhouse"]
