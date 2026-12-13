"""Request logging, body-size limits and cross-site request protection."""

import logging
import time
import uuid
from urllib.parse import urlsplit

from starlette.datastructures import Headers, MutableHeaders
from starlette.exceptions import HTTPException
from starlette.responses import JSONResponse

from app.core.errors import error_body
from app.core.logging import request_id_var

logger = logging.getLogger("app.request")


class RequestContextMiddleware:
    """Assign a request identifier and log one line per request."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        request_id = uuid.uuid4().hex[:16]
        token = request_id_var.set(request_id)
        started, status = time.perf_counter(), 500

        async def send_wrapper(message):
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                MutableHeaders(scope=message)["X-Request-ID"] = request_id
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        finally:
            logger.info(
                "request",
                extra={
                    "method": scope["method"],
                    "path": scope["path"],
                    "status": status,
                    "duration_ms": round((time.perf_counter() - started) * 1000, 1),
                },
            )
            request_id_var.reset(token)


def _reject(status: int, code: str, message: str) -> JSONResponse:
    # "detail" keeps the message readable for the legacy Streamlit client.
    return JSONResponse({**error_body(code, message), "detail": message}, status_code=status)


class LocalRequestGuardMiddleware:
    """Guard an unauthenticated local API.

    - State-changing requests that carry an Origin header must come from this API
      or a configured frontend, so another website cannot post to localhost.
    - Request bodies are limited while they stream, before anything is parsed.
    """

    def __init__(self, app, allowed_origins: list[str], max_body_bytes: int):
        self.app, self.allowed_origins, self.max_body_bytes = app, set(allowed_origins), max_body_bytes

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["method"] in ("GET", "HEAD", "OPTIONS"):
            return await self.app(scope, receive, send)
        headers = Headers(scope=scope)

        origin = headers.get("origin")
        if origin and origin not in self.allowed_origins and urlsplit(origin).netloc != headers.get("host"):
            response = _reject(403, "origin_not_allowed", "This origin may not call the API.")
            return await response(scope, receive, send)

        length = headers.get("content-length", "")
        too_large = "The request body exceeds the configured limit."
        if length.isdigit() and int(length) > self.max_body_bytes:
            response = _reject(413, "payload_too_large", too_large)
            return await response(scope, receive, send)

        received = 0

        async def limited_receive():
            nonlocal received
            message = await receive()
            received += len(message.get("body", b""))
            if received > self.max_body_bytes:
                raise HTTPException(413, too_large)
            return message

        await self.app(scope, limited_receive, send)
