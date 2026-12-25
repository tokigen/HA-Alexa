# Toki Alexa Bridge

Use your Echo devices with Home Assistant **without** a Home Assistant
Cloud/Link subscription — and optionally route free-form speech through
[Toki](https://www.home-assistant.io/integrations/conversation/) (or any
HA conversation agent) instead of only canned webhook triggers.

This is an independent implementation of the "Alexa custom skill →
self-hosted proxy → Home Assistant" pattern. It exists because the
alternatives each give something up: HA Link costs a subscription,
the manual Smart Home Skill exposes entities but can't run arbitrary
automations or conversation agents, and Emulated Hue is local-only and
limited to simple devices.

## What it does

Say to any Echo:

- **Named webhook:** *"Alexa, ask hass webhook to trigger turn on lights"*
  (parameters supported: `...trigger lights with brightness 150`)
- **Toki:** *"Alexa, ask hass webhook to toki turn off the kitchen lights"*
  — the phrase is sent to HA `conversation.process`, and Toki's actual
  spoken reply is returned to Alexa.

Alexa Routines can remap short phrases to either form.

## Architecture

```
Echo → Alexa → Lambda skill ──HTTPS+HMAC──► bridge proxy ──► HA webhooks
                                                  └──────► HA conversation (Toki)
```

- `lambda/` — self-hosted AWS Lambda skill (pure Python stdlib, no
  dependencies to vendor). Parses the utterance, signs the request
  with a shared HMAC secret.
- `proxy/` — small Python/FastAPI container:
  - Verifies HMAC-SHA256 signature, timestamp window, and nonce replay
  - **Trigger mode:** forwards only allow-listed webhook names to
    validated `/api/webhook/<id>` paths on HA
  - **Toki mode:** calls `/api/conversation/process`, returns the
    agent's real `response.speech.plain.speech`
- `ha-examples/` — example webhook automations.
- `docs/` — HA setup, Alexa skill setup, deployment/security guidance.

## Security model (read this part)

- **HTTPS is mandatory** for the public endpoint (terminate it in
  Caddy/nginx in front of the container; the container binds loopback).
- Lambda↔proxy requests are **HMAC-signed** with a timestamp + nonce;
  replayed or stale requests are rejected. No passwords in code.
- Webhook names are an **allow-list**; real webhook IDs are unguessable
  random strings treated as secrets and kept out of git.
- The proxy uses a **dedicated HA user** token, stored only in the
  proxy host's `.env`. Payload text is never logged.
- Anyone who can speak to an Echo can trigger webhooks — don't expose
  locks/gates/alarm actions as single-step voice triggers without
  confirmation checks in the automation.

## Quick start

1. **HA side:** create the dedicated user/token and a test webhook
   automation — see [docs/ha-setup.md](docs/ha-setup.md).
2. **Proxy:** either install the **Home Assistant add-on** from this
   repo on your HA machine (no extra hardware; see `proxy/README.md`
   and Option A in [docs/deployment.md](docs/deployment.md)), or run
   the standalone Docker service on an always-on LAN host using
   `proxy/.env.example` + `proxy/config/webhooks.example.json`. See
   [docs/deployment.md](docs/deployment.md) for HTTPS exposure.
3. **Alexa:** create the private custom skill and deploy `lambda/` —
   see [docs/alexa-skill-setup.md](docs/alexa-skill-setup.md).
4. Test: `trigger test ping`, then `toki what time is it`.

## Limitations

- No Alexa device discovery (by design — this drives automations and a
  conversation agent, not entity control).
- Alexa expects prompt replies; Toki's slower LLM-fallback path can
  time out at the Alexa layer.
- Parameter values are single tokens unless quoted in your routine text.
- The proxy host must reach HA on your LAN and be reachable from AWS
  over HTTPS.

## Development

```bash
# Proxy tests (upstream HA calls are mocked)
cd proxy && pip install -r requirements-dev.txt
python -m pytest tests -q

# Lambda parsing/signing tests (stdlib only)
python -m pytest lambda/tests -q
```

## License

MIT. See [LICENSE](LICENSE). Secrets, real webhook IDs, and tokens must
never be committed — only `*.example.*` placeholders belong in git.
