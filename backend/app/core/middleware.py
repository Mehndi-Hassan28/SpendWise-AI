"""Pure ASGI middleware for request ID correlation and baseline security headers."""

from __future__ import annotations

import re
import uuid

from starlette.types import ASGIApp, Message, Receive, Scope, Send

REQUEST_ID_HEADER = b"x-request-id"
_SAFE_REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")

_SECURITY_HEADERS: list[tuple[bytes, bytes]] = [
    (b"x-content-type-options", b"nosniff"),
    (b"x-frame-options", b"DENY"),
    (b"referrer-policy", b"strict-origin-when-cross-origin"),
    (b"cache-control", b"no-store"),
    (b"permissions-policy", b"geolocation=(), microphone=(), camera=()"),
]
_API_CSP_HEADER = (b"content-security-policy", b"default-src 'none'; frame-ancestors 'none'")
_HSTS_HEADER = (b"strict-transport-security", b"max-age=31536000; includeSubDomains")


def _resolve_request_id(headers: list[tuple[bytes, bytes]]) -> str:
    """Return a validated incoming ``X-Request-ID`` or generate a new identifier."""
    for name, value in headers:
        if name.lower() == REQUEST_ID_HEADER:
            candidate = value.decode("latin-1", errors="ignore").strip()
            if _SAFE_REQUEST_ID_RE.match(candidate):
                return candidate
            break
    return uuid.uuid4().hex


class RequestContextMiddleware:
    """Attach correlation IDs and defensive HTTP security headers to every response."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        request_id = _resolve_request_id(scope.get("headers", []))
        state = scope.setdefault("state", {})
        state["request_id"] = request_id

        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                raw_headers = list(message.get("headers", []))
                existing_names = {name.lower() for name, _ in raw_headers}

                if REQUEST_ID_HEADER not in existing_names:
                    raw_headers.append((REQUEST_ID_HEADER, request_id.encode("ascii")))

                for header_name, header_value in _SECURITY_HEADERS:
                    if header_name not in existing_names:
                        raw_headers.append((header_name, header_value))

                path = scope.get("path", "")
                if not (path.endswith("/docs") or path.endswith("/redoc")):
                    if _API_CSP_HEADER[0] not in existing_names:
                        raw_headers.append(_API_CSP_HEADER)

                app = scope.get("app")
                settings = getattr(getattr(app, "state", None), "settings", None)
                if settings is not None and getattr(settings, "is_production", False):
                    if _HSTS_HEADER[0] not in existing_names:
                        raw_headers.append(_HSTS_HEADER)

                message["headers"] = raw_headers

            await send(message)

        await self.app(scope, receive, send_with_headers)
