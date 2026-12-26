"""Create a user. There is no public sign-up.

    docker compose run --rm api python -m knownlogin_api.users NAME [--analyst]
"""

import argparse
import getpass
from datetime import datetime

import psycopg
import pyotp
from cryptography.fernet import Fernet

from knownlogin_api.auth import clean_text
from knownlogin_api.passwords import HASHER
from knownlogin_api.settings import Settings

MIN_PASSWORD = 12


def add(con: psycopg.Connection, fernet: Fernet, name: str, password_hash: str, role: str = "user",
        expires_at: datetime | None = None) -> tuple[int, str]:
    """Return the ID and the authenticator secret. With an expiry it is a temporary demo user."""
    secret = pyotp.random_base32()
    row = con.execute(
        """INSERT INTO users (name, password_hash, totp_secret, role, demo, expires_at)
           VALUES (%s, %s, %s, %s, %s, %s) RETURNING id""",
        [name, password_hash, fernet.encrypt(secret.encode()).decode(), role,
         expires_at is not None, expires_at]).fetchone()
    return row[0], secret


def main(arguments: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("name")
    parser.add_argument("--analyst", action="store_true")
    options = parser.parse_args(arguments)
    name, settings = clean_text(options.name).strip().lower(), Settings.from_env()
    password = getpass.getpass("Password (at least 12 characters): ")
    if not MIN_PASSWORD <= len(password) <= 200:
        raise SystemExit("The password must have 12 to 200 characters. Nothing was created.")
    if not 1 <= len(name) <= 100:
        raise SystemExit("The name must have 1 to 100 characters. Nothing was created.")
    try:
        with psycopg.connect() as con:
            _, secret = add(con, Fernet(settings.totp_key), name, HASHER.hash(password),
                            "analyst" if options.analyst else "user")
    except psycopg.errors.UniqueViolation:
        raise SystemExit(f"{name} already exists. Nothing was changed.") from None
    print("Add this to an authenticator app now. It is not shown again:")
    print(pyotp.TOTP(secret).provisioning_uri(name, issuer_name="KnownLogin"))


if __name__ == "__main__":
    main()
