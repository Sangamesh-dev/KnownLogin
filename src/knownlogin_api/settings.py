"""Settings from environment variables. Postgres reads its own PG* variables."""

import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from ipaddress import IPv4Network, IPv6Network, ip_network
from pathlib import Path

from cryptography.fernet import Fernet


class SettingsError(RuntimeError):
    """A setting is missing or wrong. The API must not start."""


@dataclass(frozen=True)
class Settings:
    redis_url: str = field(repr=False)
    totp_key: str = field(repr=False)
    public_origin: str
    demo_mode: bool
    trusted_proxies: tuple[IPv4Network | IPv6Network, ...]
    country_file: Path
    asn_file: Path
    log_folder: Path

    @classmethod
    def from_env(cls, env: Mapping[str, str] = os.environ) -> "Settings":
        for name in ("PGPASSWORD", "REDIS_URL", "TOTP_KEY", "PUBLIC_ORIGIN"):
            if not env.get(name) or "change-me" in env[name]:
                raise SettingsError(f"{name} is not set. Run scripts/setup.ps1 first.")
        try:
            Fernet(env["TOTP_KEY"])
        except ValueError:
            raise SettingsError("TOTP_KEY is not a valid key") from None
        demo = env.get("DEMO_MODE", "").lower()
        if demo not in ("", "true", "false"):
            raise SettingsError("DEMO_MODE must be true or false")
        try:
            proxies = tuple(ip_network(part.strip())
                            for part in env.get("TRUSTED_PROXIES", "").split(",") if part.strip())
        except ValueError as error:
            raise SettingsError(f"TRUSTED_PROXIES: {error}") from None
        return cls(redis_url=env["REDIS_URL"], totp_key=env["TOTP_KEY"],
                   public_origin=env["PUBLIC_ORIGIN"].rstrip("/"), demo_mode=demo == "true",
                   trusted_proxies=proxies,
                   country_file=Path(env.get("COUNTRY_FILE", "ip-data/country.mmdb")),
                   asn_file=Path(env.get("ASN_FILE", "ip-data/asn.mmdb")),
                   log_folder=Path(env.get("LOG_FOLDER", "logs")))
