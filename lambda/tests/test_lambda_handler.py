"""Tests for the dependency-free Lambda handler envelope logic."""

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

os.environ.setdefault("PROXY_BASE_URL", "https://proxy.example")
os.environ.setdefault("BRIDGE_HMAC_SECRET", "s" * 32)

import lambda_function  # noqa: E402


def _event(request: dict) -> dict:
    return {
        "version": "1.0",
        "context": {
            "System": {"application": {"applicationId": "amzn1.ask.skill.test"}}
        },
        "request": request,
    }


def _intent_event(intent_name: str, query: str = "") -> dict:
    return _event(
        {
            "type": "IntentRequest",
            "intent": {
                "name": intent_name,
                "slots": {"query": {"name": "query", "value": query}},
            },
        }
    )


def test_launch_request_reprompts():
    result = lambda_function.lambda_handler(_event({"type": "LaunchRequest"}), None)
    assert result["response"]["shouldEndSession"] is False
    assert "reprompt" in result["response"]


def test_session_ended_has_no_speech():
    result = lambda_function.lambda_handler(
        _event({"type": "SessionEndedRequest"}), None
    )
    assert result == {"version": "1.0", "response": {"shouldEndSession": True}}


def test_webhook_intent_speaks_proxy_reply(monkeypatch):
    seen = {}

    def fake_post(url, payload, secret, timeout=20.0):
        seen.update(url=url, payload=payload)
        return {"speech": "Lights webhook triggered."}

    monkeypatch.setattr(lambda_function, "post_json", fake_post)
    result = lambda_function.lambda_handler(
        _intent_event("WebhookIntent", "trigger lights"), None
    )
    assert result["response"]["outputSpeech"]["text"] == (
        "Lights webhook triggered."
    )
    assert seen["payload"] == {"mode": "trigger", "name": "lights"}
    assert seen["url"].endswith("/v1/alexa")


def test_toki_intent_payload(monkeypatch):
    seen = {}

    def fake_post(url, payload, secret, timeout=20.0):
        seen.update(payload)
        return {"speech": "Kitchen lights off."}

    monkeypatch.setattr(lambda_function, "post_json", fake_post)
    result = lambda_function.lambda_handler(
        _intent_event("WebhookIntent", "toki turn off kitchen lights"), None
    )
    assert result["response"]["outputSpeech"]["text"] == "Kitchen lights off."
    assert seen["mode"] == "toki"
    assert seen["text"] == "turn off kitchen lights"


def test_toki_intent_routes_without_prefix(monkeypatch):
    seen = {}

    def fake_post(url, payload, secret, timeout=20.0):
        seen.update(payload)
        return {"speech": "It is 5:18 PM."}

    monkeypatch.setattr(lambda_function, "post_json", fake_post)
    result = lambda_function.lambda_handler(
        _intent_event("TokiIntent", "what time is it"), None
    )
    assert result["response"]["outputSpeech"]["text"] == "It is 5:18 PM."
    assert seen == {"mode": "toki", "text": "what time is it"}


def test_help_and_cancel():
    help_result = lambda_function.lambda_handler(
        _intent_event("AMAZON.HelpIntent"), None
    )
    assert help_result["response"]["shouldEndSession"] is False

    cancel_result = lambda_function.lambda_handler(
        _intent_event("AMAZON.StopIntent"), None
    )
    assert cancel_result["response"]["outputSpeech"]["text"] == "Goodbye."
    assert cancel_result["response"]["shouldEndSession"] is True
