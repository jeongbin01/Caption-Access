"""Profile and consent queries. Run on a user-scoped session (RLS on), and still filter
by the verified user id explicitly."""

import uuid

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session

from app.models import ConsentRecord, Profile


def get_profile(db: Session, user_id: uuid.UUID) -> Profile | None:
    return db.execute(select(Profile).where(Profile.id == user_id)).scalar_one_or_none()


def latest_consents(db: Session, user_id: uuid.UUID) -> dict[str, ConsentRecord]:
    rows = (
        db.execute(
            select(ConsentRecord)
            .where(ConsentRecord.user_id == user_id)
            .order_by(ConsentRecord.consent_type, ConsentRecord.created_at.desc(), ConsentRecord.id.desc())
            .ext(distinct_on(ConsentRecord.consent_type))
        )
        .scalars()
        .all()
    )
    return {row.consent_type: row for row in rows}


def list_consents(db: Session, user_id: uuid.UUID, limit: int = 100) -> list[ConsentRecord]:
    stmt = (
        select(ConsentRecord)
        .where(ConsentRecord.user_id == user_id)
        .order_by(ConsentRecord.created_at.desc(), ConsentRecord.id.desc())
        .limit(limit)
    )
    return list(db.execute(stmt).scalars())


def add_consent(
    db: Session,
    user_id: uuid.UUID,
    consent_type: str,
    document_version: str,
    granted: bool,
    context: dict,
    user_agent: str | None,
) -> ConsentRecord:
    record = ConsentRecord(
        user_id=user_id,
        consent_type=consent_type,
        document_version=document_version,
        granted=granted,
        context=context,
        user_agent=user_agent,
    )
    db.add(record)
    db.flush()
    db.refresh(record)
    return record
