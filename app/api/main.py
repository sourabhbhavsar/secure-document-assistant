from fastapi import FastAPI, Response

from app.db.engine import database_is_up, get_engine
from app.logs import configure_logging, request_context

configure_logging()
app = FastAPI(title="Secure Document Assistant")
app.middleware("http")(request_context)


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
