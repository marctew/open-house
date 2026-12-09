# Open House: API, stream engine, Alexa bridge, Spotify/AirPlay receivers in one container.
# Build:  docker compose build            (add --build-arg SPOTIFY=1 to compile librespot, ~10 min)

ARG SPOTIFY=0

FROM rust:1-bookworm AS librespot
ARG SPOTIFY
RUN if [ "$SPOTIFY" = "1" ]; then \
      apt-get update && apt-get install -y --no-install-recommends libasound2-dev pkg-config && \
      cargo install librespot --locked --no-default-features --features "with-libmdns native-tls" --root /out; \
    else mkdir -p /out/bin; fi

FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg shairport-sync ca-certificates \
    && rm -rf /var/lib/apt/lists/*
COPY --from=librespot /out/bin/ /usr/local/bin/
WORKDIR /app
COPY pyproject.toml README.md ./
COPY openhouse ./openhouse
RUN pip install --no-cache-dir .
ENV DATA_DIR=/data PORT=8790
VOLUME ["/data"]
EXPOSE 8790
HEALTHCHECK --interval=30s --timeout=5s CMD python -c "import urllib.request,os;urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\",\"8790\")}/healthz',timeout=4)"
CMD ["python", "-m", "openhouse"]
