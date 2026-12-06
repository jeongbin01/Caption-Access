import pytest
from pydantic import ValidationError

from app.core.config import Settings


def test_parses_comma_separated_origins(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CORS_ORIGINS", "http://localhost:3000, https://caption-access.app/ ")
    assert Settings().cors_origins == ["http://localhost:3000", "https://caption-access.app"]


@pytest.mark.parametrize("origins", [["*"], ["https://*.example.com"], ["localhost:3000"]])
def test_rejects_unsafe_origins(origins: list[str]) -> None:
    with pytest.raises(ValidationError):
        Settings(cors_origins=origins)


def test_production_requires_https_origins() -> None:
    with pytest.raises(ValidationError):
        Settings(app_env="production", cors_origins=["http://caption-access.app"])
    prod = Settings(
        app_env="production",
        cors_origins=["https://caption-access.app"],
        app_base_url="https://caption-access.app",
        jwt_secret_key="x" * 40,
        smtp_host="smtp.mail-provider.com",
        smtp_user="apikey",
        smtp_password="p" * 20,  # type: ignore[arg-type]
        smtp_from_email="no-reply@caption-access.app",
    )
    assert prod.is_production and prod.queue_mail


def test_secrets_are_hidden_in_repr() -> None:
    settings = Settings(database_url="postgresql+psycopg://u:topsecret@db/x")
    assert "topsecret" not in repr(settings)
    assert settings.database_url.get_secret_value().endswith("@db/x")


def test_docs_can_be_disabled() -> None:
    from fastapi.testclient import TestClient

    from tests.conftest import build_app

    client = TestClient(build_app(docs_enabled=False))
    assert client.get("/api/v1/openapi.json").status_code == 404
    assert client.get("/api/docs").status_code == 404


def test_openapi_is_served_when_enabled() -> None:
    from fastapi.testclient import TestClient

    from tests.conftest import build_app

    client = TestClient(build_app())
    spec = client.get("/api/v1/openapi.json").json()
    assert spec["info"]["title"] == "Caption Access API"
    assert "/api/v1/health/ready" in spec["paths"]
    assert client.get("/api/docs").status_code == 200


def test_database_url_is_required(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.core.config import ConfigError, get_settings

    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("SMTP_PASSWORD", "smtp_secret_should_not_leak")
    monkeypatch.chdir("/")  # no backend/.env to fall back on
    get_settings.cache_clear()
    try:
        with pytest.raises(ConfigError) as info:
            get_settings()
    finally:
        get_settings.cache_clear()
    assert "DATABASE_URL" in str(info.value)
    assert "smtp_secret_should_not_leak" not in str(info.value)


@pytest.mark.parametrize("url", ["", "   ", "mysql://u:p@db/x"])
def test_database_url_rejects_blank_or_foreign(url: str) -> None:
    with pytest.raises(ValidationError):
        Settings(database_url=url)
