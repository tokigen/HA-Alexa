"""Toki Alexa Bridge proxy.

Receives HMAC-signed requests from the Alexa Lambda skill and either:
  * forwards a named, allow-listed webhook call to Home Assistant, or
  * passes free text to a Home Assistant conversation agent (Toki) via
    ``conversation.process`` and returns the agent's spoken reply.

Security model:
  * HTTPS must be terminated in front of this service (see docs/deployment.md);
    this app speaks plain HTTP inside its container/LAN segment only.
  * Every /v1/alexa request must carry a fresh HMAC-SHA256 signature over
    ``"<timestamp>.<nonce>." + body`` using a shared secret. Timestamps
    outside a small window and replayed nonces are rejected.
  * Only webhook names in the mounted allow-list config can be triggered,
    and only to validated ``/api/webhook/<id>`` paths.
  * Secrets come from the environment only. Payload text is never logged.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import os
import re
import time
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

logger = logging.getLogger("toki_alexa_bridge")

MAX_BODY_BYTES = 16_384
MAX_TEXT_CHARS = 500
MAX_PARAMS = 20

_WEBHOOK_PATH_RE = re.compile(r"^/api/webhook/[A-Za-z0-9_-]{8,128}$")
_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")
_AGENT_RE = re.compile(r"^conversation\.[a-z0-9_]+$")
_CONVERSATION_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_NONCE_RE = re.compile(r"^[A-Za-z0-9_-]{8,128}$")
_PARAM_KEY_RE = re.compile(r"^[a-z][a-z0-9_-]{0,31}$")


class UpstreamError(RuntimeError):
    def __init__(self, message: str, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


@dataclass(frozen=True)
class Settings:
    hmac_secret: str
    ha_base_url: str
    ha_token: str
    config_path: str
    max_skew_seconds: int = 300


@dataclass(frozen=True)
class WebhookEntry:
    method: str
    path: str
    speech: str


@dataclass(frozen=True)
class TokiConfig:
    enabled: bool = False
    agent_id: str = "conversation.toki_voice"
    conversation_id: str = "alexa-toki"
    timeout_seconds: float = 20.0


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    secret = os.getenv("BRIDGE_HMAC_SECRET", "")
    if len(secret) < 32:
        raise RuntimeError(
            "BRIDGE_HMAC_SECRET must be set to at least 32 characters"
        )
    ha_base_url = os.getenv("HA_BASE_URL", "").rstrip("/")
    if not ha_base_url.startswith(("http://", "https://")):
        raise RuntimeError("HA_BASE_URL must be an http(s) URL")
    return Settings(
        hmac_secret=secret,
        ha_base_url=ha_base_url,
        ha_token=os.getenv("HA_TOKEN", ""),
        config_path=os.getenv("WEBHOOK_CONFIG_PATH", "config/webhooks.json"),
    )


def load_bridge_config(path: str) -> tuple[dict[str, WebhookEntry], TokiConfig]:
    """Load and validate the allow-list config. Raises on any problem."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("config root must be a JSON object")

    raw_webhooks = data.get("webhooks", {})
    if not isinstance(raw_webhooks, dict):
        raise ValueError("config 'webhooks' must be an object")

    webhooks: dict[str, WebhookEntry] = {}
    for name, entry in raw_webhooks.items():
        if not _NAME_RE.match(name):
            raise ValueError(f"invalid webhook name in config: {name!r}")
        if not isinstance(entry, dict):
            raise ValueError(f"webhook {name!r} must be an object")
        method = str(entry.get("method", "POST")).upper()
        if method not in {"GET", "POST"}:
            raise ValueError(f"webhook {name!r} has unsupported method {method!r}")
        hook_path = str(entry.get("path", ""))
        if not _WEBHOOK_PATH_RE.match(hook_path):
            raise ValueError(f"webhook {name!r} has an invalid path")
        speech = str(entry.get("speech", ""))
        if len(speech) > 500:
            raise ValueError(f"webhook {name!r} speech is too long")
        webhooks[name] = WebhookEntry(method=method, path=hook_path, speech=speech)

    raw_toki = data.get("toki", {})
    if not isinstance(raw_toki, dict):
        raise ValueError("config 'toki' must be an object")
    agent_id = str(raw_toki.get("agent_id", "conversation.toki_voice"))
    if not _AGENT_RE.match(agent_id):
        raise ValueError("toki.agent_id is invalid")
    conversation_id = str(raw_toki.get("conversation_id", "alexa-toki"))
    if not _CONVERSATION_ID_RE.match(conversation_id):
        raise ValueError("toki.conversation_id is invalid")
    try:
        timeout = float(raw_toki.get("timeout_seconds", 20))
    except (TypeError, ValueError) as err:
        raise ValueError("toki.timeout_seconds must be a number") from err
    timeout = min(max(timeout, 1.0), 60.0)

    return webhooks, TokiConfig(
        enabled=bool(raw_toki.get("enabled", False)),
        agent_id=agent_id,
        conversation_id=conversation_id,
        timeout_seconds=timeout,
    )


# --- Replay protection -------------------------------------------------
_seen_nonces: dict[str, float] = {}


def _verify_signature(
    settings: Settings, headers: httpx.Headers | object, body: bytes
) -> bool:
    timestamp_raw = str(headers.get("x-bridge-timestamp", "")).strip()  # type: ignore[attr-defined]
    nonce = str(headers.get("x-bridge-nonce", "")).strip()  # type: ignore[attr-defined]
    signature = str(headers.get("x-bridge-signature", "")).strip().lower()  # type: ignore[attr-defined]
    if not _NONCE_RE.match(nonce) or not timestamp_raw or not signature:
        return False
    try:
        timestamp = int(timestamp_raw)
    except ValueError:
        return False

    now = time.time()
    if abs(now - timestamp) > settings.max_skew_seconds:
        return False

    expected = hmac.new(
        settings.hmac_secret.encode(),
        f"{timestamp_raw}.{nonce}.".encode() + body,
        hashlib.sha256,
    ).hexdigest()
    if not hmac.compare_digest(expected, signature):
        return False

    # Prune expired nonces, then reject replays within the window.
    expired = [n for n, exp in _seen_nonces.items() if exp <= now]
    for old in expired:
        del _seen_nonces[old]
    if nonce in _seen_nonces:
        return False
    _seen_nonces[nonce] = now + settings.max_skew_seconds
    return True


# --- Home Assistant upstream calls --------------------------------------
async def call_ha_webhook(
    settings: Settings, method: str, path: str, params: dict | None
) -> httpx.Response:
    async with httpx.AsyncClient(
        base_url=settings.ha_base_url, timeout=10.0
    ) as client:
        if method == "GET":
            return await client.get(path)
        return await client.post(path, json=params or {})


async def call_toki(
    settings: Settings,
    text: str,
    agent_id: str,
    conversation_id: str,
    timeout: float,
) -> dict:
    if not settings.ha_token:
        raise UpstreamError("HA_TOKEN is not configured")
    payload = {
        "text": text,
        "agent_id": agent_id,
        "conversation_id": conversation_id,
        "language": "en",
    }
    headers = {
        "Authorization": f"Bearer {settings.ha_token}",
        "Content-Type": "application/json",
    }
    async with httpx.AsyncClient(
        base_url=settings.ha_base_url, timeout=timeout
    ) as client:
        response = await client.post(
            "/api/conversation/process", json=payload, headers=headers
        )
    if response.status_code >= 400:
        raise UpstreamError(
            f"conversation.process returned HTTP {response.status_code}",
            status=response.status_code,
        )
    data = response.json()
    if not isinstance(data, dict):
        raise UpstreamError("conversation.process returned an unexpected shape")
    return data


def _speech_from_conversation(data: dict) -> str:
    response = data.get("response") or {}
    speech_obj = response.get("speech") or {}
    plain = speech_obj.get("plain") or {}
    return str(plain.get("speech") or "").strip()


# --- HTTP app -------------------------------------------------------------
app = FastAPI(
    title="Toki Alexa Bridge",
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Cache-Control"] = "no-store"
    response.headers["Referrer-Policy"] = "no-referrer"
    return response


def _reply(speech: str, status: int = 200, ok: bool = True) -> JSONResponse:
    return JSONResponse({"ok": ok, "speech": speech}, status_code=status)


@app.get("/healthz")
async def healthz() -> dict:
    return {"status": "ok"}


@app.post("/v1/alexa")
async def alexa(request: Request) -> JSONResponse:
    try:
        settings = get_settings()
    except RuntimeError as err:
        logger.error("Bridge misconfigured: %s", err)
        return _reply("Bridge configuration error.", status=500, ok=False)

    body = await request.body()
    if len(body) > MAX_BODY_BYTES:
        return _reply("Request too large.", status=413, ok=False)

    if not _verify_signature(settings, request.headers, body):
        logger.warning("Rejected unauthenticated bridge request")
        return _reply("Unauthorized.", status=401, ok=False)

    try:
        payload = json.loads(body.decode("utf-8"))
        webhooks, toki_config = load_bridge_config(settings.config_path)
    except Exception as err:  # noqa: BLE001 - never leak config details
        logger.error("Bridge config error: %s", type(err).__name__)
        return _reply("Bridge configuration error.", status=500, ok=False)

    if not isinstance(payload, dict):
        return _reply("Invalid request.", status=400, ok=False)

    mode = payload.get("mode")

    if mode == "trigger":
        name = str(payload.get("name", ""))
        if not _NAME_RE.match(name):
            return _reply("Invalid webhook name.", status=400, ok=False)
        params = payload.get("params") or {}
        if not isinstance(params, dict) or len(params) > MAX_PARAMS:
            return _reply("Invalid parameters.", status=400, ok=False)
        for key in params:
            if not _PARAM_KEY_RE.match(str(key)):
                return _reply("Invalid parameter name.", status=400, ok=False)

        entry = webhooks.get(name)
        if entry is None:
            logger.info("Unknown webhook requested name=%s", name)
            return _reply("I couldn't find that webhook.", ok=False)

        method = "POST" if params else entry.method
        try:
            response = await call_ha_webhook(
                settings, method, entry.path, params if method == "POST" else None
            )
        except httpx.HTTPError as err:
            logger.warning(
                "Webhook call failed name=%s error=%s", name, type(err).__name__
            )
            return _reply(
                "I couldn't reach Home Assistant. Please try again in a moment.",
                ok=False,
            )
        if response.status_code >= 400:
            logger.warning(
                "Webhook upstream error name=%s status=%s",
                name,
                response.status_code,
            )
            return _reply("That webhook failed in Home Assistant.", ok=False)
        logger.info("Webhook triggered name=%s status=%s", name, response.status_code)
        return _reply(entry.speech or "Done.")

    if mode == "toki":
        if not toki_config.enabled:
            return _reply("Toki is not enabled on the bridge.", ok=False)
        text = str(payload.get("text", "")).strip()
        if not text or len(text) > MAX_TEXT_CHARS:
            return _reply("Invalid text for Toki.", status=400, ok=False)
        try:
            data = await call_toki(
                settings,
                text,
                toki_config.agent_id,
                toki_config.conversation_id,
                toki_config.timeout_seconds,
            )
        except httpx.TimeoutException:
            logger.warning("Toki conversation timed out")
            return _reply("Toki took too long to respond. Please try again.", ok=False)
        except (UpstreamError, httpx.HTTPError) as err:
            logger.warning("Toki call failed error=%s", type(err).__name__)
            return _reply(
                "I couldn't reach Toki through Home Assistant. "
                "Please try again in a moment.",
                ok=False,
            )
        # Empty speech is Toki's quiet-success behaviour; Alexa needs words.
        return _reply(_speech_from_conversation(data) or "Done.")

    return _reply("Invalid request mode.", status=400, ok=False)
