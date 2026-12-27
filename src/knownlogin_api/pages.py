"""The web app: one HTML page for every address, its files, and the browser's safety rules."""

from pathlib import Path

from fastapi import APIRouter, FastAPI, Request
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from knownlogin_api.analyst import Id

FOLDER = Path("web/dist")
HEADERS = {
    # Only our own files, nothing inline, no frames. form-action stops a form from ever putting a
    # password in the address, even if the script failed to load.
    "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self'; font-src 'self'; "
                               "img-src 'self'; connect-src 'self'; base-uri 'none'; form-action 'none'; "
                               "frame-ancestors 'none'",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Cross-Origin-Opener-Policy": "same-origin",
}

router = APIRouter(include_in_schema=False)


@router.get("/")
@router.get("/logins")
@router.get("/results")
@router.get("/how-it-works")
@router.get("/how-it-works/system")
@router.get("/how-it-works/rules")
@router.get("/privacy")
def page() -> FileResponse:
    return FileResponse(FOLDER / "index.html")


@router.get("/logins/{login_id}")
def incident_page(login_id: Id) -> FileResponse:
    return page()


def opened_in_browser(request: Request) -> bool:
    """Someone opened this address. Our own scripts ask without text/html and get JSON."""
    return request.method in ("GET", "HEAD") and "text/html" in request.headers.get("Accept", "")


def not_found() -> FileResponse:
    return FileResponse(FOLDER / "index.html", 404)


def add_to(app: FastAPI) -> None:
    app.include_router(router)
    # Only these files are compressed. Answers with a token never are, because their size could give it away.
    app.mount("/assets", GZipMiddleware(StaticFiles(directory=FOLDER / "assets")))


def cache(path: str, status: int) -> str:
    """File names in /assets change with their content. Everything else must not be stored."""
    return "public, max-age=31536000, immutable" if path.startswith("/assets/") and status == 200 else "no-store"
