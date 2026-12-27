"""The API. Start it with docker compose up."""

import asyncio
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import psycopg
from cryptography.fernet import Fernet
from fastapi import FastAPI, Request, Response
from fastapi.exception_handlers import http_exception_handler
from fastapi.exceptions import HTTPException, RequestValidationError
from fastapi.responses import JSONResponse
from psycopg_pool import ConnectionPool, PoolTimeout
from redis import Redis
from redis.exceptions import RedisError

from knownlogin_api import account, analyst, auth, client, demo, mfa, pages, rules
from knownlogin_api.context import Context, Ctx
from knownlogin_api.safe_log import SafeLog, log_error
from knownlogin_api.settings import Settings

MAX_BODY = 10_000


def create_app(settings: Settings | None = None, lookup: client.IpLookup | None = None) -> FastAPI:
    settings = settings or Settings.from_env()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        # Both raise, so the API does not start with changed rules or without its IP files.
        live = rules.load(rules.LIVE_FOLDER)
        places = lookup if lookup or settings.demo_mode else client.open_lookup(
            settings.country_file, settings.asn_file)
        log = SafeLog(settings.log_folder)
        # The timeouts turn a stuck database into a clear "try again" and not a hanging login.
        with (ConnectionPool(kwargs={"options": "-c lock_timeout=5s -c statement_timeout=10s",
                                     "connect_timeout": 5}, max_size=20, timeout=5) as pool,
              Redis.from_url(settings.redis_url, decode_responses=True, socket_timeout=2,
                             socket_connect_timeout=2) as redis):
            app.state.context = Context(settings, live, places, pool, redis,
                                        Fernet(settings.totp_key), log)
            cleaner = asyncio.create_task(demo.keep_tidy(app.state.context))
            yield
            cleaner.cancel()
            log.close()

    # No /docs page: it loads scripts from another server.
    app = FastAPI(title="KnownLogin", lifespan=lifespan, redoc_url=None, docs_url=None, openapi_url=None)

    def refuse(request: Request) -> JSONResponse | None:
        if request.method not in ("GET", "HEAD", "OPTIONS"):
            if request.headers.get("Origin") != settings.public_origin:
                return JSONResponse({"detail": "Wrong or missing Origin."}, 403)
            if "Transfer-Encoding" in request.headers:
                return JSONResponse({"detail": "Content-Length is needed."}, 411)
            if int(request.headers.get("Content-Length", 0)) > MAX_BODY:
                return JSONResponse({"detail": "Body too large."}, 413)
        return None

    @app.middleware("http")
    async def protect(request: Request, call_next) -> Response:
        started = time.perf_counter()
        try:
            response = refuse(request) or await call_next(request)
        except Exception as error:   # otherwise the server would print its message
            log_error(error)
            response = JSONResponse({"detail": "Something went wrong."}, 500)
        app.state.context.log.request(request, response.status_code, started)
        response.headers.update(pages.HEADERS)
        response.headers["Cache-Control"] = pages.cache(request.url.path, response.status_code)
        return response

    @app.exception_handler(RequestValidationError)
    async def bad_input(request: Request, error: RequestValidationError) -> Response:
        if pages.opened_in_browser(request):
            return pages.not_found()
        # The default reply repeats the input, which can be a password.
        return JSONResponse({"detail": [{"where": [str(part) for part in e["loc"]], "problem": e["type"]}
                                        for e in error.errors()]}, 422)

    @app.exception_handler(404)
    async def missing(request: Request, error: HTTPException) -> Response:
        return pages.not_found() if pages.opened_in_browser(request) else await http_exception_handler(request, error)

    @app.exception_handler(RedisError)
    @app.exception_handler(psycopg.OperationalError)
    @app.exception_handler(PoolTimeout)
    async def unavailable(request: Request, error: Exception) -> JSONResponse:
        return JSONResponse({"detail": "Not available now. Nobody was signed in."}, 503)

    @app.get("/health")
    def health(ctx: Ctx) -> dict:
        with ctx.pool.connection() as con:
            con.execute("SELECT 1")
        ctx.redis.ping()
        return {"status": "ok"}

    @app.get("/mode")
    def mode() -> dict:
        return {"demo": settings.demo_mode}

    @app.get("/limits")
    def limits(ctx: Ctx) -> dict:
        """For the privacy page. The migration step writes them from the settings."""
        with ctx.pool.connection() as con:
            login_days, log_days = con.execute("SELECT login_days, log_days FROM limits").fetchone()
        return {"login_days": login_days, "log_days": log_days}

    if settings.demo_mode:
        app.include_router(demo.router)
    else:
        app.include_router(auth.login_router)
        app.include_router(account.router)
    app.include_router(auth.router)
    app.include_router(mfa.router)
    app.include_router(analyst.router)
    pages.add_to(app)
    return app
