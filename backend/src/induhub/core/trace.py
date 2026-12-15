import re
import uuid

from starlette.types import ASGIApp, Message, Receive, Scope, Send

TRACE_HEADER = b"x-trace-id"
TRACE_ID_PATTERN = re.compile(r"^[A-Za-z0-9._-]{8,64}$")


def _incoming_trace_id(scope: Scope) -> str | None:
    """Return the client-supplied trace id only when it is well formed."""
    for key, value in scope.get("headers", []):
        if key.lower() == TRACE_HEADER:
            candidate = value.decode("latin-1")
            if TRACE_ID_PATTERN.fullmatch(candidate):
                return candidate
            return None
    return None


class TraceIdMiddleware:
    """Assign a request trace id and echo it on every response.

    Registered last so it wraps every other middleware: error handlers and the
    audit middleware observe the same id that the client receives.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(
        self, scope: Scope, receive: Receive, send: Send
    ) -> None:
        if scope["type"] not in {"http", "websocket"}:
            await self.app(scope, receive, send)
            return

        trace_id = _incoming_trace_id(scope) or uuid.uuid4().hex
        scope.setdefault("state", {})["trace_id"] = trace_id

        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        header_value = trace_id.encode("latin-1")

        async def send_with_trace(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = [
                    (key, value)
                    for key, value in message.get("headers", [])
                    if key.lower() != TRACE_HEADER
                ]
                headers.append((TRACE_HEADER, header_value))
                message = {**message, "headers": headers}
            await send(message)

        await self.app(scope, receive, send_with_trace)
