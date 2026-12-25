FROM ghcr.io/home-assistant/base-python:3.14-alpine3.24

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

COPY requirements.txt .
RUN python3 -m pip install --no-cache-dir -r requirements.txt

COPY app ./app
COPY run.sh /run.sh

RUN mkdir -p /app/config \
    && chmod a+x /run.sh

EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 \
    CMD python3 -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/healthz', timeout=3)"

# Use the HA base image's S6 entrypoint (/init) as-is: it creates
# /run/s6/container_environment, which run.sh's with-contenv shebang
# needs. The add-on sets init: false so Docker does not add its own
# init in front of S6.
CMD ["/run.sh"]
