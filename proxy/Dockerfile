FROM ghcr.io/home-assistant/base-python:3.14-alpine3.24

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

COPY requirements.txt .
RUN python3 -m pip install --no-cache-dir -r requirements.txt

COPY app ./app
COPY run.sh /run.sh

RUN addgroup -g 10001 bridge \
    && adduser -D -u 10001 -G bridge bridge \
    && mkdir -p /app/config \
    && chown -R bridge:bridge /app \
    && chmod a+x /run.sh

USER bridge
EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 \
    CMD python3 -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/healthz', timeout=3)"

# The HA base image entrypoint is S6; this app runs a single process via
# run.sh in both add-on (init: true) and standalone Docker modes.
ENTRYPOINT []
CMD ["/run.sh"]
