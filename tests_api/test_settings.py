from pathlib import Path

import pytest
from cryptography.fernet import Fernet

from knownlogin_api.settings import Settings, SettingsError

GOOD = {"PGPASSWORD": "a-real-one", "REDIS_URL": "redis://:pw@redis:6379/0",
        "TOTP_KEY": Fernet.generate_key().decode(), "PUBLIC_ORIGIN": "http://localhost:8000"}


def test_demo_mode_is_off_unless_it_is_asked_for():
    assert Settings.from_env(GOOD).demo_mode is False
    assert Settings.from_env(GOOD | {"DEMO_MODE": "false"}).demo_mode is False
    assert Settings.from_env(GOOD | {"DEMO_MODE": "true"}).demo_mode is True
    with pytest.raises(SettingsError, match="DEMO_MODE"):
        Settings.from_env(GOOD | {"DEMO_MODE": "yes"})


@pytest.mark.parametrize("name", GOOD)
def test_a_missing_or_example_secret_stops_startup(name):
    with pytest.raises(SettingsError, match=name):
        Settings.from_env({k: v for k, v in GOOD.items() if k != name})
    if name != "PUBLIC_ORIGIN":
        with pytest.raises(SettingsError, match=name):
            Settings.from_env(GOOD | {name: "change-me"})


def test_docker_opens_only_the_api_and_only_on_this_computer():
    lines = [line.strip() for line in Path("compose.yaml").read_text(encoding="utf-8").splitlines()]
    assert [line for line in lines if line.startswith("ports:")] == ['ports: ["127.0.0.1:8000:8000"]']
    assert not [line for line in lines if line.startswith("network_mode: host")]


def test_a_broken_totp_key_stops_startup_without_showing_it():
    with pytest.raises(SettingsError) as caught:
        Settings.from_env(GOOD | {"TOTP_KEY": "too-short-key"})
    assert "too-short-key" not in str(caught.value)


def test_no_proxy_is_trusted_by_default():
    assert Settings.from_env(GOOD).trusted_proxies == ()
    two = Settings.from_env(GOOD | {"TRUSTED_PROXIES": "10.0.0.0/8, fd00::/8"}).trusted_proxies
    assert [str(network) for network in two] == ["10.0.0.0/8", "fd00::/8"]
    with pytest.raises(SettingsError, match="TRUSTED_PROXIES"):
        Settings.from_env(GOOD | {"TRUSTED_PROXIES": "everyone"})


def test_printing_the_settings_shows_no_secret():
    shown = repr(Settings.from_env(GOOD))
    assert GOOD["TOTP_KEY"] not in shown and ":pw@" not in shown
