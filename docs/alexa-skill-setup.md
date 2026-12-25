# Alexa skill setup (Developer Console + AWS Lambda)

You create a **private custom skill** (not published) with a
**self-hosted AWS Lambda** backend from `../lambda/`.

> Amazon ended creation of *Alexa-hosted* skills on December 8, 2026,
> so the Developer Console code editor no longer applies to new skills.
> Self-hosted Lambda is the supported path and needs no third-party
> dependencies: the handler uses only the Python standard library.

## Create the skill

1. Sign in at <https://developer.amazon.com/alexa/console/ask> with the
   same Amazon account your Echo devices use.
2. **Create Skill** → name it e.g. `HA Webhook`, locale English (US).
3. Experience: **Other** → model: **Custom** → hosting: **Provision
   your own** backend resources → **Start from scratch** (no template).
4. Note your **Skill ID** (skills list → ⋮ menu → Copy Skill ID). You
   need it for the Lambda trigger and env var below. Never share it
   publicly, but it is safe to enter into AWS consoles.

## Interaction model

1. **Invocation name:** e.g. `hass webhook` or `hass assistant`
   (whatever you choose is the spoken skill name thereafter).
2. Add a custom intent named `WebhookIntent` with slot `query`
   (type **AMAZON.SearchQuery**) and utterances:

   ```
   trigger {query}
   run {query}
   execute {query}
   ```

3. Add a second custom intent named `TokiIntent` with slot `query`
   (type **AMAZON.SearchQuery**) and utterances:

   ```
   toki {query}
   ask toki to {query}
   ```

   Routing is by intent because Alexa consumes the literal `toki`
   from the utterance — the Lambda only receives the slot value.
   Do not duplicate utterances across the two intents.
4. Add sample utterances **one at a time** (type, press Enter/+;
   pasting them as one block fails validation).
5. **Save Model**, then **Build Skill**. Order does not matter.

Spoken forms (after the invocation name):

- `trigger turn on lights` / `trigger lights with brightness 150`
- `toki turn off the kitchen lights`
- `ask toki to lock the front door`

## Create the Lambda function (your AWS account)

1. If you don't have an AWS account yet, create one at
   <https://aws.amazon.com/> (separate from the Developer Console
   sign-in; Amazon may ask for payment verification for AWS). Lambda
   usage here is far below the monthly free tier (1M requests).
2. AWS Console → **Lambda**. Region: **US East (N. Virginia)**
   (`us-east-1`) for English (US) skills.
3. **Create function → Author from scratch**:
   - Function name: `toki-alexa-bridge`
   - Runtime: **Python 3.12**
   - Architecture: **x86_64**
   - Execution role: create/select the suggested basic role
     (Lambda needs no other AWS permissions for this skill)
4. **Create function**.

### Add the code (two files, no dependencies)

Option A — inline editor: in the **Code** tab, replace
`lambda_function.py` with `../lambda/lambda_function.py`, then create a
second file `bridge_client.py` with `../lambda/bridge_client.py`.
Click **Deploy**.

Option B — zip upload: zip **only those two files at the zip root**
(Windows PowerShell from the repo clone:

```powershell
Compress-Archive -Path lambda\lambda_function.py,lambda\bridge_client.py -DestinationPath bridge.zip
```

then Lambda **Code → Upload from → .zip file**).

Handler stays `lambda_function.lambda_handler`.

### Environment variables

Lambda → your function → **Configuration → Environment variables → Edit**:

| Key | Value |
|---|---|
| `PROXY_BASE_URL` | Public HTTPS base URL of your proxy (set in the deployment step) |
| `BRIDGE_HMAC_SECRET` | Same secret as the proxy/add-on |
| `BRIDGE_TIMEOUT_SECONDS` | `20` |
| `ALEXA_SKILL_ID` | Your skill ID from the Developer Console |

### Allow Alexa to invoke it (trigger + Skill ID verification)

1. On the Lambda function page, **Designer → Add trigger → Alexa Skills Kit**.
2. **Enable Skill ID verification**, enter your Skill ID, **Add**, then **Save**.

### Connect the skill to Lambda

1. Copy the function **ARN** (top-right of the Lambda page).
2. Developer Console → your skill → **Build → Endpoint**:
   **AWS Lambda ARN**, paste the ARN in **Default Region**.
3. **Save Model / Build Skill**.

## Test

End-to-end tests need the proxy reachable over public HTTPS first
(see deployment.md). Then in the **Test** tab set the skill to
**Development** and try:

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
