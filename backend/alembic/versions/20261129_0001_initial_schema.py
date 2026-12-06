"""Initial Caption Access schema: tables, constraints, triggers, RLS.

Revision ID: 0001
Revises:
Create Date: 2026-11-29

Safety rules (existing Supabase projects):
- A table that already exists is NEVER dropped or recreated. Its columns are checked
  against what the app needs; if any are missing the migration stops with a list so a
  human can decide (no automatic ALTER on unknown data).
- Functions, triggers and policies created here are all prefixed `ca_`, so existing
  objects with other names are left alone. Existing *permissive* policies on our
  tables with other names would widen access, so they stop the migration too unless
  CA_ALLOW_FOREIGN_POLICIES=1.
- Text + CHECK is used instead of Postgres enums (no clash with existing enum types,
  and adding a value later is a plain constraint change).
- Times are integer milliseconds in the DB; the API speaks seconds.
"""

import os
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

AI_FEATURES = "'transcription','translation','diarization','sound-description','music-description','correction','sync'"
JOB_STATUSES = "'awaiting-consent','uploading','queued','processing','needs-review','completed','failed','canceled'"
ACTIVE_JOB_STATUSES = "'awaiting-consent','uploading','queued','processing'"
PLAN_IDS = "'free','starter','creator-pro','team'"

TS = "created_at timestamptz not null default now(), updated_at timestamptz not null default now()"

# (table, DDL, columns the app relies on). Order respects foreign keys.
TABLES: list[tuple[str, str, set[str]]] = [
    (
        "profiles",
        f"""
        create table public.profiles (
          id uuid primary key references auth.users (id) on delete cascade,
          display_name text not null,
          locale text not null default 'ko',
          {TS},
          constraint ck_profiles_display_name check (char_length(display_name) between 1 and 30),
          constraint ck_profiles_locale check (char_length(locale) between 2 and 16)
        )""",
        {"id", "display_name", "locale", "created_at", "updated_at"},
    ),
    (
        "projects",
        f"""
        create table public.projects (
          id uuid primary key default gen_random_uuid(),
          owner_id uuid not null references public.profiles (id) on delete cascade,
          title text not null,
          language text not null default 'ko',
          media jsonb not null default '{{"kind":"none"}}'::jsonb,
          local_id text,
          revision integer not null default 1,
          {TS},
          constraint uq_projects_id_owner unique (id, owner_id),
          constraint uq_projects_owner_local_id unique (owner_id, local_id),
          constraint ck_projects_title check (char_length(btrim(title)) between 1 and 60),
          constraint ck_projects_language check (char_length(language) between 1 and 16),
          constraint ck_projects_media check (jsonb_typeof(media) = 'object' and media ->> 'kind' in ('demo','local','none')),
          constraint ck_projects_local_id check (local_id is null or char_length(local_id) between 1 and 64),
          constraint ck_projects_revision check (revision >= 1)
        )""",
        {"id", "owner_id", "title", "language", "media", "local_id", "revision", "created_at", "updated_at"},
    ),
    (
        "caption_tracks",
        f"""
        create table public.caption_tracks (
          id uuid primary key default gen_random_uuid(),
          project_id uuid not null,
          owner_id uuid not null,
          language text not null,
          label text not null,
          is_primary boolean not null default false,
          source text not null default 'manual',
          revision integer not null default 1,
          {TS},
          constraint uq_caption_tracks_id_owner unique (id, owner_id),
          constraint fk_caption_tracks_project foreign key (project_id, owner_id)
            references public.projects (id, owner_id) on delete cascade,
          constraint ck_caption_tracks_language check (char_length(language) between 1 and 16),
          constraint ck_caption_tracks_label check (char_length(btrim(label)) between 1 and 40),
          constraint ck_caption_tracks_source check (source in ('manual','import','ai','translation')),
          constraint ck_caption_tracks_revision check (revision >= 1)
        )""",
        {"id", "project_id", "owner_id", "language", "label", "is_primary", "source", "revision"},
    ),
    (
        "caption_cues",
        f"""
        create table public.caption_cues (
          id uuid primary key default gen_random_uuid(),
          track_id uuid not null,
          owner_id uuid not null,
          client_id text not null,
          start_ms integer not null,
          end_ms integer not null,
          kind text not null,
          speaker text,
          text text not null default '',
          confidence real,
          needs_review boolean not null default false,
          {TS},
          constraint uq_caption_cues_track_client unique (track_id, client_id),
          constraint fk_caption_cues_track foreign key (track_id, owner_id)
            references public.caption_tracks (id, owner_id) on delete cascade,
          constraint ck_caption_cues_client_id check (char_length(client_id) between 1 and 64),
          constraint ck_caption_cues_start check (start_ms >= 0),
          constraint ck_caption_cues_end_after_start check (end_ms > start_ms),
          constraint ck_caption_cues_kind check (kind in ('dialogue','effect','music')),
          constraint ck_caption_cues_speaker check (speaker is null or char_length(speaker) between 1 and 20),
          constraint ck_caption_cues_text check (char_length(text) <= 2000),
          constraint ck_caption_cues_confidence check (confidence is null or (confidence >= 0 and confidence <= 1))
        )""",
        {"id", "track_id", "owner_id", "client_id", "start_ms", "end_ms", "kind", "speaker", "text"},
    ),
    (
        "consent_records",
        """
        create table public.consent_records (
          id uuid primary key default gen_random_uuid(),
          user_id uuid not null references public.profiles (id) on delete cascade,
          consent_type text not null,
          document_version text not null,
          granted boolean not null,
          context jsonb not null default '{}'::jsonb,
          user_agent text,
          created_at timestamptz not null default now(),
          constraint ck_consent_records_type check (consent_type in ('terms','privacy','ai_audio_upload','ai_video_upload')),
          constraint ck_consent_records_version check (char_length(document_version) between 1 and 32),
          constraint ck_consent_records_context check (jsonb_typeof(context) = 'object'),
          constraint ck_consent_records_user_agent check (user_agent is null or char_length(user_agent) <= 512)
        )""",
        {"id", "user_id", "consent_type", "document_version", "granted", "context", "created_at"},
    ),
    (
        "media_assets",
        f"""
        create table public.media_assets (
          id uuid primary key default gen_random_uuid(),
          owner_id uuid not null references public.profiles (id) on delete cascade,
          project_id uuid,
          consent_record_id uuid references public.consent_records (id) on delete set null,
          kind text not null,
          status text not null default 'pending_upload',
          storage_bucket text not null,
          storage_path text not null,
          original_filename text,
          mime_type text not null,
          size_bytes bigint not null,
          duration_ms integer,
          sha256 text,
          rejection_reason text,
          expires_at timestamptz not null default (now() + interval '7 days'),
          deleted_at timestamptz,
          {TS},
          constraint uq_media_assets_storage unique (storage_bucket, storage_path),
          constraint fk_media_assets_project foreign key (project_id, owner_id)
            references public.projects (id, owner_id) on delete set null (project_id),
          constraint ck_media_assets_kind check (kind in ('audio','video')),
          constraint ck_media_assets_status check (status in ('pending_upload','uploaded','verified','rejected','deleted')),
          constraint ck_media_assets_deleted check (status <> 'deleted' or deleted_at is not null),
          constraint ck_media_assets_path check (char_length(storage_path) between 1 and 1024),
          constraint ck_media_assets_filename check (original_filename is null or char_length(original_filename) <= 255),
          constraint ck_media_assets_mime check (char_length(mime_type) between 3 and 127),
          constraint ck_media_assets_size check (size_bytes > 0),
          constraint ck_media_assets_duration check (duration_ms is null or duration_ms > 0),
          constraint ck_media_assets_sha256 check (sha256 is null or sha256 ~ '^[0-9a-f]{{64}}$')
        )""",
        {"id", "owner_id", "project_id", "kind", "status", "storage_bucket", "storage_path", "mime_type", "size_bytes"},
    ),
    (
        "ai_jobs",
        f"""
        create table public.ai_jobs (
          id uuid primary key default gen_random_uuid(),
          owner_id uuid not null,
          project_id uuid not null,
          track_id uuid references public.caption_tracks (id) on delete set null,
          media_asset_id uuid references public.media_assets (id) on delete set null,
          consent_record_id uuid references public.consent_records (id) on delete set null,
          features text[] not null,
          source_language text not null default 'auto',
          target_languages text[] not null default '{{}}',
          status text not null default 'awaiting-consent',
          progress real,
          error_code text,
          error_message text,
          attempts integer not null default 0,
          max_attempts integer not null default 3,
          idempotency_key text,
          worker_task_id text,
          billed_seconds integer,
          heartbeat_at timestamptz,
          started_at timestamptz,
          finished_at timestamptz,
          {TS},
          constraint uq_ai_jobs_id_owner unique (id, owner_id),
          constraint uq_ai_jobs_owner_idempotency unique (owner_id, idempotency_key),
          constraint fk_ai_jobs_project foreign key (project_id, owner_id)
            references public.projects (id, owner_id) on delete cascade,
          constraint ck_ai_jobs_features check (
            cardinality(features) between 1 and 7 and features <@ array[{AI_FEATURES}]::text[]),
          constraint ck_ai_jobs_targets check (cardinality(target_languages) <= 10),
          constraint ck_ai_jobs_source_language check (char_length(source_language) between 1 and 16),
          constraint ck_ai_jobs_status check (status in ({JOB_STATUSES})),
          constraint ck_ai_jobs_progress check (progress is null or (progress >= 0 and progress <= 1)),
          constraint ck_ai_jobs_failed_has_error check (status <> 'failed' or error_code is not null),
          constraint ck_ai_jobs_error_code check (error_code is null or char_length(error_code) between 1 and 64),
          constraint ck_ai_jobs_attempts check (attempts >= 0 and max_attempts between 1 and 10),
          constraint ck_ai_jobs_idempotency check (idempotency_key is null or char_length(idempotency_key) between 8 and 128),
          constraint ck_ai_jobs_billed check (billed_seconds is null or billed_seconds >= 0)
        )""",
        {"id", "owner_id", "project_id", "features", "status", "progress", "error_code", "created_at"},
    ),
    (
        "ai_job_results",
        """
        create table public.ai_job_results (
          id uuid primary key default gen_random_uuid(),
          job_id uuid not null,
          owner_id uuid not null,
          kind text not null,
          language text,
          payload jsonb not null,
          item_count integer not null default 0,
          provider text not null,
          model text not null,
          applied_at timestamptz,
          discarded_at timestamptz,
          expires_at timestamptz not null default (now() + interval '30 days'),
          created_at timestamptz not null default now(),
          constraint fk_ai_job_results_job foreign key (job_id, owner_id)
            references public.ai_jobs (id, owner_id) on delete cascade,
          constraint ck_ai_job_results_kind check (kind in ('cues','translation','correction','sync')),
          constraint ck_ai_job_results_payload check (jsonb_typeof(payload) in ('array','object')),
          constraint ck_ai_job_results_count check (item_count >= 0),
          constraint ck_ai_job_results_decision check (applied_at is null or discarded_at is null)
        )""",
        {"id", "job_id", "owner_id", "kind", "payload", "applied_at", "discarded_at"},
    ),
    (
        "usage_records",
        f"""
        create table public.usage_records (
          id uuid primary key default gen_random_uuid(),
          owner_id uuid not null references public.profiles (id) on delete cascade,
          job_id uuid references public.ai_jobs (id) on delete set null,
          feature text not null,
          quantity_seconds integer not null,
          status text not null default 'reserved',
          cost_micro_usd bigint,
          period_month date not null,
          created_at timestamptz not null default now(),
          settled_at timestamptz,
          constraint uq_usage_records_job_feature unique (job_id, feature),
          constraint ck_usage_records_feature check (feature in ({AI_FEATURES})),
          constraint ck_usage_records_quantity check (quantity_seconds >= 0),
          constraint ck_usage_records_status check (status in ('reserved','settled','released')),
          constraint ck_usage_records_settled check (status <> 'settled' or settled_at is not null),
          constraint ck_usage_records_cost check (cost_micro_usd is null or cost_micro_usd >= 0),
          constraint ck_usage_records_period check (period_month = date_trunc('month', period_month)::date)
        )""",
        {"id", "owner_id", "job_id", "feature", "quantity_seconds", "status", "period_month"},
    ),
    (
        "subscriptions",
        f"""
        create table public.subscriptions (
          id uuid primary key default gen_random_uuid(),
          user_id uuid not null references public.profiles (id) on delete cascade,
          plan_id text not null,
          status text not null,
          provider text,
          provider_subscription_id text,
          current_period_start timestamptz,
          current_period_end timestamptz,
          cancel_at_period_end boolean not null default false,
          {TS},
          constraint uq_subscriptions_provider_ref unique (provider, provider_subscription_id),
          constraint ck_subscriptions_plan check (plan_id in ({PLAN_IDS})),
          constraint ck_subscriptions_status check (status in ('active','trialing','past_due','canceled','incomplete')),
          constraint ck_subscriptions_period check (
            current_period_end is null or current_period_start is null or current_period_end > current_period_start)
        )""",
        {"id", "user_id", "plan_id", "status", "current_period_end"},
    ),
    (
        "caption_styles",
        f"""
        create table public.caption_styles (
          id uuid primary key default gen_random_uuid(),
          owner_id uuid not null references public.profiles (id) on delete cascade,
          local_id text,
          name text not null,
          style jsonb not null,
          {TS},
          constraint uq_caption_styles_owner_local_id unique (owner_id, local_id),
          constraint ck_caption_styles_name check (char_length(btrim(name)) between 1 and 40),
          constraint ck_caption_styles_style check (jsonb_typeof(style) = 'object'),
          constraint ck_caption_styles_local_id check (local_id is null or char_length(local_id) between 1 and 64)
        )""",
        {"id", "owner_id", "name", "style"},
    ),
    (
        "ui_themes",
        f"""
        create table public.ui_themes (
          id uuid primary key default gen_random_uuid(),
          owner_id uuid not null references public.profiles (id) on delete cascade,
          local_id text,
          name text not null,
          theme jsonb not null,
          {TS},
          constraint uq_ui_themes_owner_local_id unique (owner_id, local_id),
          constraint ck_ui_themes_name check (char_length(btrim(name)) between 1 and 40),
          constraint ck_ui_themes_theme check (jsonb_typeof(theme) = 'object'),
          constraint ck_ui_themes_local_id check (local_id is null or char_length(local_id) between 1 and 64)
        )""",
        {"id", "owner_id", "name", "theme"},
    ),
    (
        "user_preferences",
        f"""
        create table public.user_preferences (
          user_id uuid primary key references public.profiles (id) on delete cascade,
          ui_settings jsonb not null default '{{}}'::jsonb,
          caption_style jsonb,
          active_caption_style_id uuid references public.caption_styles (id) on delete set null,
          active_theme_ref text,
          revision integer not null default 1,
          {TS},
          constraint ck_user_preferences_ui check (jsonb_typeof(ui_settings) = 'object'),
          constraint ck_user_preferences_caption check (caption_style is null or jsonb_typeof(caption_style) = 'object'),
          constraint ck_user_preferences_theme_ref check (active_theme_ref is null or char_length(active_theme_ref) <= 64),
          constraint ck_user_preferences_revision check (revision >= 1)
        )""",
        {"user_id", "ui_settings", "caption_style", "revision"},
    ),
]

TABLE_NAMES = [name for name, _, _ in TABLES]

INDEXES = [
    "create index if not exists ix_projects_owner_updated on public.projects (owner_id, updated_at desc)",
    "create unique index if not exists uq_caption_tracks_primary on public.caption_tracks (project_id) where is_primary",
    "create index if not exists ix_caption_tracks_project on public.caption_tracks (project_id)",
    "create index if not exists ix_caption_cues_track_start on public.caption_cues (track_id, start_ms)",
    "create index if not exists ix_consent_records_user_type on public.consent_records (user_id, consent_type, created_at desc)",
    "create index if not exists ix_media_assets_owner on public.media_assets (owner_id)",
    "create index if not exists ix_media_assets_project on public.media_assets (project_id)",
    "create index if not exists ix_media_assets_expiry on public.media_assets (expires_at) where deleted_at is null",
    "create index if not exists ix_ai_jobs_owner_created on public.ai_jobs (owner_id, created_at desc)",
    f"create unique index if not exists uq_ai_jobs_one_active_per_project on public.ai_jobs (project_id) "
    f"where status in ({ACTIVE_JOB_STATUSES})",
    "create index if not exists ix_ai_jobs_running_heartbeat on public.ai_jobs (heartbeat_at) "
    "where status in ('queued','processing')",
    "create index if not exists ix_ai_job_results_job on public.ai_job_results (job_id)",
    "create index if not exists ix_usage_records_owner_period on public.usage_records (owner_id, period_month)",
    "create unique index if not exists uq_subscriptions_one_current on public.subscriptions (user_id) "
    "where status in ('active','trialing','past_due')",
    "create index if not exists ix_caption_styles_owner on public.caption_styles (owner_id)",
    "create index if not exists ix_ui_themes_owner on public.ui_themes (owner_id)",
]

UPDATED_AT_TABLES = [
    "profiles", "projects", "caption_tracks", "caption_cues", "media_assets", "ai_jobs",
    "subscriptions", "caption_styles", "ui_themes", "user_preferences",
]  # fmt: skip

# Row-level security. `(select auth.uid())` is evaluated once per statement (Supabase guidance).
UID = "(select auth.uid())"
# table -> (owner column, commands the signed-in user may run directly)
RLS: dict[str, tuple[str, list[str]]] = {
    "profiles": ("id", ["select", "update"]),
    "projects": ("owner_id", ["select", "insert", "update", "delete"]),
    "caption_tracks": ("owner_id", ["select", "insert", "update", "delete"]),
    "caption_cues": ("owner_id", ["select", "insert", "update", "delete"]),
    "caption_styles": ("owner_id", ["select", "insert", "update", "delete"]),
    "ui_themes": ("owner_id", ["select", "insert", "update", "delete"]),
    "user_preferences": ("user_id", ["select", "insert", "update", "delete"]),
    "consent_records": ("user_id", ["select", "insert"]),  # append-only
    # Written only by the backend (privileged connection); users can read their own rows.
    "media_assets": ("owner_id", ["select"]),
    "ai_jobs": ("owner_id", ["select"]),
    "ai_job_results": ("owner_id", ["select"]),
    "usage_records": ("owner_id", ["select"]),
    "subscriptions": ("user_id", ["select"]),
}


def _role_exists(name: str) -> bool:
    return bool(op.get_bind().execute(sa.text("select 1 from pg_roles where rolname = :n"), {"n": name}).scalar())


def _check_prerequisites() -> None:
    bind = op.get_bind()
    has_auth = bind.execute(sa.text("select to_regclass('auth.users') is not null")).scalar()
    has_uid = bind.execute(sa.text("select to_regprocedure('auth.uid()') is not null")).scalar()
    if not (has_auth and has_uid):
        raise RuntimeError(
            "auth.users / auth.uid()가 없습니다. Supabase DB에 연결했는지 확인하세요. "
            "로컬 docker Postgres라면 backend/db/local-init/00_supabase_stub.sql이 적용되어야 합니다."
        )
    if not (_role_exists("authenticated") and _role_exists("anon")):
        raise RuntimeError("anon / authenticated 역할이 없습니다. Supabase 또는 로컬 stub 환경에서 실행하세요.")


def _create_tables() -> list[str]:
    inspector = sa.inspect(op.get_bind())
    existing = set(inspector.get_table_names(schema="public"))
    # Check every existing table first, so nothing is created when any of them is incompatible.
    problems: list[str] = []
    for name, _, required in TABLES:
        if name in existing:
            columns = {c["name"] for c in inspector.get_columns(name, schema="public")}
            missing = sorted(required - columns)
            if missing:
                problems.append(f"public.{name}: 없는 컬럼 {missing}")
    if problems:
        raise RuntimeError(
            "기존 테이블이 앱이 요구하는 구조와 다릅니다. 데이터를 보존하기 위해 자동 변경하지 않았습니다:\n  "
            + "\n  ".join(problems)
        )
    created: list[str] = []
    for name, ddl, _ in TABLES:
        if name not in existing:
            op.execute(ddl)
            created.append(name)
    return created


def _create_functions_and_triggers() -> None:
    op.execute(
        """
        create or replace function public.ca_set_updated_at() returns trigger
        language plpgsql set search_path = '' as $$
        begin
          new.updated_at := now();
          return new;
        end $$"""
    )
    for table in UPDATED_AT_TABLES:
        op.execute(f"drop trigger if exists ca_set_updated_at on public.{table}")
        op.execute(
            f"create trigger ca_set_updated_at before update on public.{table} "
            "for each row execute function public.ca_set_updated_at()"
        )

    # consent_records is an audit trail: rows can be added or removed with the account, never edited.
    op.execute(
        """
        create or replace function public.ca_reject_update() returns trigger
        language plpgsql set search_path = '' as $$
        begin
          raise exception '% rows cannot be modified', tg_table_name using errcode = '42501';
        end $$"""
    )
    op.execute("drop trigger if exists ca_consent_records_immutable on public.consent_records")
    op.execute(
        "create trigger ca_consent_records_immutable before update on public.consent_records "
        "for each row execute function public.ca_reject_update()"
    )

    # New auth user -> profile. `on conflict do nothing` lets it coexist with an existing
    # profile trigger in the Supabase project instead of replacing it.
    op.execute(
        """
        create or replace function public.ca_handle_new_user() returns trigger
        language plpgsql security definer set search_path = '' as $$
        begin
          insert into public.profiles (id, display_name)
          values (
            new.id,
            left(coalesce(
              nullif(btrim(new.raw_user_meta_data ->> 'display_name'), ''),
              nullif(split_part(coalesce(new.email, ''), '@', 1), ''),
              '사용자'
            ), 30)
          )
          on conflict (id) do nothing;
          return new;
        end $$"""
    )
    op.execute("revoke execute on function public.ca_handle_new_user() from public, anon, authenticated")
    op.execute("drop trigger if exists ca_on_auth_user_created on auth.users")
    op.execute(
        "create trigger ca_on_auth_user_created after insert on auth.users "
        "for each row execute function public.ca_handle_new_user()"
    )
    # Users who signed up before this migration.
    op.execute(
        """
        insert into public.profiles (id, display_name)
        select u.id, left(coalesce(nullif(btrim(u.raw_user_meta_data ->> 'display_name'), ''),
                                   nullif(split_part(coalesce(u.email, ''), '@', 1), ''), '사용자'), 30)
        from auth.users u
        on conflict (id) do nothing"""
    )


def _enable_rls() -> None:
    for table, (owner_col, commands) in RLS.items():
        op.execute(f"alter table public.{table} enable row level security")
        op.execute(f"revoke all on public.{table} from anon")
        op.execute(f"revoke all on public.{table} from authenticated")
        for cmd in commands:
            policy = f"ca_{table}_{cmd}_own"
            op.execute(f'drop policy if exists "{policy}" on public.{table}')
            if cmd == "select" or cmd == "delete":
                clause = f"using ({owner_col} = {UID})"
            elif cmd == "insert":
                clause = f"with check ({owner_col} = {UID})"
            else:
                clause = f"using ({owner_col} = {UID}) with check ({owner_col} = {UID})"
            op.execute(f'create policy "{policy}" on public.{table} as permissive for {cmd} to authenticated {clause}')
            if table == "profiles" and cmd == "update":
                # Only these columns are user-editable.
                op.execute("grant update (display_name, locale) on public.profiles to authenticated")
            else:
                op.execute(f"grant {cmd} on public.{table} to authenticated")
    if _role_exists("service_role"):
        op.execute(f"grant all on {', '.join('public.' + t for t in RLS)} to service_role")
    # Alembic's bookkeeping table lives in public too; keep it away from the Data API.
    op.execute("alter table public.alembic_version enable row level security")
    op.execute("revoke all on public.alembic_version from anon, authenticated")


def _check_foreign_policies() -> None:
    rows = (
        op.get_bind()
        .execute(
            sa.text(
                "select tablename, policyname, cmd, roles::text from pg_policies "
                "where schemaname = 'public' and tablename = any(:tables) "
                "and permissive = 'PERMISSIVE' and policyname not like 'ca\\_%'"
            ),
            {"tables": TABLE_NAMES},
        )
        .all()
    )
    if rows and os.environ.get("CA_ALLOW_FOREIGN_POLICIES") != "1":
        listed = "\n  ".join(f"{r.tablename}.{r.policyname} ({r.cmd}, {r.roles})" for r in rows)
        raise RuntimeError(
            "앱이 만들지 않은 permissive RLS 정책이 있어 사용자 간 데이터가 노출될 수 있습니다:\n  "
            f"{listed}\n검토 후 삭제하거나, 의도한 것이면 CA_ALLOW_FOREIGN_POLICIES=1로 다시 실행하세요."
        )


def upgrade() -> None:
    _check_prerequisites()
    _create_tables()
    for statement in INDEXES:
        op.execute(statement)
    _create_functions_and_triggers()
    _enable_rls()
    _check_foreign_policies()


def downgrade() -> None:
    # Dropping tables deletes user data, so it needs an explicit opt-in (local dev only).
    if os.environ.get("CA_ALLOW_DESTRUCTIVE_DOWNGRADE") != "1":
        raise RuntimeError(
            "이 다운그레이드는 모든 사용자 데이터를 삭제합니다. CA_ALLOW_DESTRUCTIVE_DOWNGRADE=1일 때만 실행됩니다."
        )
    op.execute("drop trigger if exists ca_on_auth_user_created on auth.users")
    for name in reversed(TABLE_NAMES):
        op.execute(f"drop table if exists public.{name} cascade")
    for fn in ("ca_handle_new_user", "ca_reject_update", "ca_set_updated_at"):
        op.execute(f"drop function if exists public.{fn}()")
