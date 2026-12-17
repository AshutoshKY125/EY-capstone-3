"""Error taxonomy (guide 7.9) and one consistent error body for every API."""
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from opentelemetry import trace
from sqlalchemy.exc import IntegrityError, OperationalError
from starlette.exceptions import HTTPException

from .context import correlation_id
from .logging import log


class AppError(Exception):
    def __init__(self, status: int, code: str, message: str, details=None):
        super().__init__(code)
        self.status, self.code, self.message, self.details = status, code, message, details


def not_found(what: str) -> AppError:
    return AppError(404, "NOT_FOUND", f"{what} not found")


def conflict(message: str, code: str = "DB_CONFLICT") -> AppError:
    return AppError(409, code, message)


def invalid(message: str) -> AppError:
    return AppError(422, "VALIDATION_ERROR", message)


def error_response(status: int, code: str, message: str, details=None) -> JSONResponse:
    trace.get_current_span().set_attribute("error.code", code)
    body = {"code": code, "message": message, "correlation_id": correlation_id.get()}
    if details:
        body["details"] = details
    return JSONResponse({"error": body}, status_code=status)


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def _app_error(_: Request, exc: AppError):
        if exc.status >= 500:
            log("request.failed", "ERROR", error_code=exc.code, status=exc.status)
        return error_response(exc.status, exc.code, exc.message, exc.details)

    @app.exception_handler(RequestValidationError)
    async def _validation(_: Request, exc: RequestValidationError):
        # The rejected value is left out because it may be personal data.
        details = [{"field": ".".join(map(str, e["loc"])), "problem": e["msg"]} for e in exc.errors()]
        return error_response(422, "VALIDATION_ERROR", "The request is not valid", details)

    @app.exception_handler(HTTPException)
    async def _http(_: Request, exc: HTTPException):
        code = {404: "NOT_FOUND", 405: "METHOD_NOT_ALLOWED"}.get(exc.status_code, "HTTP_ERROR")
        return error_response(exc.status_code, code, str(exc.detail))

    @app.exception_handler(IntegrityError)
    async def _integrity(_: Request, exc: IntegrityError):
        log("db.conflict", "WARNING", error_code="DB_CONFLICT")
        return error_response(409, "DB_CONFLICT", "The change conflicts with existing data")

    @app.exception_handler(OperationalError)
    async def _operational(_: Request, exc: OperationalError):
        log("db.error", "ERROR", error_code="DB_ERROR", exc_info=(type(exc), exc, exc.__traceback__))
        return error_response(503, "DB_ERROR", "The service is temporarily unavailable")

    @app.exception_handler(Exception)
    async def _unexpected(_: Request, exc: Exception):
        log("request.error", "ERROR", error_code="INTERNAL_ERROR",
            exc_info=(type(exc), exc, exc.__traceback__))
        return error_response(500, "INTERNAL_ERROR", "Something went wrong")
