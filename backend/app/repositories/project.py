"""Project / track / cue queries. Always filtered by the verified owner id (and RLS on top)."""

import uuid
from collections.abc import Iterable, Sequence
from typing import Any

from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.models import CaptionCue, CaptionTrack, Project

CHUNK = 1000  # rows per multi-row INSERT (Postgres has a 65535 parameter limit)


def _cue_count(track_id_col) -> Any:  # noqa: ANN001
    return select(func.count()).select_from(CaptionCue).where(CaptionCue.track_id == track_id_col).scalar_subquery()


def list_projects(db: Session, owner: uuid.UUID, limit: int, offset: int) -> tuple[list[tuple], int]:
    primary = (
        select(CaptionTrack.id, CaptionTrack.project_id)
        .where(CaptionTrack.owner_id == owner, CaptionTrack.is_primary.is_(True))
        .subquery()
    )
    stmt = (
        select(Project, primary.c.id, func.coalesce(_cue_count(primary.c.id), 0))
        .outerjoin(primary, primary.c.project_id == Project.id)
        .where(Project.owner_id == owner)
        .order_by(Project.updated_at.desc(), Project.id)
        .limit(limit)
        .offset(offset)
    )
    rows = [tuple(r) for r in db.execute(stmt).all()]
    total = db.execute(select(func.count()).select_from(Project).where(Project.owner_id == owner)).scalar_one()
    return rows, total


def get_project(db: Session, owner: uuid.UUID, project_id: uuid.UUID, *, for_update: bool = False) -> Project | None:
    stmt = select(Project).where(Project.id == project_id, Project.owner_id == owner)
    if for_update:
        stmt = stmt.with_for_update()
    return db.execute(stmt).scalar_one_or_none()


def get_track(db: Session, owner: uuid.UUID, track_id: uuid.UUID) -> CaptionTrack | None:
    stmt = select(CaptionTrack).where(CaptionTrack.id == track_id, CaptionTrack.owner_id == owner)
    return db.execute(stmt).scalar_one_or_none()


def primary_track(db: Session, owner: uuid.UUID, project_id: uuid.UUID) -> CaptionTrack | None:
    stmt = select(CaptionTrack).where(
        CaptionTrack.project_id == project_id, CaptionTrack.owner_id == owner, CaptionTrack.is_primary.is_(True)
    )
    return db.execute(stmt).scalar_one_or_none()


def list_tracks(db: Session, owner: uuid.UUID, project_id: uuid.UUID) -> list[tuple[CaptionTrack, int]]:
    stmt = (
        select(CaptionTrack, _cue_count(CaptionTrack.id))
        .where(CaptionTrack.project_id == project_id, CaptionTrack.owner_id == owner)
        .order_by(CaptionTrack.is_primary.desc(), CaptionTrack.created_at)
    )
    return [(t, n) for t, n in db.execute(stmt).all()]


def count_cues(db: Session, track_id: uuid.UUID) -> int:
    return db.execute(select(func.count()).select_from(CaptionCue).where(CaptionCue.track_id == track_id)).scalar_one()


def list_cues(db: Session, owner: uuid.UUID, track_id: uuid.UUID) -> Sequence[CaptionCue]:
    stmt = (
        select(CaptionCue)
        .where(CaptionCue.track_id == track_id, CaptionCue.owner_id == owner)
        .order_by(CaptionCue.start_ms, CaptionCue.end_ms, CaptionCue.client_id)
    )
    return db.execute(stmt).scalars().all()


def bump_track_revision(db: Session, owner: uuid.UUID, track_id: uuid.UUID, base_revision: int) -> int | None:
    """Optimistic lock: increments only when the client saw the latest revision."""
    stmt = (
        update(CaptionTrack)
        .where(CaptionTrack.id == track_id, CaptionTrack.owner_id == owner, CaptionTrack.revision == base_revision)
        .values(revision=CaptionTrack.revision + 1)
        .returning(CaptionTrack.revision)
    )
    return db.execute(stmt).scalar_one_or_none()


def bump_project_revision(
    db: Session, owner: uuid.UUID, project_id: uuid.UUID, base_revision: int, values: dict
) -> int | None:
    stmt = (
        update(Project)
        .where(Project.id == project_id, Project.owner_id == owner, Project.revision == base_revision)
        .values(revision=Project.revision + 1, **values)
        .returning(Project.revision)
    )
    return db.execute(stmt).scalar_one_or_none()


def touch_project(db: Session, owner: uuid.UUID, project_id: uuid.UUID) -> None:
    """Moves the project to the top of "recent" (updated_at is set by the trigger)."""
    db.execute(
        update(Project).where(Project.id == project_id, Project.owner_id == owner).values(revision=Project.revision)
    )


def _rows(track: CaptionTrack, cues: Iterable[dict]) -> list[dict]:
    return [{**c, "track_id": track.id, "owner_id": track.owner_id} for c in cues]


def insert_cues(db: Session, track: CaptionTrack, cues: list[dict]) -> None:
    rows = _rows(track, cues)
    for i in range(0, len(rows), CHUNK):
        db.execute(pg_insert(CaptionCue).values(rows[i : i + CHUNK]))


def upsert_cues(db: Session, track: CaptionTrack, cues: list[dict]) -> None:
    rows = _rows(track, cues)
    for i in range(0, len(rows), CHUNK):
        stmt = pg_insert(CaptionCue).values(rows[i : i + CHUNK])
        stmt = stmt.on_conflict_do_update(
            constraint="uq_caption_cues_track_client",
            set_={k: stmt.excluded[k] for k in ("start_ms", "end_ms", "kind", "speaker", "text")},
        )
        db.execute(stmt)


def delete_cues(db: Session, track: CaptionTrack, client_ids: list[str] | None) -> None:
    """Deletes the given cue ids, or every cue of the track when `client_ids` is None."""
    stmt = delete(CaptionCue).where(CaptionCue.track_id == track.id, CaptionCue.owner_id == track.owner_id)
    if client_ids is not None:
        if not client_ids:
            return
        stmt = stmt.where(CaptionCue.client_id.in_(client_ids))
    db.execute(stmt)
