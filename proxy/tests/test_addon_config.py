"""Validate the Supervisor add-on config in proxy/config.yaml."""

from pathlib import Path

import yaml

CONFIG_PATH = Path(__file__).resolve().parents[1] / "config.yaml"


def _load():
    return yaml.safe_load(CONFIG_PATH.read_text(encoding="utf-8"))


def test_addon_config_shape():
    config = _load()
    assert config["slug"] == "toki_alexa_bridge"
    assert config["arch"] == ["amd64"]
    # HA base image entrypoint is S6; Supervisor must not add Docker init.
    assert config["init"] is False
    assert "8080/tcp" in config["ports"]


def test_options_and_schema_keys_match_in_order():
    config = _load()
    assert list(config["options"].keys()) == list(config["schema"].keys())


def test_default_webhooks_json_is_valid_json():
    import json

    config = _load()
    assert isinstance(json.loads(config["options"]["webhooks_json"]), dict)
