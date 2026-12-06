"""Settings use cases. Saved styles / themes are keyed by the browser's id (`local_id`) so
syncing the same item twice updates it instead of duplicating it."""

from sqlalchemy import delete, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.core.errors import NotFoundError
from app.core.security import AuthUser
from app.models import CaptionStyleRecord, UiTheme, UserPreference
from app.schemas.settings import SavedStyleIn, SavedStyleOut, SettingsOut, SettingsUpdate, ThemeIn, ThemeOut
from app.services.project import RevisionConflict


def _style_out(r: CaptionStyleRecord) -> SavedStyleOut:
    return SavedStyleOut(id=r.id, local_id=r.local_id, name=r.name, style=r.style, updated_at=r.updated_at)


def _theme_out(r: UiTheme) -> ThemeOut:
    return ThemeOut(id=r.id, local_id=r.local_id, name=r.name, theme=r.theme, updated_at=r.updated_at)


def get_settings(db: Session, user: AuthUser) -> SettingsOut:
    prefs = db.get(UserPreference, user.id)
    styles = db.execute(
        select(CaptionStyleRecord).where(CaptionStyleRecord.owner_id == user.id).order_by(CaptionStyleRecord.created_at)
    ).scalars()
    themes = db.execute(select(UiTheme).where(UiTheme.owner_id == user.id).order_by(UiTheme.created_at)).scalars()
    return SettingsOut(
        ui_settings=prefs.ui_settings if prefs else {},
        caption_style=prefs.caption_style if prefs else None,
        active_theme_ref=prefs.active_theme_ref if prefs else None,
        revision=prefs.revision if prefs else 0,
        caption_styles=[_style_out(s) for s in styles],
        themes=[_theme_out(t) for t in themes],
    )


def update_settings(db: Session, user: AuthUser, body: SettingsUpdate) -> SettingsOut:
    values = body.model_dump(exclude_unset=True, exclude={"base_revision"})
    if values.get("ui_settings") is None:
        values.pop("ui_settings", None)  # NOT NULL column; null means "leave as is"
    if body.base_revision == 0:
        # First save: create the row; a concurrent first save makes this a no-op -> conflict.
        stmt = (
            pg_insert(UserPreference)
            .values(user_id=user.id, **values)
            .on_conflict_do_nothing(index_elements=["user_id"])
            .returning(UserPreference.revision)
        )
        saved = db.execute(stmt).scalar_one_or_none()
    else:
        saved = db.execute(
            update(UserPreference)
            .where(UserPreference.user_id == user.id, UserPreference.revision == body.base_revision)
            .values(revision=UserPreference.revision + 1, **values)
            .returning(UserPreference.revision)
        ).scalar_one_or_none()
    if saved is None:
        db.rollback()
        current = db.get(UserPreference, user.id)
        raise RevisionConflict(current.revision if current else 0)
    db.commit()
    return get_settings(db, user)


def put_style(db: Session, user: AuthUser, local_id: str, body: SavedStyleIn) -> SavedStyleOut:
    stmt = pg_insert(CaptionStyleRecord).values(
        owner_id=user.id, local_id=local_id, name=body.name.strip(), style=body.style
    )
    stmt = stmt.on_conflict_do_update(
        constraint="uq_caption_styles_owner_local_id", set_={"name": stmt.excluded.name, "style": stmt.excluded.style}
    ).returning(CaptionStyleRecord)
    record = db.execute(stmt).scalar_one()
    db.commit()
    return _style_out(record)


def delete_style(db: Session, user: AuthUser, local_id: str) -> None:
    res = db.execute(
        delete(CaptionStyleRecord).where(
            CaptionStyleRecord.owner_id == user.id, CaptionStyleRecord.local_id == local_id
        )
    )
    if res.rowcount == 0:
        db.rollback()
        raise NotFoundError("자막 스타일을 찾을 수 없어요.")
    db.commit()


def put_theme(db: Session, user: AuthUser, local_id: str, body: ThemeIn) -> ThemeOut:
    stmt = pg_insert(UiTheme).values(owner_id=user.id, local_id=local_id, name=body.name.strip(), theme=body.theme)
    stmt = stmt.on_conflict_do_update(
        constraint="uq_ui_themes_owner_local_id", set_={"name": stmt.excluded.name, "theme": stmt.excluded.theme}
    ).returning(UiTheme)
    record = db.execute(stmt).scalar_one()
    db.commit()
    return _theme_out(record)


def delete_theme(db: Session, user: AuthUser, local_id: str) -> None:
    res = db.execute(delete(UiTheme).where(UiTheme.owner_id == user.id, UiTheme.local_id == local_id))
    if res.rowcount == 0:
        db.rollback()
        raise NotFoundError("테마를 찾을 수 없어요.")
    db.commit()
