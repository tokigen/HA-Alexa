# Toki Alexa Bridge (Home Assistant add-on)

Runs the bridge proxy on the same machine as Home Assistant. AWS Lambda
calls it over HTTPS (you still need a public HTTPS endpoint in front of
it); it forwards allow-listed webhooks and Toki conversation requests
to Home Assistant locally.

## Install

1. **Settings → Apps → Install app** (App store). Use the store menu to
   add this custom repository:
   `https://github.com/tokigen/HA-Alexa`
2. Refresh (**Check for updates**), then install **Toki Alexa Bridge**.
3. Open its **Configuration** tab, fill in the options below, **Save**, then **Start**.
4. Test from your LAN browser: `http://homeassistant.local:18080/healthz`
   should return `{"status":"ok"}`.

## Options

| Option | What to put |
|---|---|
| `hmac_secret` | Long random secret (≥32 chars), shared with the Alexa Lambda config. Generate one locally, e.g. PowerShell: `[guid]::NewGuid().ToString('N') + [guid]::NewGuid().ToString('N')` |
| `ha_base_url` | How the add-on reaches HA on your LAN, e.g. `http://192.168.1.50:8123` |
| `ha_token` | Long-lived token of the dedicated "Alexa Bridge" HA user (Toki mode). Leave empty to disable Toki. Treat as a password. |
| `webhooks_json` | The full proxy config as one JSON string (see below). Real webhook IDs are secrets — never commit them. |

Example `webhooks_json` (replace the IDs, keep the shape):

```json
{"webhooks":{"test_ping":{"method":"POST","path":"/api/webhook/REPLACE_WITH_UNGUESSABLE_ID","speech":"Test webhook triggered."}},"toki":{"enabled":true,"agent_id":"conversation.toki_voice","conversation_id":"alexa-toki","timeout_seconds":20}}
```

## Public access

Do **not** port-forward `18080` plain HTTP to the internet. Lambda must
reach the proxy over HTTPS: put a reverse proxy with a valid
certificate in front of `127.0.0.1:18080` on the HA host (or an
equivalent tunnel such as Tailscale Funnel to that port). See
`../docs/deployment.md`.

## Standalone Docker

The same folder also runs as a plain Docker service
(`docker compose up -d --build`) using environment variables instead of
add-on options. See `../docs/deployment.md`.
