"""Project and caption use cases. Writes commit explicitly so a 2xx response always means
the data is stored. Another user's project answers 404 (never 403) so ids can't be probed."""

import uuid

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import AppError, ConflictError, NotFoundError
from app.core.security import AuthUser
from app.models import CaptionCue, CaptionTrack, Project
from app.repositories import project as repo
from app.schemas.project import (
    MAX_CUES_PER_TRACK,
    CueIn,
    CueOut,
    CuesPatch,
    CuesReplace,
    CuesSaveResult,
    ProjectCreate,
    ProjectDetail,
    ProjectList,
    ProjectOut,
    ProjectUpdate,
    TrackCreate,
    TrackCues,
    TrackOut,
    TrackWithCues,
    to_ms,
    to_seconds,
)

PROJECT_NOT_FOUND = "프로젝트를 찾을 수 없어요."
TRACK_NOT_FOUND = "자막 트랙을 찾을 수 없어요."

LANGUAGE_LABELS = {"ko": "한국어", "en": "English", "ja": "日本語", "zh": "中文"}


class RevisionConflict(ConflictError):
    def __init__(self, current: int) -> None:
        super().__init__("다른 곳에서 먼저 수정된 프로젝트예요.")
        self.code = "revision_conflict"
        self.details = [{"current_revision": current}]


def _cue_row(cue: CueIn) -> dict:
    return {
        "client_id": cue.id,
        "start_ms": to_ms(cue.start),
        "end_ms": to_ms(cue.end),
        "kind": cue.kind,
        "speaker": cue.speaker,
        "text": cue.text,
    }


def _cue_out(cue: CaptionCue) -> CueOut:
    return CueOut(
        id=cue.client_id,
        start=to_seconds(cue.start_ms),
        end=to_seconds(cue.end_ms),
        kind=cue.kind,  # type: ignore[arg-type]
        speaker=cue.speaker,
        text=cue.text,
    )


def _project_out(project: Project, primary_id: uuid.UUID | None, cue_count: int) -> ProjectOut:
    return ProjectOut(
        id=project.id,
        title=project.title,
        language=project.language,
        media=project.media,  # type: ignore[arg-type]
        local_id=project.local_id,
        revision=project.revision,
        created_at=project.created_at,
        updated_at=project.updated_at,
        primary_track_id=primary_id,
        cue_count=cue_count,
    )


def _track_out(track: CaptionTrack, cue_count: int) -> TrackOut:
    return TrackOut(
        id=track.id,
        project_id=track.project_id,
        language=track.language,
        label=track.label,
        is_primary=track.is_primary,
        source=track.source,  # type: ignore[arg-type]
        revision=track.revision,
        cue_count=cue_count,
        created_at=track.created_at,
        updated_at=track.updated_at,
    )


def _project_or_404(db: Session, user: AuthUser, project_id: uuid.UUID, *, for_update: bool = False) -> Project:
    project = repo.get_project(db, user.id, project_id, for_update=for_update)
    if project is None:
        raise NotFoundError(PROJECT_NOT_FOUND)
    return project


def _track_or_404(db: Session, user: AuthUser, track_id: uuid.UUID) -> CaptionTrack:
    track = repo.get_track(db, user.id, track_id)
    if track is None:
        raise NotFoundError(TRACK_NOT_FOUND)
    return track


# --- projects ---
def list_projects(db: Session, user: AuthUser, limit: int, offset: int) -> ProjectList:
    rows, total = repo.list_projects(db, user.id, limit, offset)
    return ProjectList(items=[_project_out(p, tid, n) for p, tid, n in rows], total=total)


def get_project(db: Session, user: AuthUser, project_id: uuid.UUID) -> ProjectDetail:
    project = _project_or_404(db, user, project_id)
    track = repo.primary_track(db, user.id, project_id)
    if track is None:
        return ProjectDetail(**_project_out(project, None, 0).model_dump(), primary_track=None)
    cues = [_cue_out(c) for c in repo.list_cues(db, user.id, track.id)]
    return ProjectDetail(
        **_project_out(project, track.id, len(cues)).model_dump(),
        primary_track=TrackWithCues(**_track_out(track, len(cues)).model_dump(), cues=cues),
    )


def create_project(db: Session, user: AuthUser, body: ProjectCreate) -> tuple[ProjectDetail, bool]:
    """Returns (project, created). Re-sending an id the user already owns returns it unchanged."""
    if body.id is not None and repo.get_project(db, user.id, body.id) is not None:
        return get_project(db, user, body.id), False

    project = Project(
        id=body.id or uuid.uuid4(),
        owner_id=user.id,
        title=body.title,
        language=body.language,
        media=body.media.model_dump(),
        local_id=body.local_id,
    )
    try:
        db.add(project)
        db.flush()
        track = CaptionTrack(
            project_id=project.id,
            owner_id=user.id,
            language=body.language,
            label=LANGUAGE_LABELS.get(body.language.split("-")[0], body.language),
            is_primary=True,
            source="import" if body.local_id else "manual",
        )
        db.add(track)
        db.flush()
        repo.insert_cues(db, track, [_cue_row(c) for c in body.cues])
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        if body.local_id and "uq_projects_owner_local_id" in str(exc.orig):
            raise AppError(409, "already_migrated", "이 프로젝트는 이미 계정에 저장되어 있어요.") from exc
        # The id belongs to someone else's project (RLS hides it) or another unique rule failed.
        raise ConflictError("같은 ID의 프로젝트를 만들 수 없어요. 새 프로젝트로 다시 시도해 주세요.") from exc
    return get_project(db, user, project.id), True


def update_project(db: Session, user: AuthUser, project_id: uuid.UUID, body: ProjectUpdate) -> ProjectOut:
    project = _project_or_404(db, user, project_id)
    values = body.model_dump(exclude_unset=True, exclude_none=True, exclude={"base_revision"})
    if "media" in values:
        values["media"] = body.media.model_dump()  # type: ignore[union-attr]
    revision = repo.bump_project_revision(db, user.id, project_id, body.base_revision, values)
    if revision is None:
        db.rollback()
        raise RevisionConflict(project.revision)
    db.commit()
    db.refresh(project)
    track = repo.primary_track(db, user.id, project_id)
    return _project_out(project, track.id if track else None, repo.count_cues(db, track.id) if track else 0)


def delete_project(db: Session, user: AuthUser, project_id: uuid.UUID) -> None:
    project = _project_or_404(db, user, project_id)
    # Tracks, cues and AI jobs cascade; uploaded media rows keep project_id = NULL for purge (STEP 06).
    db.delete(project)
    db.commit()


# --- tracks ---
def list_tracks(db: Session, user: AuthUser, project_id: uuid.UUID) -> list[TrackOut]:
    _project_or_404(db, user, project_id)
    return [_track_out(t, n) for t, n in repo.list_tracks(db, user.id, project_id)]


def create_track(db: Session, user: AuthUser, project_id: uuid.UUID, body: TrackCreate) -> TrackOut:
    _project_or_404(db, user, project_id, for_update=True)  # serializes "first track becomes primary"
    has_primary = repo.primary_track(db, user.id, project_id) is not None
    track = CaptionTrack(
        project_id=project_id,
        owner_id=user.id,
        language=body.language,
        label=body.label.strip(),
        is_primary=not has_primary,
        source=body.source,
    )
    db.add(track)
    db.flush()
    repo.insert_cues(db, track, [_cue_row(c) for c in body.cues])
    repo.touch_project(db, user.id, project_id)
    db.commit()
    db.refresh(track)
    return _track_out(track, len(body.cues))


def get_cues(db: Session, user: AuthUser, track_id: uuid.UUID) -> TrackCues:
    track = _track_or_404(db, user, track_id)
    return TrackCues(
        track_id=track.id, revision=track.revision, cues=[_cue_out(c) for c in repo.list_cues(db, user.id, track_id)]
    )


def save_cues(db: Session, user: AuthUser, track_id: uuid.UUID, body: CuesReplace | CuesPatch) -> CuesSaveResult:
    track = _track_or_404(db, user, track_id)
    # Lock first: concurrent saves from two tabs serialize here, and the loser gets 409.
    revision = repo.bump_track_revision(db, user.id, track_id, body.base_revision)
    if revision is None:
        db.rollback()
        raise RevisionConflict(_track_or_404(db, user, track_id).revision)

    if isinstance(body, CuesReplace):
        repo.delete_cues(db, track, None)
        repo.insert_cues(db, track, [_cue_row(c) for c in body.cues])
    else:
        repo.delete_cues(db, track, body.delete)
        repo.upsert_cues(db, track, [_cue_row(c) for c in body.upsert])

    count = repo.count_cues(db, track_id)
    if count > MAX_CUES_PER_TRACK:
        db.rollback()
        raise AppError(422, "too_many_cues", f"자막은 트랙당 {MAX_CUES_PER_TRACK:,}개까지 저장할 수 있어요.")
    repo.touch_project(db, user.id, track.project_id)
    db.commit()
    db.refresh(track)
    return CuesSaveResult(track_id=track.id, revision=revision, cue_count=count, updated_at=track.updated_at)
