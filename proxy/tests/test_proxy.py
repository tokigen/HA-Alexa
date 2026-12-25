"""Tests for the bridge proxy. Upstream HA calls are monkeypatched."""

from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import time
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

import app.main as main

SECRET = "test-secret-that-is-at-least-32-chars"


@pytest.fixture()
def client(tmp_path, monkeypatch):
    config = {
        "webhooks": {
            "lights": {
                "method": "POST",
                "path": "/api/webhook/unguessable_lights_id_123456",
                "speech": "Lights webhook triggered.",
            }
        },
        "toki": {
            "enabled": True,
            "agent_id": "conversation.toki_voice",
            "conversation_id": "alexa-toki-test",
            "timeout_seconds": 5,
        },
    }
    config_path = tmp_path / "webhooks.json"
    config_path.write_text(json.dumps(config), encoding="utf-8")

    monkeypatch.setenv("BRIDGE_HMAC_SECRET", SECRET)
    monkeypatch.setenv("HA_BASE_URL", "http://ha.test:8123")
    monkeypatch.setenv("HA_TOKEN", "test-token")
    monkeypatch.setenv("WEBHOOK_CONFIG_PATH", str(config_path))
    main.get_settings.cache_clear()
    main._seen_nonces.clear()
    yield TestClient(main.app)
    main.get_settings.cache_clear()


def signed_headers(body: bytes, secret: str = SECRET, nonce: str | None = None):
    ts = str(int(time.time()))
    nonce = nonce or secrets.token_hex(16)
    signature = hmac.new(
        secret.encode(), f"{ts}.{nonce}.".encode() + body, hashlib.sha256
    ).hexdigest()
    return {
        "Content-Type": "application/json",
        "X-Bridge-Timestamp": ts,
        "X-Bridge-Nonce": nonce,
        "X-Bridge-Signature": signature,
    }


def post(client, payload: dict, headers: dict | None = None):
    body = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode()
    return client.post(
        "/v1/alexa", content=body, headers=headers or signed_headers(body)
    )


def test_healthz(client):
    response = client.get("/healthz")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_unsigned_request_rejected(client):
    response = client.post(
        "/v1/alexa", content=b'{"mode":"trigger","name":"lights"}'
    )
    assert response.status_code == 401


def test_bad_signature_rejected(client):
    body = json.dumps({"mode": "trigger", "name": "lights"}).encode()
    response = client.post(
        "/v1/alexa",
        content=body,
        headers=signed_headers(body, secret="wrong-secret-wrong-secret-123456"),
    )
    assert response.status_code == 401


def test_replayed_nonce_rejected(client):
    body = json.dumps(
        {"mode": "trigger", "name": "lights"}, separators=(",", ":"), sort_keys=True
    ).encode()
    headers = signed_headers(body, nonce="fixednonce123456")
    first = client.post("/v1/alexa", content=body, headers=headers)
    second = client.post("/v1/alexa", content=body, headers=headers)
    assert first.status_code == 200
    assert second.status_code == 401


def test_trigger_known_webhook(client, monkeypatch):
    calls = {}

    async def fake_call(settings, method, path, params):
        calls.update(method=method, path=path, params=params)
        return SimpleNamespace(status_code=200)

    monkeypatch.setattr(main, "call_ha_webhook", fake_call)
    response = post(
        client, {"mode": "trigger", "name": "lights", "params": {"brightness": "150"}}
    )
    assert response.status_code == 200
    assert response.json()["speech"] == "Lights webhook triggered."
    assert calls["method"] == "POST"
    assert calls["path"].startswith("/api/webhook/")
    assert calls["params"] == {"brightness": "150"}


def test_trigger_unknown_webhook(client):
    response = post(client, {"mode": "trigger", "name": "nope"})
    assert response.status_code == 200
    assert response.json()["ok"] is False


def test_toki_returns_speech(client, monkeypatch):
    async def fake_toki(settings, text, agent_id, conversation_id, timeout):
        assert text == "turn off the kitchen lights"
        assert agent_id == "conversation.toki_voice"
        return {
            "response": {
                "speech": {"plain": {"speech": "Kitchen lights off."}}
            }
        }

    monkeypatch.setattr(main, "call_toki", fake_toki)
    response = post(
        client, {"mode": "toki", "text": "turn off the kitchen lights"}
    )
    assert response.status_code == 200
    assert response.json()["speech"] == "Kitchen lights off."


def test_toki_empty_speech_becomes_done(client, monkeypatch):
    async def fake_toki(settings, text, agent_id, conversation_id, timeout):
        return {"response": {"speech": {"plain": {"speech": ""}}}}

    monkeypatch.setattr(main, "call_toki", fake_toki)
    response = post(client, {"mode": "toki", "text": "turn on the entry light"})
    assert response.status_code == 200
    assert response.json()["speech"] == "Done."
