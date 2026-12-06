"""Account use cases: profile, consent records, account deletion."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import AppError, NotFoundError
from app.core.security import AuthUser
from app.models import User
from app.repositories import account as repo
from app.schemas.account import (
    ConsentCreate,
    ConsentRecordOut,
    ConsentStatus,
    ConsentSummary,
    MeResponse,
    MeUpdate,
)


def _profile_or_404(db: Session, user: AuthUser):  # noqa: ANN202
    profile = repo.get_profile(db, user.id)
    if profile is None:
        # Registration creates it; missing means the account was deleted meanwhile.
        raise NotFoundError("계정을 찾을 수 없어요. 다시 로그인해 주세요.")
    return profile


def get_me(db: Session, user: AuthUser, settings: Settings) -> MeResponse:
    profile = _profile_or_404(db, user)
    account = db.execute(select(User.email, User.email_verified_at).where(User.id == user.id)).one()
    latest = repo.latest_consents(db, user.id)
    summary = ConsentSummary(
        **{
            kind: ConsentStatus(granted=r.granted, document_version=r.document_version, recorded_at=r.created_at)
            for kind, r in latest.items()
        }
    )
    required = {"terms": settings.terms_version, "privacy": settings.privacy_version}
    pending = [
        kind
        for kind, version in required.items()
        if not (latest.get(kind) and latest[kind].granted and latest[kind].document_version == version)
    ]
    return MeResponse(
        id=profile.id,
        email=account.email,
        email_verified=account.email_verified_at is not None,
        display_name=profile.display_name,
        locale=profile.locale,
        created_at=profile.created_at,
        consents=summary,
        pending_consents=pending,  # type: ignore[arg-type]
    )


def update_me(db: Session, user: AuthUser, patch: MeUpdate, settings: Settings) -> MeResponse:
    profile = _profile_or_404(db, user)
    changes = patch.model_dump(exclude_unset=True, exclude_none=True)
    for key, value in changes.items():
        setattr(profile, key, value)
    db.flush()
    return get_me(db, user, settings)


def record_consent(
    db: Session, user: AuthUser, body: ConsentCreate, settings: Settings, user_agent: str | None
) -> ConsentRecordOut:
    current = {
        "terms": settings.terms_version,
        "privacy": settings.privacy_version,
        "ai_audio_upload": settings.upload_consent_version,
        "ai_video_upload": settings.upload_consent_version,
    }.get(body.consent_type)
    if current is not None and body.granted and body.document_version != current:
        raise AppError(409, "outdated_document", "약관이 새로 바뀌었어요. 화면을 새로 고친 뒤 다시 확인해 주세요.")
    record = repo.add_consent(
        db,
        user.id,
        body.consent_type,
        body.document_version,
        body.granted,
        context={"source": "api"},
        user_agent=user_agent[:512] if user_agent else None,
    )
    return ConsentRecordOut.model_validate(record)


def list_consents(db: Session, user: AuthUser) -> list[ConsentRecordOut]:
    return [ConsentRecordOut.model_validate(r) for r in repo.list_consents(db, user.id)]
