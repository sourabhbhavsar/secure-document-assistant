"""The test page: static files only. It gets data through the same API as any other client."""

from pathlib import Path

from fastapi import APIRouter
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

WEB = Path(__file__).parent.parent / "web"
# Only our own scripts and styles may run, and no other site may frame the page.
CSP = "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"

router = APIRouter()
static_files = StaticFiles(directory=WEB)


@router.get("/", include_in_schema=False)
def index() -> FileResponse:
    return FileResponse(WEB / "index.html", headers={"Content-Security-Policy": CSP})
