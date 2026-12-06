"""Logging with request IDs and personal-data masking.

Emails, bearer tokens, JWTs and passwords in DSNs are redacted before a record is
written, so accidental `logger.info(user.email)` calls don't leak personal data.
"""

import logging
import re
import sys

from app.core.request_context import get_request_id

_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"(?i)bearer\s+[A-Za-z0-9._~+/=-]+"), "Bearer [REDACTED]"),
    (re.compile(r"\beyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\b"), "[REDACTED_JWT]"),
    (re.compile(r"\bsb_(?:secret|publishable)_[A-Za-z0-9_-]+"), "[REDACTED_KEY]"),  # pasted third-party keys
    (re.compile(r"(://[^:/@\s]+:)[^@\s]+@"), r"\1[REDACTED]@"),
    (re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"), "[REDACTED_EMAIL]"),
    # One-time link values inside URLs, also URL-encoded (e.g. a redirect_to carrying ?rid=...).
    (
        re.compile(
            r"(?i)((?:[?&#\s]|%3F|%26|%23)(?:rid|code|token|code_verifier|token_hash)(?:=|%3D))[A-Za-z0-9_-]{16,}"
        ),
        r"\1[REDACTED]",
    ),
]


def mask_sensitive(text: str) -> str:
    for pattern, replacement in _PATTERNS:
        text = pattern.sub(replacement, text)
    return text


class RequestContextFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = get_request_id() or "-"
        return True


class MaskingFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        return mask_sensitive(super().format(record))


def configure_logging(level: str = "INFO") -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.addFilter(RequestContextFilter())
    handler.setFormatter(MaskingFormatter("%(asctime)s %(levelname)s [%(request_id)s] %(name)s: %(message)s"))

    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(level)
    # uvicorn installs its own handlers; route them through ours.
    for name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        logger = logging.getLogger(name)
        logger.handlers = []
        logger.propagate = True


class _MaskingWrapper(logging.Formatter):
    """Masks the output of another formatter (Celery's own, which knows the task fields)."""

    def __init__(self, inner: logging.Formatter) -> None:
        super().__init__()
        self._inner = inner

    def format(self, record: logging.LogRecord) -> str:
        return mask_sensitive(self._inner.format(record))


def mask_handlers(logger: logging.Logger) -> None:
    """Applies the same masking to handlers someone else installed (Celery worker and beat)."""
    for handler in logger.handlers:
        if not isinstance(handler.formatter, MaskingFormatter | _MaskingWrapper):
            handler.setFormatter(_MaskingWrapper(handler.formatter or logging.Formatter()))
