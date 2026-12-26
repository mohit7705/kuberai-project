from decimal import Decimal

import pytest

from app import config
from app.config import ConfigError, load_settings


def write(monkeypatch, folder, name, content):
    monkeypatch.setattr("app.config._CONFIG_DIR", folder)
    (folder / f"{name}.yaml").write_text(content, encoding="utf-8")


def test_project_files_load_from_any_directory(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    settings = load_settings({"GEMINI_API_KEY": "k"})
    assert settings.gemini_model == "gemini-3.5-flash-lite"
    assert settings.max_order_inr == Decimal("200000.00")


def test_missing_files_use_built_in_defaults(monkeypatch, tmp_path):
    monkeypatch.setattr("app.config._CONFIG_DIR", tmp_path)
    settings = load_settings({})
    assert settings.quote_ttl_seconds == 300
    assert settings.gemini_model == ""


def test_environment_beats_yaml_and_empty_does_not(monkeypatch, tmp_path):
    write(monkeypatch, tmp_path, "settings", "sip:\n  poll_interval_seconds: 30\n")
    assert load_settings({"SIP_POLL_SECONDS": ""}).sip_poll_seconds == 30
    assert load_settings({"SIP_POLL_SECONDS": "5"}).sip_poll_seconds == 5


def test_yaml_model_needs_a_key_and_empty_override_disables_it(monkeypatch, tmp_path):
    monkeypatch.setattr("app.config._CONFIG_DIR", tmp_path)
    (tmp_path / "providers.yaml").write_text(
        "llm:\n"
        "  active_provider: gemini\n"
        "  fallbacks: []\n"
        "  providers:\n"
        "    gemini:\n"
        "      model: gemini-test\n",
        encoding="utf-8",
    )
    assert load_settings({}).gemini_model == ""
    env = {"GEMINI_API_KEY": "k", "GEMINI_MODEL": ""}
    assert load_settings(env).gemini_model == ""


def test_provider_alias_beats_yaml(monkeypatch, tmp_path):
    monkeypatch.setattr("app.config._CONFIG_DIR", tmp_path)
    assert load_settings({"PROVIDER": "meta"}).llm_provider == "meta"


@pytest.mark.parametrize(
    "name, content",
    [
        ("settings", "pricing: [unclosed"),
        ("settings", "pricing: 5\n"),
        ("settings", "sip:\n  poll_interval_seconds: soon\n"),
        ("business", "orders:\n  minimum_inr: 10\n"),
        ("providers", "llm:\n  active_provider: other\n"),
        (
            "providers",
            "llm:\n"
            "  providers:\n"
            "    gemini:\n"
            "      api_key: s3cret\n",
        ),
    ],
)
def test_bad_yaml_is_refused(monkeypatch, tmp_path, name, content):
    write(monkeypatch, tmp_path, name, content)
    with pytest.raises(ConfigError) as caught:
        load_settings({})
    assert "s3cret" not in str(caught.value)


def test_deprecation_warning_names_but_hides_values(caplog):
    load_settings({"MIN_ORDER_INR": "11.00", "GEMINI_API_KEY": "s3cret"})
    assert "MIN_ORDER_INR" in caplog.text
    assert "11.00" not in caplog.text
    assert "s3cret" not in caplog.text


def test_env_example_holds_no_values():
    text = (config._ROOT / ".env.example").read_text(encoding="utf-8")
    assert all(
        line.endswith("=")
        for line in text.splitlines()
        if line[:1].isalpha()
    )
