"""Every error has one shape and never carries a secret or a raw provider payload."""

import uuid

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from agentflorence.core import errors
from agentflorence.observability.logging import get_logger, redact

log = get_logger("api")

STATUS: dict[type[errors.AgentFlorenceError], int] = {
    errors.NotFoundError: 404,
    errors.ConflictError: 409,
    errors.InvalidInputError: 422,
    errors.PriceMissingError: 422,
}


def _reply(status: int, code: str, message: str, correlation_id: str) -> JSONResponse:
    return JSONResponse(
        {"code": code, "message": redact(message), "correlation_id": correlation_id}, status
    )


def install(app: FastAPI) -> None:
    @app.exception_handler(errors.AgentFlorenceError)
    async def known(request: Request, error: errors.AgentFlorenceError) -> JSONResponse:
        return _reply(STATUS.get(type(error), 400), error.code, error.message, uuid.uuid4().hex)

    @app.exception_handler(RequestValidationError)
    async def invalid(request: Request, error: RequestValidationError) -> JSONResponse:
        # Only locations and messages: the submitted values may be long or sensitive.
        detail = "; ".join(
            f"{'.'.join(str(p) for p in e['loc'])}: {e['msg']}" for e in error.errors()
        )
        return _reply(422, "invalid_input", detail, uuid.uuid4().hex)

    @app.exception_handler(Exception)
    async def unexpected(request: Request, error: Exception) -> JSONResponse:
        correlation_id = uuid.uuid4().hex
        log.error(
            "request failed",
            operation=f"{request.method} {request.url.path}",
            correlation_id=correlation_id,
            error=error,
        )
        return _reply(500, "internal_error", "the request failed", correlation_id)
