"""Argon2 password checks that take equally long for unknown users."""

import secrets
from threading import BoundedSemaphore

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import HTTPException

HASHER = PasswordHasher()
NOBODY = HASHER.hash(secrets.token_hex())
# Each check needs 64 MB, so a flood of logins must not run them all at once.
SLOTS = BoundedSemaphore(4)
WAIT_SECONDS = 5


def matches(saved: str | None, given: str) -> bool:
    if not SLOTS.acquire(timeout=WAIT_SECONDS):
        raise HTTPException(503, "Too busy. Try again soon.")
    try:
        HASHER.verify(saved or NOBODY, given)
        return saved is not None
    except VerifyMismatchError:
        return False
    finally:
        SLOTS.release()
