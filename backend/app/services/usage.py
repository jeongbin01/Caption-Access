"""AI usage bookkeeping: reserve -> settle (success) or release (failure / cancel).

One row per (job, feature) — the UNIQUE constraint means a retried job updates its own
reservation instead of charging twice. Reservations are serialized per user with a
transaction-scoped advisory lock so two jobs can't both squeeze under the monthly limit.
"""

import math
import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.models import UsageRecord


class QuotaExceededError(AppError):
    def __init__(self) -> None:
        super().__init__(
            402, "quota_exceeded", "이번 달 AI 사용량을 모두 썼어요. 다음 달에 다시 이용하거나 요금제를 확인해 주세요."
        )


def period_of(now: datetime | None = None) -> date:
    now = now or datetime.now(UTC)
    return date(now.year, now.month, 1)


def billable_seconds(duration: float) -> int:
    """Whole seconds, rounded up (a 0.2 s clip still counts as 1 s)."""
    return max(1, math.ceil(duration))


def _used(db: Session, owner_id: uuid.UUID, period: date, exclude_job: uuid.UUID | None = None) -> int:
    query = select(func.coalesce(func.sum(UsageRecord.quantity_seconds), 0)).where(
        UsageRecord.owner_id == owner_id,
        UsageRecord.period_month == period,
        UsageRecord.status.in_(("reserved", "settled")),
    )
    if exclude_job is not None:
        query = query.where(UsageRecord.job_id.is_distinct_from(exclude_job))
    return int(db.execute(query).scalar_one())


def reserve(
    db: Session,
    owner_id: uuid.UUID,
    job_id: uuid.UUID,
    features: list[str],
    seconds: int,
    limit_seconds: int | None,
    now: datetime | None = None,
) -> None:
    """Holds `seconds` per feature for this job; raises QuotaExceededError over the limit."""
    period = period_of(now)
    db.execute(select(func.pg_advisory_xact_lock(func.hashtext(f"usage:{owner_id}"))))
    if limit_seconds is not None and _used(db, owner_id, period, job_id) + seconds * len(features) > limit_seconds:
        raise QuotaExceededError()
    for feature in features:
        stmt = insert(UsageRecord).values(
            owner_id=owner_id,
            job_id=job_id,
            feature=feature,
            quantity_seconds=seconds,
            status="reserved",
            period_month=period,
        )
        db.execute(
            stmt.on_conflict_do_update(
                constraint="uq_usage_records_job_feature",
                set_={"quantity_seconds": seconds, "status": "reserved", "settled_at": None, "period_month": period},
                where=UsageRecord.status != "settled",  # never re-open a settled charge
            )
        )


def settle(db: Session, job_id: uuid.UUID, now: datetime | None = None) -> int:
    result = db.execute(
        update(UsageRecord)
        .where(UsageRecord.job_id == job_id, UsageRecord.status == "reserved")
        .values(status="settled", settled_at=now or datetime.now(UTC))
    )
    return result.rowcount or 0


def release(db: Session, job_id: uuid.UUID, features: list[str] | None = None) -> int:
    """Failed or canceled jobs (or failed stages, with `features`) are not charged."""
    query = update(UsageRecord).where(UsageRecord.job_id == job_id, UsageRecord.status == "reserved")
    if features is not None:
        query = query.where(UsageRecord.feature.in_(features))
    result = db.execute(query.values(status="released"))
    return result.rowcount or 0


@dataclass(frozen=True)
class MonthlyUsage:
    period_month: date
    reserved_seconds: int
    settled_seconds: int
    limit_seconds: int | None


def monthly_usage(
    db: Session, owner_id: uuid.UUID, limit_seconds: int | None, now: datetime | None = None
) -> MonthlyUsage:
    period = period_of(now)
    rows = db.execute(
        select(UsageRecord.status, func.coalesce(func.sum(UsageRecord.quantity_seconds), 0))
        .where(UsageRecord.owner_id == owner_id, UsageRecord.period_month == period)
        .group_by(UsageRecord.status)
    ).all()
    totals = {status: int(total) for status, total in rows}
    return MonthlyUsage(period, totals.get("reserved", 0), totals.get("settled", 0), limit_seconds)
