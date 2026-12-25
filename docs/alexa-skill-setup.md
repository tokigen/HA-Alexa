# Alexa skill setup (Developer Console)

You create a **private custom skill** (not published). Its backend is
the Lambda in `../lambda/`. Proxy secrets are supplied via Lambda
environment variables when possible, or the git-ignored `config.py`
fallback described below.

## Create the skill

1. Sign in at <https://developer.amazon.com/alexa/console/ask> with the
   same Amazon account your Echo devices use.
2. **Create Skill** → name it e.g. `HA Webhook`, locale English (US).
3. Experience: **Other** → model: **Custom** → hosting: **Alexa-Hosted
   (Python)** → a region → **Start from scratch**.

## Interaction model

1. **Invocation name:** `hass webhook`
2. Add a custom intent named `WebhookIntent` with slot `query`
   (type **AMAZON.SearchQuery**) and these sample utterances:

   ```
   trigger {query}
   run {query}
   execute {query}
   toki {query}
   ask toki to {query}
   {query}
   ```

3. **Build Model**, then **Build Skill**.

Spoken forms (after the invocation name):

- `trigger turn on lights` / `trigger lights with brightness 150`
- `toki turn off the kitchen lights`
- `ask toki to lock the front door`

## Backend code

1. **Code** tab: replace `lambda_function.py` with `../lambda/lambda_function.py`.
2. Add a second file `bridge_client.py` with the contents of
   `../lambda/bridge_client.py`.
3. `requirements.txt`: `ask-sdk-core` and `ask-sdk-model` (see
   `../lambda/requirements.txt`).
4. Configuration — prefer Lambda environment variables if your console
   flow exposes them:

   ```
   PROXY_BASE_URL=https://<your-bridge-domain>
   BRIDGE_HMAC_SECRET=<same secret as the proxy .env>
   BRIDGE_TIMEOUT_SECONDS=20
   ```

   Fallback for the Alexa-hosted editor: create `config.py` from
   `../lambda/config_example.py` with the same values. `config.py` is
   git-ignored in this repo — never commit real secrets.
5. **Deploy**.

## Test

In the **Test** tab set the skill to **Development** and try:

- `trigger test ping`
- `toki what time is it`

## Optional: Alexa Routines

To shorten phrases, create a Routine in the Alexa app:
**When: Voice** `open the gates` → **Customised** action
`ask hass webhook to trigger open gates`. Native entity-style commands
stay unavailable — this skill deliberately has no device discovery.

## Timing limitation

Alexa expects skill responses promptly (single-digit seconds). Toki's
deterministic paths are fast; the constrained LLM fallback can be
slower and may time out at the Alexa layer even though the proxy allows
20s. Treat timeouts on unusual phrasing as a known limitation, not a
proxy failure.
