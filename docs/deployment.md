# Deployment

## Topology

```
Echo ──► Alexa service ──► AWS Lambda (skill)
                              │ HTTPS + HMAC signature
                              ▼
                    Public HTTPS endpoint ──► bridge proxy container
                              │                         │ LAN HTTP
                              │                         ▼
                              │                    Home Assistant
                              │                    ├─ /api/webhook/<id>
                              │                    └─ /api/conversation/process (Toki)
```

The proxy container itself should **not** be port-forwarded directly.
Terminate HTTPS in a reverse proxy on the same host (Caddy or nginx),
published on 443, forwarding only `/v1/alexa` and `/healthz` to the
container's loopback port.

## Option A: Home Assistant add-on (single machine)

If your only always-on machine is the HA host itself, run the proxy as
the **Toki Alexa Bridge add-on** from this repository instead of a
separate Docker host:

1. Add this custom repository in the App store:
   `https://github.com/tokigen/HA-Alexa`
2. Install **Toki Alexa Bridge**, fill its options (`hmac_secret`,
   `ha_base_url`, `ha_token`, `webhooks_json` — see `proxy/README.md`),
   and start it.
3. LAN test: `http://homeassistant.local:18080/healthz` → `{"status":"ok"}`.

The add-on makes no Supervisor/Home Assistant API calls of its own; it
talks to HA over your LAN URL with the dedicated user's token. Public
HTTPS access is still required for Lambda (next step) — do not
port-forward the plain add-on port.

## Choosing a host (standalone Docker)

The proxy is a small Python container. Any always-on Linux host with
Docker on your LAN works: mini PC, NAS, VM, or a Raspberry Pi 4/5.
Home Assistant OS does not run arbitrary Docker containers like this,
so do not plan to run it "inside HAOS" unless you use a separate
VM/host. Decide the host before going public; for development, run the
compose stack on any machine that can reach HA.

From the proxy host/container, `HA_BASE_URL` must resolve to HA on the
LAN (IP or `.local` name). Test from the container network:

```bash
docker compose exec bridge python -c \
  "import urllib.request; print(urllib.request.urlopen('$HA_BASE_URL/', timeout=5).status)"
```

## Caddy example

```caddy
bridge.example.com {
    handle /v1/alexa {
        reverse_proxy 127.0.0.1:8080
    }
    handle /healthz {
        reverse_proxy 127.0.0.1:8080
    }
    handle {
        abort
    }
}
```

Caddy obtains/renews the TLS certificate automatically. Forward only
443 from your router to this host. Keep the container bound to
loopback (`127.0.0.1:${PROXY_BIND_PORT:-8080}` in the compose file).

## Configuration files (never commit)

| File | Contents | Where |
|---|---|---|
| `proxy/.env` | HMAC secret, HA URL, HA token | proxy host only |
| `proxy/config/webhooks.json` | webhook names → unguessable HA webhook paths | proxy host only |
| Lambda env / `config.py` | proxy URL + same HMAC secret | AWS only |

Generate secrets with:

```bash
python3 -c "import secrets; print(secrets.token_urlsafe(48))"
```

## Run

```bash
cd proxy
cp .env.example .env        # fill in real values on the host
cp config/webhooks.example.json config/webhooks.json  # fill in real IDs
docker compose up -d --build
curl -s http://127.0.0.1:8080/healthz
```

## Updates and rotation

- Rebuild with `docker compose up -d --build` after pulling changes.
- Rotate the HMAC secret by updating the proxy `.env` and the Lambda
  config, then redeploying the Lambda.
- Rotate the HA token from the dedicated user's profile; update `.env`.
- Change a webhook ID by generating a new one in HA, updating both the
  HA automation and `webhooks.json`.
