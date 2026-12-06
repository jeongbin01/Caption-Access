import logging

import pytest

from app.core.logging import MaskingFormatter, RequestContextFilter, mask_sensitive
from app.core.request_context import request_id_var


@pytest.mark.parametrize(
    ("raw", "leak"),
    [
        ("login user@example.com failed", "user@example.com"),
        ("Authorization: Bearer abc.def-ghi", "abc.def-ghi"),
        ("token eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxIn0.c2lnbmF0dXJl", "eyJhbGciOiJIUzI1NiJ9"),
        ("key sb_secret_AbC123", "sb_secret_AbC123"),
        ("dsn postgresql://caption:pa55word@db:5432/x", "pa55word"),
        ("POST /signup?redirect_to=http%3A%2F%2Fx%2Fv%3Frid%3DAbCdEfGhIjKlMnOpQrStUv", "AbCdEfGhIjKlMnOpQrStUv"),
        ("GET /auth/verify-email?rid=AbCdEfGhIjKlMnOpQrStUv&code=0b6f3c1e-2a4d", "AbCdEfGhIjKlMnOpQrStUv"),
    ],
)
def test_masks_personal_data_and_secrets(raw: str, leak: str) -> None:
    assert leak not in mask_sensitive(raw)


def test_plain_text_is_unchanged() -> None:
    assert mask_sensitive("자막 3000개 저장 완료") == "자막 3000개 저장 완료"


def test_log_record_includes_request_id_and_is_masked() -> None:
    record = logging.LogRecord("t", logging.INFO, __file__, 1, "hello %s", ("a@b.co",), None)
    token = request_id_var.set("req-12345678")
    try:
        RequestContextFilter().filter(record)
    finally:
        request_id_var.reset(token)
    line = MaskingFormatter("[%(request_id)s] %(message)s").format(record)
    assert line == "[req-12345678] hello [REDACTED_EMAIL]"


def test_celery_handlers_are_masked_too(capsys) -> None:  # noqa: ANN001
    """STEP 08: Celery installs its own handlers; they must mask like the API's."""
    from app.core.logging import mask_handlers

    log = logging.getLogger("test.celery.masking")
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("[task] %(message)s"))
    log.handlers = [handler]
    log.propagate = False
    mask_handlers(log)
    mask_handlers(log)  # idempotent
    log.warning("send failed to someone@example.com with Bearer abc.def and redis://u:pw@host/0")
    err = capsys.readouterr().err
    assert err.startswith("[task] ") and "someone@example.com" not in err and "pw@" not in err and "abc.def" not in err
