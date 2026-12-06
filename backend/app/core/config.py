"""Settings loaded from environment variables (and `backend/.env` in development).

Secrets are `SecretStr` so they never appear in reprs or logs. Nothing here has a
real credential as a default.
"""

from functools import lru_cache
from typing import Annotated, Literal
from urllib.parse import urlsplit

from pydantic import AliasChoices, Field, SecretStr, ValidationError, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

LOCAL_MAIL_HOSTS = ("localhost", "127.0.0.1", "::1", "mailpit")
LOCAL_MAIL_DOMAINS = ("localhost", ".local", ".test", ".invalid", "example.com", "example.org")


def _jwt_payload(token: str) -> str:
    """Decoded middle part of a JWT-shaped key ("" otherwise), only to spot a service_role key."""
    import base64

    parts = token.split(".")
    if len(parts) != 3:
        return ""
    try:
        return base64.urlsafe_b64decode(parts[1] + "=" * (-len(parts[1]) % 4)).decode(errors="ignore")
    except ValueError:
        return ""


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_env: Literal["development", "test", "production"] = "development"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"

    # Required, no default: postgresql+psycopg://<user>:<password>@<host>:5432/<db>
    database_url: SecretStr
    database_pool_size: int = Field(5, ge=1, le=50)
    database_echo: bool = False

    redis_url: SecretStr = SecretStr("redis://127.0.0.1:6379/0")

    # Comma separated, e.g. "http://localhost:3000,https://caption-access.app"
    # CORS_ALLOWED_ORIGINS (or the older CORS_ORIGINS). Credentialed requests need exact origins.
    cors_origins: Annotated[list[str], NoDecode] = Field(
        ["http://localhost:3000"],
        validation_alias=AliasChoices("cors_allowed_origins", "cors_origins"),
    )

    docs_enabled: bool = True
    # Login/signup/email request limits (Redis). May be turned off for local development only.
    rate_limit_enabled: bool = True

    # --- Authentication (self-hosted) ---
    # HMAC key for access tokens. At least 32 characters; generate with `python -c "import secrets;
    # print(secrets.token_urlsafe(48))"`. Unset -> auth endpoints answer 503 "auth_not_configured".
    jwt_secret_key: SecretStr | None = None
    jwt_algorithm: Literal["HS256", "HS384", "HS512"] = "HS256"
    jwt_leeway_seconds: int = Field(30, ge=0, le=300)
    access_token_expire_minutes: int = Field(15, ge=1, le=120)
    refresh_token_expire_days: int = Field(14, ge=1, le=90)
    email_verification_expire_hours: int = Field(24, ge=1, le=168)
    password_reset_expire_minutes: int = Field(30, ge=5, le=240)
    # Unset -> Secure cookies only in production. Production always forces Secure.
    cookie_secure: bool | None = None
    cookie_samesite: Literal["lax", "strict"] = "lax"
    # Frontend base URL used in email links, e.g. https://caption-access.app
    app_base_url: str = "http://localhost:3000"

    # --- Email ---
    # mailpit: local dev inbox (MAILPIT_HOST). smtp: the SMTP server below (Naver, Mailjet, SES...).
    # outbox: .eml files (dev). disabled: nothing sent. Unset: smtp in production / when SMTP_HOST
    # is set, otherwise outbox or disabled. Production accepts only smtp and never falls back.
    mail_provider: Literal["mailpit", "smtp", "outbox", "disabled"] | None = None
    mailpit_host: str = "mailpit"
    mailpit_port: int = Field(1025, ge=1, le=65535)
    smtp_host: str | None = None
    smtp_port: int = Field(587, ge=1, le=65535)
    smtp_user: str | None = None
    smtp_password: SecretStr | None = None
    smtp_from_email: str | None = None
    smtp_starttls: bool = True
    # Implicit TLS from the first byte (usually port 465). Port 465 turns it on automatically.
    smtp_ssl: bool = False
    # Shown as the sender name: "Caption Access <no-reply@your-domain>".
    smtp_from_name: str = "Caption Access"
    smtp_reply_to: str | None = None
    smtp_timeout_seconds: int = Field(15, ge=3, le=120)
    # Send through the Celery worker with retries (unset: on in production, off in development).
    mail_via_worker: bool | None = None
    # Development only: with no SMTP_HOST, emails are written here as .eml files instead of sent.
    mail_outbox_dir: str | None = None
    # Who sends the verification and password-reset emails. mail: MAIL_PROVIDER above (default).
    # supabase: an existing Supabase project's Auth (docs/email.md). Accounts, passwords and sessions
    # stay here; Supabase only emails the link. Its built-in service delivers only to the project's
    # team members, 2 emails/hour. Every other email (password changed, ...) keeps MAIL_PROVIDER.
    auth_email_provider: Literal["mail", "supabase"] = "mail"
    supabase_url: str | None = None
    # Publishable (or legacy anon) key only: a secret/service key is refused.
    supabase_publishable_key: SecretStr | None = None

    # --- File storage ---
    # "local": files under STORAGE_PATH (a Docker volume in development). "s3": any S3-compatible store.
    storage_provider: Literal["local", "s3"] = "local"
    storage_path: str = "/data/storage"
    s3_bucket: str | None = None
    s3_endpoint_url: str | None = None  # e.g. https://<account>.r2.cloudflarestorage.com; empty = AWS
    s3_region: str | None = None
    s3_access_key_id: str | None = None
    s3_secret_access_key: SecretStr | None = None
    max_upload_mb: int = Field(500, ge=1, le=10_240)
    download_url_expire_seconds: int = Field(300, ge=30, le=3600)
    # Uploaded media are deleted after this many days (media_assets.expires_at).
    media_retention_days: int = Field(7, ge=1, le=365)

    # --- AI processing ---
    # "none": no speech-recognition provider; job requests answer 503 "ai_unavailable".
    # "whisper": local faster-whisper (docs/AI_SYSTEM.md). Models live in AI_MODEL_DIR.
    ai_provider: Literal["none", "whisper"] = "none"
    ai_model_dir: str = "/models"
    whisper_model: Literal["tiny", "base", "small", "medium", "large-v3", "large-v3-turbo"] = "small"
    whisper_device: Literal["cpu", "cuda", "auto"] = "cpu"
    whisper_compute_type: Literal["int8", "int8_float16", "float16", "float32"] = "int8"
    whisper_cpu_threads: int = Field(4, ge=1, le=64)
    # Speaker diarization (sherpa-onnx). "none" turns the feature off.
    diarization_provider: Literal["none", "sherpa-onnx"] = "none"
    # 3dspeaker-eres2net-base: Apache-2.0. wespeaker-resnet34: VoxCeleb research terms, test use only.
    diarization_embedding: Literal["3dspeaker-eres2net-base", "wespeaker-resnet34"] = "3dspeaker-eres2net-base"
    # Clustering distance threshold: lower -> more speakers. -1 speakers = estimate automatically.
    # 0.6 measured best for 3dspeaker on the STEP 02 test set (docs/AI_SYSTEM.md); small set, re-check on real data.
    diarization_threshold: float = Field(0.6, gt=0, lt=2)
    diarization_num_speakers: int = Field(-1, ge=-1, le=20)
    diarization_threads: int = Field(2, ge=1, le=32)
    # Sound-event captions (CED-tiny via sherpa-onnx, Apache-2.0). "none" turns the feature off.
    sound_provider: Literal["none", "ced-tiny", "ced-mini"] = "none"
    # Detect from this model score; below SOUND_REVIEW_BELOW the caption is marked for review.
    sound_threshold: float = Field(0.2, gt=0, lt=1)
    sound_review_below: float = Field(0.45, gt=0, le=1)
    sound_threads: int = Field(2, ge=1, le=32)
    # Music captions reuse the sound model's scores (no extra model); off when SOUND_PROVIDER=none.
    # Defaults measured on the STEP 04 test set (docs/AI_SYSTEM.md).
    music_threshold: float = Field(0.3, gt=0, lt=1)
    music_review_below: float = Field(0.5, gt=0, le=1)
    music_min_seconds: float = Field(3.0, ge=0, le=60)
    music_merge_gap: float = Field(1.5, ge=0, le=30)
    # CC caption quality checks (same defaults as the studio, lib/studio/quality.ts). Reading speed in
    # characters per second without spaces/punctuation; characters per cue (two lines).
    caption_min_duration: float = Field(0.7, gt=0, le=10)
    caption_max_duration: float = Field(7.0, gt=0, le=60)
    caption_max_cps_ko: float = Field(12.0, gt=0, le=60)
    caption_max_cps_en: float = Field(17.0, gt=0, le=60)
    caption_max_chars_ko: int = Field(32, ge=1, le=500)
    caption_max_chars_en: int = Field(84, ge=1, le=500)
    # Hard stop for one job's AI stages (the worker marks the job failed with ai_timeout).
    ai_job_timeout_seconds: int = Field(2 * 60 * 60, ge=60, le=24 * 60 * 60)
    # Monthly AI processing allowance per user in seconds. Unset = no limit enforced
    # (plan quotas are not decided yet; the reserve/settle bookkeeping runs either way).
    ai_monthly_limit_seconds: int | None = Field(None, ge=0)
    # Longest media one AI job accepts. 30 min: verified up to 60 min, which used 93% of the worker's
    # 2,560 MiB limit (docs/STEP_07_REPORT.md). Longer files fail with media_too_long before any usage is reserved.
    ai_max_media_seconds: int = Field(30 * 60, ge=60, le=24 * 60 * 60)
    # A processing job whose heartbeat is older than this is treated as a dead worker.
    ai_stale_after_seconds: int = Field(15 * 60, ge=60, le=6 * 60 * 60)
    # A job queued longer than this is checked against the broker; resent only if its message is gone.
    ai_queued_stale_after_seconds: int = Field(15 * 60, ge=60, le=24 * 60 * 60)
    ffmpeg_timeout_seconds: int = Field(30 * 60, ge=10, le=6 * 60 * 60)

    # Versions of the documents a user agrees to at signup (bump when the text changes).
    terms_version: str = "2026-11-01"
    privacy_version: str = "2026-11-01"
    # Version of the AI audio/video upload notice (ai_audio_upload / ai_video_upload consents).
    upload_consent_version: str = "2026-11-01"

    @field_validator("database_url")
    @classmethod
    def _database_url(cls, value: SecretStr) -> SecretStr:
        url = value.get_secret_value().strip()
        if not url:
            raise ValueError("DATABASE_URL이 비어 있습니다.")
        if not url.startswith(("postgresql://", "postgresql+psycopg://")):
            raise ValueError("DATABASE_URL은 postgresql:// 또는 postgresql+psycopg:// 로 시작해야 합니다.")
        return SecretStr(url)

    @field_validator(
        "ai_monthly_limit_seconds", "mail_via_worker", "mail_provider", "auth_email_provider", mode="before"
    )
    @classmethod
    def _blank_limit(cls, value: object) -> object:
        return None if isinstance(value, str) and not value.strip() else value

    @field_validator("supabase_url", mode="before")
    @classmethod
    def _supabase_url(cls, value: object) -> object:
        if not isinstance(value, str) or not value.strip():
            return None
        url = value.strip().rstrip("/")
        parts = urlsplit(url)
        if parts.scheme != "https" or not parts.hostname or parts.path or parts.query:
            raise ValueError("SUPABASE_URL은 https://<프로젝트>.supabase.co 형식이어야 합니다.")
        return url

    @field_validator("supabase_publishable_key", mode="before")
    @classmethod
    def _supabase_key(cls, value: object) -> object:
        raw = value.get_secret_value() if isinstance(value, SecretStr) else value
        if not isinstance(raw, str) or not raw.strip():
            return None
        if raw.strip().startswith("sb_secret_") or '"service_role"' in _jwt_payload(raw.strip()):
            raise ValueError("SUPABASE_PUBLISHABLE_KEY에는 공개 키만 넣을 수 있습니다(서버용 secret 키 금지).")
        return raw.strip()

    @model_validator(mode="after")
    def _check_supabase(self) -> "Settings":
        if self.auth_email_provider == "supabase" and not (self.supabase_url and self.supabase_publishable_key):
            raise ValueError("AUTH_EMAIL_PROVIDER=supabase에는 SUPABASE_URL과 SUPABASE_PUBLISHABLE_KEY가 필요합니다.")
        return self

    @property
    def supabase_auth_email(self) -> bool:
        return self.auth_email_provider == "supabase"

    @field_validator("jwt_secret_key")
    @classmethod
    def _jwt_secret(cls, value: SecretStr | None) -> SecretStr | None:
        if value is None or not value.get_secret_value().strip():
            return None
        if len(value.get_secret_value()) < 32:
            raise ValueError("JWT_SECRET_KEY는 32자 이상이어야 합니다.")
        return value

    @field_validator("app_base_url")
    @classmethod
    def _app_base_url(cls, value: str) -> str:
        value = value.strip().rstrip("/")
        if not value.startswith(("http://", "https://")):
            raise ValueError("APP_BASE_URL은 http:// 또는 https:// 로 시작해야 합니다.")
        return value

    @field_validator(
        "smtp_host",
        "smtp_user",
        "smtp_from_email",
        "smtp_reply_to",
        "mail_outbox_dir",
        "s3_bucket",
        "s3_endpoint_url",
        "s3_region",
        "s3_access_key_id",
    )
    @classmethod
    def _blank_is_none(cls, value: str | None) -> str | None:
        return value.strip() if value and value.strip() else None

    @model_validator(mode="after")
    def _storage_rules(self) -> "Settings":
        if self.storage_provider == "s3" and not self.s3_bucket:
            raise ValueError("STORAGE_PROVIDER=s3에는 S3_BUCKET이 필요합니다.")
        if self.s3_endpoint_url and not self.s3_endpoint_url.startswith("https://") and self.is_production:
            raise ValueError("운영 환경의 S3_ENDPOINT_URL은 https여야 합니다.")
        return self

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024

    @property
    def auth_configured(self) -> bool:
        return self.jwt_secret_key is not None

    @property
    def secure_cookies(self) -> bool:
        return True if self.is_production else bool(self.cookie_secure)

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _split_origins(cls, value: object) -> object:
        if isinstance(value, str):
            return [origin.strip().rstrip("/") for origin in value.split(",") if origin.strip()]
        return value

    @field_validator("cors_origins")
    @classmethod
    def _no_wildcard(cls, origins: list[str]) -> list[str]:
        for origin in origins:
            if origin == "*" or "*" in origin:
                raise ValueError("CORS_ORIGINS에 와일드카드(*)를 쓸 수 없습니다. 허용할 출처를 정확히 적어 주세요.")
            if not origin.startswith(("http://", "https://")):
                raise ValueError(f"CORS 출처는 http:// 또는 https://로 시작해야 합니다: {origin}")
        return origins

    @model_validator(mode="after")
    def _production_rules(self) -> "Settings":
        if self.app_env == "production":
            insecure = [o for o in self.cors_origins if o.startswith("http://")]
            if insecure:
                raise ValueError(f"운영 환경의 CORS 출처는 https만 허용합니다: {insecure}")
            if self.jwt_secret_key is None:
                raise ValueError("운영 환경에서는 JWT_SECRET_KEY가 필요합니다.")
            if not self.rate_limit_enabled:
                raise ValueError("운영 환경에서는 RATE_LIMIT_ENABLED=false를 쓸 수 없습니다.")
            if self.cookie_secure is False:
                raise ValueError("운영 환경에서는 COOKIE_SECURE=false를 쓸 수 없습니다.")
            if (urlsplit(self.app_base_url).hostname or "").lower() in ("localhost", "127.0.0.1", "::1"):
                raise ValueError("운영 환경의 APP_BASE_URL에 localhost를 쓸 수 없습니다(메일 링크에 들어갑니다).")
            if not self.app_base_url.startswith("https://"):
                raise ValueError("운영 환경의 APP_BASE_URL은 https여야 합니다.")
            self._check_production_mail()
        return self

    def _check_production_mail(self) -> None:
        """Production must deliver real email over an encrypted, authenticated connection."""
        if self.mail_provider not in (None, "smtp"):
            raise ValueError("운영 환경에서는 MAIL_PROVIDER=smtp만 쓸 수 있습니다(개발용 메일함으로 보내지 않음).")
        if not self.smtp_host:
            raise ValueError("운영 환경에서는 SMTP_HOST가 필요합니다(가입 인증·비밀번호 재설정 메일).")
        if self.smtp_host.lower() in LOCAL_MAIL_HOSTS:
            raise ValueError("운영 환경의 SMTP_HOST에 로컬 개발용 메일 서버를 쓸 수 없습니다.")
        if not self.smtp_use_ssl and not self.smtp_starttls:
            raise ValueError("운영 환경의 SMTP는 암호화가 필요합니다(SMTP_PORT=465 또는 SMTP_STARTTLS=true).")
        if not (self.smtp_user and self.smtp_password):
            raise ValueError("운영 환경에서는 SMTP_USER와 SMTP_PASSWORD가 필요합니다.")
        sender = self.smtp_from_email or ""
        domain = sender.rpartition("@")[2].lower()
        if "@" not in sender or not domain or domain.endswith(LOCAL_MAIL_DOMAINS):
            raise ValueError("운영 환경에서는 실제 도메인의 SMTP_FROM_EMAIL이 필요합니다(예: no-reply@your-domain).")

    @property
    def smtp_use_ssl(self) -> bool:
        return self.smtp_ssl or self.smtp_port == 465

    @property
    def effective_mail_provider(self) -> str:
        if self.mail_provider:
            return self.mail_provider
        if self.smtp_host or self.is_production:
            return "smtp"
        return "outbox" if self.mail_outbox_dir else "disabled"

    @property
    def queue_mail(self) -> bool:
        return self.is_production if self.mail_via_worker is None else self.mail_via_worker

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"


class ConfigError(RuntimeError):
    """Settings could not be loaded. The message names fields only, never their values."""


@lru_cache
def get_settings() -> Settings:
    try:
        return Settings()  # type: ignore[call-arg]  # required fields come from the environment
    except ValidationError as exc:
        missing = sorted({str(e["loc"][0]).upper() for e in exc.errors() if e["type"] == "missing"})
        invalid = [f"{str(e['loc'][0]).upper()}: {e['msg']}" for e in exc.errors() if e["type"] != "missing"]
        lines = ["백엔드 환경변수 설정 오류."]
        if missing:
            lines.append(f"필수 환경변수가 없습니다: {', '.join(missing)}")
        lines += invalid
        lines.append("backend/.env.example 을 참고해 backend/.env 또는 컨테이너 환경변수에 설정하세요.")
        # `from None`: pydantic's own message echoes input values, which may include secrets.
        raise ConfigError("\n".join(lines)) from None
