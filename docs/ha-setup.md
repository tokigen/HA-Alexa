# Home Assistant setup

## 1. Dedicated HA user for the proxy (Toki mode)

Toki mode calls `POST /api/conversation/process` on your HA instance, so
the proxy needs an authenticated HA identity:

1. In HA: **Settings → People → Add user**. Create a dedicated,
   non-admin user, e.g. "Alexa Bridge".
2. Log in as that user → **Profile → Security → Long-lived access tokens
   → Create token** ("Toki Alexa Bridge proxy").
3. Put the token **only** in the proxy's configuration: the `ha_token`
   add-on option (Option A in deployment.md) or `HA_TOKEN` in the proxy
   host's `.env`. The token is shown once. Never commit it, never paste
   it into chat/issues.

Test it from the proxy host before involving Alexa (replace the URL):

```bash
curl -s -X POST "$HA_BASE_URL/api/conversation/process" \
  -H "Authorization: Bearer $HA_TOKEN" \
  -H 'Content-Type: application/json' \
  -d '{"text":"What time is it?","agent_id":"conversation.toki_voice","conversation_id":"alexa-toki-test","language":"en"}'
```

You should get JSON containing `response.speech.plain.speech`.

If the dedicated user cannot use the conversation agent in your setup,
revisit that user's permissions deliberately rather than reaching for a
full-admin token by reflex — and remember any HA token is effectively
account-level for that user, so keep the proxy host locked down.

## 2. Webhook automations (trigger mode)

Create automations like the examples in `../ha-examples/automations.yaml`
(**Settings → Automations → Create automation**, trigger type **Webhook**):

- `local_only: true` when the proxy calls HA over your LAN (normal case).
- `allowed_methods: [POST]`.
- Webhook IDs: long random strings, treated as secrets. They live in the
  proxy's real `config/webhooks.json` (git-ignored), *not* in git.

Parameter safety: webhook payloads (`trigger.json`) are untrusted input.
Validate and clamp values in the automation (see the lights example)
before using them in service calls.

## 3. Sensitive webhooks

Anyone who can speak near an Echo can trigger a webhook. Do not expose
door unlocks, garage/gate openers, alarm disarm, or similar actions as
single-step voice webhooks without additional confirmation or context
checks inside the automation. Pilot with `test_ping` first.

## How Toki multi-turn works here

The proxy always sends the same `conversation_id` from its config
(default `alexa-toki`). Home Assistant conversation agents keep
per-conversation state (pending confirmations, clarifications, last
entity) keyed by that ID, so a follow-up "yes" on the next invocation
continues the Toki conversation. To reset the state, change the ID in
the proxy config and restart the proxy.
