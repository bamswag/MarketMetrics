"""Public error messages and the HTTP boundary for unexpected failures."""
import logging
from typing import get_args

from fastapi import HTTPException, Request
from fastapi.exception_handlers import http_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic_core import ErrorType
from starlette.types import ASGIApp, Message, Receive, Scope, Send
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.schemas.users import PASSWORD_POLICY_MESSAGE

logger = logging.getLogger(__name__)
INTERNAL_ERROR = "Internal server error. Check backend logs for details."
MARKET_UNAVAILABLE = "Market data provider is temporarily unavailable."
NO_HISTORY = "No historical bar data is available for that symbol."
NO_QUOTE = "No quote data is available for that symbol."


class PublicHTTPException(HTTPException):
    """For explicit, client-safe details prepared by the application."""


async def safe_http_error(request: Request, exc: StarletteHTTPException):
    # Dependencies and framework parsers can raise HTTPException with raw detail.
    if isinstance(exc, PublicHTTPException):
        return await http_exception_handler(request, exc)
    detail = exc.detail
    if detail not in (
        "Not Found",
        "Method Not Allowed",
        "Not authenticated",
        "Invalid authentication credentials",
        "There was an error parsing the body",
    ):
        detail = INTERNAL_ERROR if exc.status_code >= 500 else "Unable to process this request."
    headers = {}
    for name, value in (exc.headers or {}).items():
        if name.lower() == "allow" and all(method.strip() in _METHODS for method in value.split(",")):
            headers[name] = value
        if name.lower() == "www-authenticate" and value == "Bearer":
            headers[name] = value
        if name.lower() == "retry-after" and value.isascii() and value.isdecimal():
            headers[name] = value
    return await http_exception_handler(request, StarletteHTTPException(exc.status_code, detail, headers))


_METHODS = {"GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "HEAD"}


class SafeServerLog(logging.Filter):
    """Keep status and severity, excluding URLs, headers and exception chains."""

    def filter(self, record: logging.LogRecord) -> bool:
        if record.name == "uvicorn.access":
            args = record.args
            status = args[-1] if isinstance(args, tuple) and args and type(args[-1]) is int else None
            if status is None:
                return False
            # Uvicorn's AccessFormatter unpacks exactly five arguments.
            method = args[1] if len(args) == 5 and args[1] in _METHODS else "HTTP"
            record.args = ("-", method, "-", "1.1", status)
            record.msg = '%s - "%s %s HTTP/%s" %d'
        elif record.name == "uvicorn.error":
            record.msg = "Application server event"
            record.args = ()
        else:
            record.msg = "HTTP client event"
            record.args = ()
        record.exc_info = record.exc_text = record.stack_info = None
        return True


def protect_server_logs():
    log_filter = SafeServerLog()
    for name in ("uvicorn.access", "uvicorn.error", "httpx"):
        logging.getLogger(name).addFilter(log_filter)
    # HTTP transport tracing can include URLs and headers even on success.
    logging.getLogger("httpcore").setLevel(logging.WARNING)
    logging.getLogger("python_multipart").setLevel(logging.ERROR)


def public_message(exc: Exception, allowed: set[str], fallback: str) -> str:
    # Never forward a prefix match, a formatted traceback or an arbitrary exception.
    message = exc.args[0] if len(exc.args) == 1 else None
    return message if type(message) is str and message in allowed else fallback


def market_error(exc: Exception, *, quote_is_bad_request: bool = False) -> tuple[int, str]:
    message = str(exc)
    if "No historical bar data" in message:
        return 400, NO_HISTORY
    if quote_is_bad_request and "No quote data" in message:
        return 400, NO_QUOTE
    return 502, public_message(exc, {
        "Timed out while loading market data for that instrument. Please try again.",
        "No intraday bar data is available for that symbol.",
        "No crypto quote data is available for that symbol.",
        NO_QUOTE,
    }, MARKET_UNAVAILABLE)


class SafeErrorMiddleware:
    """Catch failures inside Starlette's re-raising ServerErrorMiddleware."""

    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)

        started = False

        async def track_start(message: Message):
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
            await send(message)

        try:
            await self.app(scope, receive, track_start)
        except Exception:
            route = scope.get("route")
            logger.error("Unhandled HTTP error on route %s", getattr(route, "path", "unknown"))
            if started:
                raise RuntimeError("HTTP response interrupted.") from None
            response = JSONResponse(status_code=500, content={"detail": INTERNAL_ERROR})
            await response(scope, receive, send)


_VALIDATION_TYPES = frozenset(get_args(ErrorType))
_VALIDATION_MESSAGES = {
    "missing": "Field required",
    "json_invalid": "Invalid JSON body.",
    "enum": "Choose a supported value.",
    "string_too_short": "Value is too short.",
    "string_too_long": "Value is too long.",
    "greater_than": "Value is too low.",
    "less_than": "Value is too high.",
    "greater_than_equal": "Value is too low.",
    "less_than_equal": "Value is too high.",
}
_VALIDATOR_MESSAGES = {
    PASSWORD_POLICY_MESSAGE,
    "You must agree to the Terms and Privacy Policy to create an account.",
    "Symbol is required",
    "targetPrice is required for above/below conditions",
    "referencePrice is not used for above/below conditions",
    "lowerBound/upperBound are not used for above/below conditions",
    "targetPrice (percent threshold) is required for percent_change",
    "referencePrice is required for percent_change condition",
    "lowerBound/upperBound are not used for percent_change",
    "lowerBound and upperBound are required for range_exit",
    "lowerBound must be less than upperBound",
    "referencePrice is not used for range_exit",
    "endDate must be after startDate.",
    "recurringContribution must be greater than 0 when using dollar_cost_averaging.",
}


async def validation_error(request: Request, exc: RequestValidationError):
    # Only expose schema field names. Input, context and nested dictionary keys
    # can contain passwords, tokens or arbitrary user-provided text.
    fields = set()
    dependant = getattr(request.scope.get("route"), "dependant", None)
    for group in ("body_params", "query_params", "path_params", "header_params"):
        for field in getattr(dependant, group, ()):
            fields.add(field.alias)
            fields.update(getattr(field.type_, "model_fields", {}))

    errors = []
    for error in exc.errors():
        kind = error.get("type")
        if kind not in _VALIDATION_TYPES:
            kind = "value_error"
        loc = error.get("loc", ())
        location = [loc[0]] if loc and loc[0] in ("body", "query", "path", "header", "cookie") else ["body"]
        if len(loc) > 1 and loc[1] in fields:
            location.append(loc[1])
        message = _VALIDATION_MESSAGES.get(kind, "Invalid value.")
        if kind == "value_error":
            reason = str(error.get("ctx", {}).get("error", ""))
            if reason in _VALIDATOR_MESSAGES:
                message = f"Value error, {reason}"
        errors.append({"type": kind, "loc": location, "msg": message})
    return JSONResponse(status_code=422, content={"detail": errors})
