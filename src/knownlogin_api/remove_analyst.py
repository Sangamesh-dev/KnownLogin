"""Remove an analyst. Only the database owner can, so an analyst cannot erase who gave a verdict.

    docker compose run --rm migrate python -m knownlogin_api.remove_analyst NAME

Their account and own logins are deleted. Their verdicts stay in the log under one random ID.
"""

import argparse

import psycopg


def main(arguments: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("name")
    name = parser.parse_args(arguments).name.strip().lower()
    if input(f"This cannot be undone. Type {name} again to remove this analyst: ").strip().lower() != name:
        raise SystemExit("The names differ. Nothing was changed.")
    try:
        with psycopg.connect() as con:
            alias = con.execute("SELECT remove_analyst(%s)", [name]).fetchone()[0]
    except psycopg.errors.InsufficientPrivilege:
        raise SystemExit("Only the database owner can do this. Use the migrate service.") from None
    except psycopg.errors.RaiseException:
        raise SystemExit("There is no analyst with this name. Nothing was changed.") from None
    print(f"Removed. In the log they are now {alias}.")


if __name__ == "__main__":
    main()
