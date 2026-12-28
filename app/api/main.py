from contextlib import asynccontextmanager

from fastapi import FastAPI, Response

from app.api import auth, documents, search, web
from app.config import get_settings
from app.db.engine import database_is_up, get_engine
from app.logs import configure_logging, request_context

configure_logging()


@asynccontextmanager
async def lifespan(app: FastAPI):
    get_settings()  # refuse to start with missing or unsafe settings
    yield


app = FastAPI(title="Secure Document Assistant", lifespan=lifespan)
app.middleware("http")(request_context)
app.include_router(auth.router)
app.include_router(documents.router)
app.include_router(search.router)
app.include_router(web.router)
app.mount("/static", web.static_files, name="static")


@app.get("/health")
def health() -> dict[str, str]:
    """The process is running."""
    return {"status": "ok"}


@app.get("/ready")
def ready(response: Response) -> dict[str, str]:
    """The process can reach its database."""
    if database_is_up(get_engine()):
        return {"status": "ready"}
    response.status_code = 503
    return {"status": "database unavailable"}
