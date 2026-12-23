"""Error replies of the API: a code and its fixed message, and nothing else.

A route raises `ApiError(status, code)`. The declarations below are the
`responses=` of the route decorators: they put the response codes of
`contracts/openapi.yaml` into the API description of the application.
"""

from collections.abc import Mapping
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from app import texts
from app.models.api import Error, ErrorCode, ErrorDetail

Responses = dict[int | str, dict[str, Any]]

NOT_SIGNED_IN: Responses = {
    401: {"model": Error, "description": "No valid session. Code `not_signed_in`."}
}
FORBIDDEN: Responses = {
    403: {
        "model": Error,
        "description": "Code `xsrf_failed`, `password_change_required` or `list_not_editable`.",
    }
}
RESTRICTED: Responses = {
    403: {"model": Error, "description": "Code `restricted` or `password_change_required`."}
}
NOT_FOUND: Responses = {404: {"model": Error, "description": "Code `not_found`."}}
INVALID: Responses = {422: {"model": Error, "description": "Code `invalid_request`."}}
RATE_LIMITED: Responses = {
    429: {
        "model": Error,
        "description": "Code `rate_limited`.",
        "headers": {
            "Retry-After": {
                "description": "Seconds until the next request is accepted.",
                "schema": {"type": "integer", "minimum": 1},
            }
        },
    }
}


class ApiError(Exception):
    """Ends a request with an error reply."""

    def __init__(
        self, status: int, code: ErrorCode, *, headers: Mapping[str, str] | None = None
    ) -> None:
        super().__init__(code)
        self.status = status
        self.code: ErrorCode = code
        self.headers = headers


def error_response(
    status: int, code: ErrorCode, headers: Mapping[str, str] | None = None
) -> JSONResponse:
    body = Error(error=ErrorDetail(code=code, message=texts.ERROR_MESSAGES[code]))
    return JSONResponse(body.as_json(), status_code=status, headers=headers)


def _declares_invalid(request: Request) -> bool:
    responses = getattr(request.scope.get("route"), "responses", None) or {}
    return 422 in responses or "422" in responses


def install(app: FastAPI) -> None:
    """Called once by `app/main.py`."""

    @app.exception_handler(ApiError)
    async def _api_error(request: Request, error: ApiError) -> JSONResponse:
        return error_response(error.status, error.code, error.headers)

    @app.exception_handler(RequestValidationError)
    async def _invalid(request: Request, error: RequestValidationError) -> JSONResponse:
        # An operation with no 422 in the contract replies as for an unknown path:
        # an identifier that does not match its pattern names nothing.
        if _declares_invalid(request):
            return error_response(422, "invalid_request")
        return error_response(404, "not_found")

    @app.exception_handler(HTTPException)
    async def _framework(request: Request, error: HTTPException) -> JSONResponse:
        # Raised by the framework only: an unknown path or a method that a path does not have.
        if error.status_code in (404, 405):
            return error_response(404, "not_found")
        return error_response(500, "service_problem")
