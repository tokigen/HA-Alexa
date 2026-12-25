import hashlib
import hmac
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bridge_client import parse_command, sign_body  # noqa: E402


def test_parse_trigger_simple():
    parsed = parse_command("trigger turn on lights")
    assert parsed.mode == "trigger"
    assert parsed.name == "turn_on_lights"
    assert parsed.params is None


def test_parse_trigger_with_params():
    parsed = parse_command("trigger lights with color red brightness 150")
    assert parsed.mode == "trigger"
    assert parsed.name == "lights"
    assert parsed.params == {"color": "red", "brightness": "150"}


def test_parse_trigger_equals_params():
    parsed = parse_command("trigger settemperature and set temperature equals 23")
    assert parsed.name == "settemperature"
    assert parsed.params == {"temperature": "23"}


def test_parse_toki_direct():
    parsed = parse_command("toki turn off the kitchen lights")
    assert parsed.mode == "toki"
    assert parsed.text == "turn off the kitchen lights"


def test_parse_toki_ask_prefix():
    parsed = parse_command("ask toki to lock the front door")
    assert parsed.mode == "toki"
    assert parsed.text == "lock the front door"


def test_parse_empty():
    parsed = parse_command("   ")
    assert parsed.mode == "trigger"
    assert parsed.name == ""


def test_sign_body_matches_manual_hmac():
    secret = "s" * 32
    body = b'{"mode":"trigger","name":"lights"}'
    headers = sign_body(secret, body, timestamp=1700000000, nonce="abc123nonce")
    expected = hmac.new(
        secret.encode(), b"1700000000.abc123nonce." + body, hashlib.sha256
    ).hexdigest()
    assert headers["X-Bridge-Signature"] == expected
    assert headers["X-Bridge-Timestamp"] == "1700000000"
    assert headers["X-Bridge-Nonce"] == "abc123nonce"
