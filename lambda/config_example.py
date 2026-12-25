"""Example local fallback config for the Lambda function.

Prefer Lambda environment variables (Configuration > Environment
variables). This fallback exists only for unpackaged manual testing.
``config.py`` is git-ignored: never commit real values, and do not
include it in the deployment zip.
"""

PROXY_BASE_URL = "https://bridge.example.com"
BRIDGE_HMAC_SECRET = "replace-with-a-long-random-shared-secret"
ALEXA_SKILL_ID = "amzn1.ask.skill.replace-with-your-skill-id"
