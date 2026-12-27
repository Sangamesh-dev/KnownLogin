"""The database owner. Only migrations and the set-up of tests use it. The app under test never does."""

import os
import subprocess

OWNER = {"user": "knownlogin", "password": os.environ.get("OWNER_PASSWORD")}


def alembic(*arguments: str) -> None:
    subprocess.run(["alembic", *arguments], check=True, env=os.environ | {
        "PGUSER": OWNER["user"], "PGPASSWORD": OWNER["password"], "APP_DB_PASSWORD": os.environ["PGPASSWORD"]})
