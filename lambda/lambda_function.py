"""AWS Lambda entry point for the Toki Alexa Bridge skill (self-hosted).

Deliberately dependency-free: the handler parses the Alexa request
envelope directly with the Python standard library, so the deployment
package is just this file plus ``bridge_client.py`` — no ASK SDK to
vendor. Skill-ID verification is done by the Lambda trigger (see
docs/alexa-skill-setup.md); an env-var check is kept as defence in depth.

Configuration (Lambda environment variables preferred):
    PROXY_BASE_URL          e.g. https://bridge.example.com
    BRIDGE_HMAC_SECRET      shared secret also configured on the proxy
    BRIDGE_TIMEOUT_SECONDS  optional, default 20, capped at 25
    ALEXA_SKILL_ID          optional; if set, requests must match it

A git-ignored ``config.py`` with PROXY_BASE_URL / BRIDGE_HMAC_SECRET /
ALEXA_SKILL_ID is honoured as a fallback. Never commit a real config.py.
"""

from __future__ import annotations

import logging
import os

from bridge_client import BridgeError, ParsedCommand, parse_command, post_json

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

try:  # Optional local fallback; see config_example.py. Do not commit secrets.
    import config as _local_config

    _LOCAL_PROXY_BASE_URL = getattr(_local_config, "PROXY_BASE_URL", "")
    _LOCAL_HMAC_SECRET = getattr(_local_config, "BRIDGE_HMAC_SECRET", "")
    _LOCAL_SKILL_ID = getattr(_local_config, "ALEXA_SKILL_ID", "")
except Exception:  # noqa: BLE001 - fall back to environment only
    _LOCAL_PROXY_BASE_URL = ""
    _LOCAL_HMAC_SECRET = ""
    _LOCAL_SKILL_ID = ""

PROXY_BASE_URL = (os.getenv("PROXY_BASE_URL") or _LOCAL_PROXY_BASE_URL or "").rstrip("/")
BRIDGE_HMAC_SECRET = os.getenv("BRIDGE_HMAC_SECRET") or _LOCAL_HMAC_SECRET or ""
ALEXA_SKILL_ID = os.getenv("ALEXA_SKILL_ID") or _LOCAL_SKILL_ID or ""


def _timeout_seconds() -> float:
    try:
        value = float(os.getenv("BRIDGE_TIMEOUT_SECONDS", "20"))
    except ValueError:
        value = 20.0
    return min(max(value, 1.0), 25.0)


def _response(text: str, reprompt: str | None = None) -> dict:
    response: dict = {
        "outputSpeech": {"type": "PlainText", "text": text},
        "shouldEndSession": reprompt is None,
    }
    if reprompt:
        response["reprompt"] = {
            "outputSpeech": {"type": "PlainText", "text": reprompt}
        }
    return {"version": "1.0", "response": response}


def _skill_id_matches(event: dict) -> bool:
    if not ALEXA_SKILL_ID:
        return True
    context = event.get("context") or {}
    system = context.get("System") or {}
    application = system.get("application") or {}
    return application.get("applicationId") == ALEXA_SKILL_ID


def _handle_webhook_query(query: str, force_toki: bool = False) -> dict:
    if not PROXY_BASE_URL or not BRIDGE_HMAC_SECRET:
        logger.error("Bridge is not configured (missing proxy URL or HMAC secret)")
        return _response(
            "The bridge is not configured yet. Please check the skill settings."
        )

    # TokiIntent utterances ("toki {query}") have the literal "toki"
    # consumed by Alexa, so routing must come from the intent name.
    parsed = (
        ParsedCommand(mode="toki", text=query.strip())
        if force_toki
        else parse_command(query)
    )

    if parsed.mode == "toki":
        if not parsed.text:
            return _response(
                "What should Toki do?",
                reprompt="For example: toki turn off the kitchen lights.",
            )
        payload: dict = {"mode": "toki", "text": parsed.text}
    else:
        if not parsed.name:
            return _response(
                "I did not catch a webhook name.",
                reprompt="For example: trigger turn on lights.",
            )
        payload = {"mode": "trigger", "name": parsed.name}
        if parsed.params:
            payload["params"] = parsed.params

    try:
        result = post_json(
            f"{PROXY_BASE_URL}/v1/alexa",
            payload,
            BRIDGE_HMAC_SECRET,
            timeout=_timeout_seconds(),
        )
    except BridgeError as err:
        logger.warning(
            "Bridge call failed mode=%s status=%s", parsed.mode, err.status
        )
        return _response(
            "I could not reach Home Assistant through the bridge. "
            "Please try again in a moment."
        )

    speech = str(result.get("speech") or "").strip()
    return _response(speech or "Done.")


def lambda_handler(event: dict, context: object = None) -> dict:  # noqa: ARG001
    """Lambda entry point. Context is unused (signature kept for AWS)."""
    if not _skill_id_matches(event):
        logger.warning("Rejected request with mismatched skill ID")
        return _response("Sorry, I cannot process that request.")

    request = event.get("request") or {}
    request_type = request.get("type")

    if request_type == "SessionEndedRequest":
        return {"version": "1.0", "response": {"shouldEndSession": True}}

    if request_type == "LaunchRequest":
        return _response(
            "Home Assistant bridge ready. "
            "Ask me to trigger a named webhook, or say toki followed by "
            "what you want Toki to do.",
            reprompt="What would you like me to do?",
        )

    if request_type != "IntentRequest":
        return _response("Sorry, I did not understand that.")

    intent = request.get("intent") or {}
    intent_name = intent.get("name") or ""

    if intent_name in {"WebHookIntent", "WebhookIntent", "TokiIntent"}:
        slots = intent.get("slots") or {}
        query = ""
        slot = slots.get("query") or {}
        query = str(slot.get("value") or "")
        if not query:
            for candidate in slots.values():
                if candidate and candidate.get("value"):
                    query = str(candidate["value"])
                    break
        return _handle_webhook_query(
            query, force_toki=intent_name == "TokiIntent"
        )

    if intent_name == "AMAZON.HelpIntent":
        return _response(
            "You can say trigger followed by a webhook name, "
            "or say toki followed by a household request.",
            reprompt="What would you like me to do?",
        )

    if intent_name in {"AMAZON.CancelIntent", "AMAZON.StopIntent"}:
        return _response("Goodbye.")

    return _response(
        "Sorry, I did not understand that.",
        reprompt="Try trigger followed by a webhook name.",
    )
