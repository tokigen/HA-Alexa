"""Alexa-hosted Lambda entry point for the Toki Alexa Bridge skill.

Configuration (environment variables preferred):
    PROXY_BASE_URL          e.g. https://bridge.example.com
    BRIDGE_HMAC_SECRET      shared secret also configured on the proxy
    BRIDGE_TIMEOUT_SECONDS  optional, default 20, capped at 25

For convenience in the Alexa-hosted editor, a git-ignored ``config.py``
with ``PROXY_BASE_URL`` and ``BRIDGE_HMAC_SECRET`` is also honoured as a
fallback. Never commit a real config.py.
"""

from __future__ import annotations

import logging
import os

from ask_sdk_core.dispatch_components import AbstractRequestHandler
from ask_sdk_core.skill_builder import SkillBuilder
from ask_sdk_core.utils import is_intent_name, is_request_type

from bridge_client import BridgeError, parse_command, post_json

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

try:  # Optional local fallback; see config_example.py. Do not commit secrets.
    import config as _local_config

    _LOCAL_PROXY_BASE_URL = getattr(_local_config, "PROXY_BASE_URL", "")
    _LOCAL_HMAC_SECRET = getattr(_local_config, "BRIDGE_HMAC_SECRET", "")
except Exception:  # noqa: BLE001 - fall back to environment only
    _LOCAL_PROXY_BASE_URL = ""
    _LOCAL_HMAC_SECRET = ""

PROXY_BASE_URL = (os.getenv("PROXY_BASE_URL") or _LOCAL_PROXY_BASE_URL or "").rstrip("/")
BRIDGE_HMAC_SECRET = os.getenv("BRIDGE_HMAC_SECRET") or _LOCAL_HMAC_SECRET or ""


def _timeout_seconds() -> float:
    try:
        value = float(os.getenv("BRIDGE_TIMEOUT_SECONDS", "20"))
    except ValueError:
        value = 20.0
    return min(max(value, 1.0), 25.0)


def _speak(handler_input, text: str, reprompt: str | None = None):
    builder = handler_input.response_builder
    builder.speak(text)
    if reprompt:
        builder.ask(reprompt)
    return builder.response


class LaunchRequestHandler(AbstractRequestHandler):
    """Skill opened with no command."""

    def can_handle(self, handler_input):
        return is_request_type("LaunchRequest")(handler_input)

    def handle(self, handler_input):
        speech = (
            "Home Assistant bridge ready. "
            "Ask me to trigger a named webhook, or say toki followed by "
            "what you want Toki to do."
        )
        return _speak(
            handler_input, speech, reprompt="What would you like me to do?"
        )


class WebhookIntentHandler(AbstractRequestHandler):
    """Handles trigger and Toki utterances captured by the query slot."""

    def can_handle(self, handler_input):
        return is_intent_name("WebhookIntent")(handler_input)

    def handle(self, handler_input):
        query = ""
        slots = handler_input.request_envelope.request.intent.slots or {}
        slot = slots.get("query")
        if slot is not None:
            query = slot.value or ""

        if not PROXY_BASE_URL or not BRIDGE_HMAC_SECRET:
            logger.error("Bridge is not configured (missing proxy URL or HMAC secret)")
            return _speak(
                handler_input,
                "The bridge is not configured yet. Please check the skill settings.",
            )

        parsed = parse_command(query)

        if parsed.mode == "toki":
            if not parsed.text:
                return _speak(
                    handler_input,
                    "What should Toki do?",
                    reprompt="For example: toki turn off the kitchen lights.",
                )
            payload = {"mode": "toki", "text": parsed.text}
        else:
            if not parsed.name:
                return _speak(
                    handler_input,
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
            return _speak(
                handler_input,
                "I could not reach Home Assistant through the bridge. "
                "Please try again in a moment.",
            )

        speech = str(result.get("speech") or "").strip()
        return _speak(handler_input, speech or "Done.")


class HelpIntentHandler(AbstractRequestHandler):
    def can_handle(self, handler_input):
        return is_intent_name("AMAZON.HelpIntent")(handler_input)

    def handle(self, handler_input):
        speech = (
            "You can say trigger followed by a webhook name, "
            "or say toki followed by a household request."
        )
        return _speak(
            handler_input, speech, reprompt="What would you like me to do?"
        )


class CancelOrStopIntentHandler(AbstractRequestHandler):
    def can_handle(self, handler_input):
        return is_intent_name("AMAZON.CancelIntent")(
            handler_input
        ) or is_intent_name("AMAZON.StopIntent")(handler_input)

    def handle(self, handler_input):
        return _speak(handler_input, "Goodbye.")


class FallbackIntentHandler(AbstractRequestHandler):
    def can_handle(self, handler_input):
        return is_intent_name("AMAZON.FallbackIntent")(handler_input)

    def handle(self, handler_input):
        return _speak(
            handler_input,
            "Sorry, I did not understand that.",
            reprompt="Try trigger followed by a webhook name.",
        )


class SessionEndedRequestHandler(AbstractRequestHandler):
    def can_handle(self, handler_input):
        return is_request_type("SessionEndedRequest")(handler_input)

    def handle(self, handler_input):
        return handler_input.response_builder.response


class CatchAllExceptionHandler(AbstractRequestHandler):
    def can_handle(self, handler_input, exception):
        return True

    def handle(self, handler_input, exception):
        logger.exception("Unhandled skill error")
        return _speak(
            handler_input, "Sorry, I had trouble doing what you asked. Please try again."
        )


sb = SkillBuilder()
sb.add_request_handler(LaunchRequestHandler())
sb.add_request_handler(WebhookIntentHandler())
sb.add_request_handler(HelpIntentHandler())
sb.add_request_handler(CancelOrStopIntentHandler())
sb.add_request_handler(FallbackIntentHandler())
sb.add_request_handler(SessionEndedRequestHandler())
sb.add_exception_handler(CatchAllExceptionHandler())

lambda_handler = sb.lambda_handler()
