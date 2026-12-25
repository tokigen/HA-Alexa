"""Stdlib-only helpers shared by the Alexa Lambda handler.

Kept dependency-free so the parsing/signing logic can be unit-tested
without the ASK SDK installed.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import re
import secrets
import time
import urllib.error
import urllib.request
from dataclasses import dataclass


class BridgeError(RuntimeError):
    """Raised when the bridge proxy cannot be reached or rejects a call."""

    def __init__(self, message: str, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


@dataclass(frozen=True)
class ParsedCommand:
    mode: str  # "trigger" or "toki"
    name: str | None = None
    params: dict[str, str] | None = None
    text: str | None = None


_TOKI_PREFIXES = (
    "ask toki to ",
    "tell toki to ",
    "ask toki ",
    "tell toki ",
    "toki ",
)

_TRIGGER_PREFIXES = ("trigger ", "run ", "execute ")

_PARAM_SEPARATORS = (" and set ", " with ", " set ", " value ", " for ")

_PARAM_KEY_RE = re.compile(r"^[a-z][a-z0-9_-]*$")
_NAME_RE = re.compile(r"[^a-z0-9_]+")
_TOKEN_RE = re.compile(r'"[^"]+"|\S+')


def _parse_params(params_part: str) -> dict[str, str] | None:
    """Parse ``color red brightness 150``, ``temperature=23`` and
    ``temperature equals 23`` style parameter strings.

    Values are single tokens (quoted strings count as one token);
    unquoted multi-word values are not supported in v1.
    """
    tokens = [tok.strip('"') for tok in _TOKEN_RE.findall(params_part)]
    params: dict[str, str] = {}
    index = 0
    while index < len(tokens):
        token = tokens[index]
        if token in {"=", "equals", "is"}:
            index += 1
            continue
        if "=" in token:
            key, value = token.split("=", 1)
            index += 1
        elif index + 1 < len(tokens) and tokens[index + 1] in {"=", "equals", "is"}:
            key = token
            value = tokens[index + 2] if index + 2 < len(tokens) else ""
            index += 3
        elif index + 1 < len(tokens):
            key, value = token, tokens[index + 1]
            index += 2
        else:
            break
        key = key.lower()
        if _PARAM_KEY_RE.match(key) and value:
            params[key] = value
    return params or None


def parse_command(raw: str) -> ParsedCommand:
    """Parse the free-form slot text captured by the Alexa skill.

    Examples:
        "trigger turn on lights"                 -> trigger / turn_on_lights
        "trigger lights with color red"          -> trigger / lights {color: red}
        "toki turn off the kitchen lights"       -> toki / "turn off the kitchen lights"
        "ask toki to lock the front door"        -> toki / "lock the front door"
    """
    utterance = " ".join((raw or "").strip().lower().split()).strip(" .")
    if not utterance:
        return ParsedCommand(mode="trigger", name="")

    for prefix in _TOKI_PREFIXES:
        if utterance.startswith(prefix):
            return ParsedCommand(mode="toki", text=utterance[len(prefix) :].strip())
    if utterance == "toki":
        return ParsedCommand(mode="toki", text="")

    remainder = utterance
    for prefix in _TRIGGER_PREFIXES:
        if remainder.startswith(prefix):
            remainder = remainder[len(prefix) :].strip()
            break

    name_part = remainder
    params_part: str | None = None
    for sep in _PARAM_SEPARATORS:
        if sep in name_part:
            name_part, params_part = name_part.split(sep, 1)
            break

    name = _NAME_RE.sub("_", name_part.strip()).strip("_")
    return ParsedCommand(
        mode="trigger",
        name=name,
        params=_parse_params(params_part) if params_part else None,
    )


def sign_body(
    secret: str,
    body: bytes,
    timestamp: int | None = None,
    nonce: str | None = None,
) -> dict[str, str]:
    """Build HMAC-SHA256 auth headers for a request body."""
    ts = str(int(timestamp) if timestamp is not None else int(time.time()))
    nonce_value = nonce or secrets.token_hex(16)
    message = f"{ts}.{nonce_value}.".encode() + body
    signature = hmac.new(secret.encode(), message, hashlib.sha256).hexdigest()
    return {
        "Content-Type": "application/json",
        "X-Bridge-Timestamp": ts,
        "X-Bridge-Nonce": nonce_value,
        "X-Bridge-Signature": signature,
    }


def post_json(
    url: str,
    payload: dict,
    secret: str,
    timeout: float = 20.0,
) -> dict:
    """POST a JSON payload to the bridge proxy with HMAC headers."""
    body = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode()
    headers = sign_body(secret, body)
    request = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as err:
        raise BridgeError(f"bridge returned HTTP {err.code}", status=err.code) from err
    except (urllib.error.URLError, TimeoutError, OSError) as err:
        raise BridgeError(f"bridge unreachable: {type(err).__name__}") from err
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as err:
        raise BridgeError("bridge returned a non-JSON response") from err
    if not isinstance(data, dict):
        raise BridgeError("bridge returned an unexpected response shape")
    return data
