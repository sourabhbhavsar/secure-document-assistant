"""Structured logging: one JSON object per line, each carrying the request id."""

import logging
import re
import time
import uuid

import structlog

# The caller may pass its own request id, but it ends up in our logs, so only accept safe ones.
_SAFE_ID = re.compile(r"[A-Za-z0-9-]{8,64}")


def configure_logging() -> None:
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso", utc=True),
            structlog.processors.format_exc_info,
            structlog.processors.JSONRenderer(),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(logging.INFO),
    )


async def request_context(request, call_next):
    """Middleware: give every request an id and log how it ended.

    Only the method, path and status are logged. Bodies and headers can hold private text.
    """
    supplied = request.headers.get("x-request-id", "")
    request_id = supplied if _SAFE_ID.fullmatch(supplied) else uuid.uuid4().hex
    structlog.contextvars.clear_contextvars()
    structlog.contextvars.bind_contextvars(request_id=request_id)

    started = time.perf_counter()
    status, failure = 500, {}
    try:
        response = await call_next(request)
        status = response.status_code
    except Exception as error:
        # Record the type only: an exception message can quote private text.
        failure = {"error": type(error).__name__}
        raise
    finally:
        structlog.get_logger().info(
            "request",
            method=request.method,
            path=request.url.path,
            status=status,
            duration_ms=round((time.perf_counter() - started) * 1000, 1),
            **failure,
        )
    response.headers["x-request-id"] = request_id
    return response
