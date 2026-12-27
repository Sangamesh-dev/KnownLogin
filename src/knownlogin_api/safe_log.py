"""A small log that names nobody: time, method, route name, status and duration.

No IP address, no address as typed, no query text, no cookies. The route name comes from our own code,
for example /analyst/logins/{login_id}. Each minute it also counts refused logins and rate limits.
"""

import logging
import time
import traceback
from collections import Counter
from datetime import UTC, datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path

from starlette.requests import Request

MAX_BYTES = 2_000_000
MAX_FILES = 10
MAX_AGE_DAYS = 14
METHODS = {"GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"}
LOGIN_ROUTES = {"/auth/login", "/auth/mfa"}
errors = logging.getLogger("uvicorn.error")   # the only logger that Docker shows


class SafeLog:
    def __init__(self, folder: Path) -> None:
        folder.mkdir(exist_ok=True)
        self.file = RotatingFileHandler(folder / "requests.log", maxBytes=MAX_BYTES, backupCount=MAX_FILES - 1,
                                        encoding="ascii")
        self.day = datetime.fromtimestamp(Path(self.file.baseFilename).stat().st_mtime, UTC).date()
        self.counts = Counter()

    def write(self, text: str) -> None:
        line = f"{datetime.now(UTC):%Y-%m-%dT%H:%M:%SZ} {text}"
        self.file.handle(logging.LogRecord("requests", logging.INFO, "", 0, line, None, None))

    def request(self, request: Request, status: int, started: float) -> None:
        route = getattr(request.scope.get("route"), "path", None) or (
            "(file)" if request.scope.get("endpoint") else "(none)")
        if route == "/health" and status == 200:   # Docker asks every 5 seconds
            return
        method = request.method if request.method in METHODS else "OTHER"
        self.write(f"{method} {route} {status} {1000 * (time.perf_counter() - started):.0f}ms")
        if route in LOGIN_ROUTES and status in (401, 403):
            self.counts["refused_logins"] += 1
        if status == 429:
            self.counts["rate_limits"] += 1

    def tidy(self) -> None:
        """Every minute: write the counts, begin a new file each day, and delete files that are too old."""
        counts, self.counts = self.counts, Counter()
        if counts:
            self.write(f"COUNTS refused_logins={counts['refused_logins']} rate_limits={counts['rate_limits']}")
        path, today = Path(self.file.baseFilename), datetime.now(UTC).date()
        if self.day != today:
            self.day = today
            if path.stat().st_size:
                with self.file.lock:
                    self.file.doRollover()
        for old in path.parent.glob("requests.log.*"):
            if time.time() - old.stat().st_mtime > MAX_AGE_DAYS * 86_400:
                old.unlink()

    def close(self) -> None:
        self.file.close()


def log_error(error: BaseException) -> None:
    """Where it happened, but never the message: a database error can repeat a whole row."""
    parts, seen = [], set()
    while error and id(error) not in seen:
        seen.add(id(error))
        parts.append(f"{type(error).__module__}.{type(error).__qualname__}\n"
                     + "".join(traceback.format_tb(error.__traceback__)))
        error = error.__cause__ or error.__context__
    errors.error("A request failed. Messages are left out on purpose.\n%s", "caused by\n".join(parts))
