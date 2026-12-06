"""Request ID context.

Each request gets an ID (the caller's `X-Request-ID` when it is well formed, otherwise
a new UUID). It is returned in the response header, attached to every log line and
included in error bodies so a user report can be traced to server logs.
"""

import re
import uuid
from contextvars import ContextVar

REQUEST_ID_HEADER = "X-Request-ID"
_VALID_ID = re.compile(r"^[A-Za-z0-9._-]{8,64}$")

request_id_var: ContextVar[str | None] = ContextVar("request_id", default=None)


def get_request_id() -> str | None:
    return request_id_var.get()


def resolve_request_id(incoming: str | None) -> str:
    """Trust an incoming ID only if it is short and harmless (no log injection)."""
    if incoming and _VALID_ID.fullmatch(incoming):
        return incoming
    return uuid.uuid4().hex
