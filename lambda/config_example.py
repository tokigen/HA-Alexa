"""Example local fallback config for the Alexa-hosted editor.

Copy to ``config.py`` in the Lambda code editor only if you cannot use
Lambda environment variables. ``config.py`` is git-ignored: never commit
real values. Environment variables take precedence when both are set.
"""

PROXY_BASE_URL = "https://bridge.example.com"
BRIDGE_HMAC_SECRET = "replace-with-a-long-random-shared-secret"
