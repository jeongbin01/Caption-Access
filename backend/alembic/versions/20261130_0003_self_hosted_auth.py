"""Self-hosted authentication: replace the Supabase auth.users dependency.

Revision ID: 0003
Revises: 0002
Create Date: 2026-11-30

What changes
- New tables: public.users (login identity), public.auth_sessions (refresh tokens,
  rotation families), public.auth_tokens (one-time email verification / reset tokens).
- Existing auth.users rows are COPIED into public.users (same id, email, verification
  time). Password hashes are not available, so those users reset their password.
- profiles.id now references public.users instead of auth.users (same ON DELETE CASCADE).
- The Supabase signup trigger on auth.users is removed; the API creates the profile.
- RLS stays on with the same ca_* policies; only the user-id function changes from
  auth.uid() (Supabase JWT claims) to public.ca_current_user_id() (`ca.user_id` setting
  that the API sets per transaction). The `authenticated` role is kept.

What does NOT change
- No existing row is deleted or modified (auth.users and the auth schema are left as is).
- Revision 0001/0002 still need the local auth stub on a fresh database; that is history.
"""

import os
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

NEW_UID = "(select public.ca_current_user_id())"
OLD_UID = "(select auth.uid())"

# Same table -> (owner column, commands) map as 0001; copied so this file stays self-contained.
RLS: dict[str, tuple[str, list[str]]] = {
    "profiles": ("id", ["select", "update"]),
    "projects": ("owner_id", ["select", "insert", "update", "delete"]),
    "caption_tracks": ("owner_id", ["select", "insert", "update", "delete"]),
    "caption_cues": ("owner_id", ["select", "insert", "update", "delete"]),
    "caption_styles": ("owner_id", ["select", "insert", "update", "delete"]),
    "ui_themes": ("owner_id", ["select", "insert", "update", "delete"]),
    "user_preferences": ("user_id", ["select", "insert", "update", "delete"]),
    "consent_records": ("user_id", ["select", "insert"]),
    "media_assets": ("owner_id", ["select"]),
    "ai_jobs": ("owner_id", ["select"]),
    "ai_job_results": ("owner_id", ["select"]),
    "usage_records": ("owner_id", ["select"]),
    "subscriptions": ("user_id", ["select"]),
}

PROFILE_NAME = """left(coalesce(
              nullif(btrim(new.raw_user_meta_data ->> 'display_name'), ''),
              nullif(split_part(coalesce(new.email, ''), '@', 1), ''),
              '사용자'
            ), 30)"""


def _scalar(sql: str, **params: object) -> object:
    return op.get_bind().execute(sa.text(sql), params).scalar()


def _alter_policies(uid: str) -> None:
    for table, (col, commands) in RLS.items():
        for cmd in commands:
            policy = f"ca_{table}_{cmd}_own"
            if cmd in ("select", "delete"):
                clause = f"using ({col} = {uid})"
            elif cmd == "insert":
                clause = f"with check ({col} = {uid})"
            else:
                clause = f"using ({col} = {uid}) with check ({col} = {uid})"
            op.execute(f'alter policy "{policy}" on public.{table} {clause}')


def _profiles_fk_to_auth_users() -> str | None:
    return _scalar(  # type: ignore[return-value]
        "select conname from pg_constraint where conrelid = 'public.profiles'::regclass "
        "and contype = 'f' and confrelid = to_regclass('auth.users')"
    )


def upgrade() -> None:
    has_auth_users = bool(_scalar("select to_regclass('auth.users') is not null"))

    if has_auth_users:
        # Every profile must keep a login identity; stop rather than orphan data.
        orphans = _scalar(
            "select count(*) from public.profiles p join auth.users u on u.id = p.id "
            "where u.email is null or btrim(u.email) = ''"
        )
        if orphans:
            raise RuntimeError(
                f"이메일이 없는 auth.users 계정 {orphans}개에 프로필이 연결되어 있어 자동 이전하지 않았습니다. "
                "해당 계정을 검토한 뒤 다시 실행하세요."
            )
        dupes = _scalar(
            "select count(*) from (select lower(btrim(email)) from auth.users where email is not null "
            "group by 1 having count(*) > 1) d"
        )
        if dupes:
            raise RuntimeError(f"대소문자만 다른 중복 이메일 {dupes}건이 auth.users에 있어 자동 이전하지 않았습니다.")

    op.execute(
        """
        create table public.users (
          id uuid primary key default gen_random_uuid(),
          email text not null,
          password_hash text,
          email_verified_at timestamptz,
          password_changed_at timestamptz,
          last_login_at timestamptz,
          created_at timestamptz not null default now(),
          updated_at timestamptz not null default now(),
          constraint ck_users_email check (char_length(email) between 3 and 254),
          constraint ck_users_email_normalized check (email = lower(btrim(email)))
        )"""
    )
    op.execute("create unique index uq_users_email on public.users (email)")
    op.execute(
        "create trigger ca_set_updated_at before update on public.users "
        "for each row execute function public.ca_set_updated_at()"
    )

    op.execute(
        """
        create table public.auth_sessions (
          id uuid primary key default gen_random_uuid(),
          user_id uuid not null references public.users (id) on delete cascade,
          family_id uuid not null,
          token_hash text not null,
          user_agent text,
          created_at timestamptz not null default now(),
          expires_at timestamptz not null,
          revoked_at timestamptz,
          revoked_reason text,
          constraint ck_auth_sessions_token_hash check (token_hash ~ '^[0-9a-f]{64}$'),
          constraint ck_auth_sessions_reason check (revoked_reason is null or revoked_reason in
            ('rotated','logout','reuse_detected','password_changed','account_deleted')),
          constraint ck_auth_sessions_revoked check ((revoked_at is null) = (revoked_reason is null)),
          constraint ck_auth_sessions_user_agent check (user_agent is null or char_length(user_agent) <= 512),
          constraint ck_auth_sessions_expiry check (expires_at > created_at)
        )"""
    )
    op.execute("create unique index uq_auth_sessions_token_hash on public.auth_sessions (token_hash)")
    op.execute("create index ix_auth_sessions_family on public.auth_sessions (family_id)")
    op.execute("create index ix_auth_sessions_user_active on public.auth_sessions (user_id) where revoked_at is null")

    op.execute(
        """
        create table public.auth_tokens (
          id uuid primary key default gen_random_uuid(),
          user_id uuid not null references public.users (id) on delete cascade,
          purpose text not null,
          token_hash text not null,
          created_at timestamptz not null default now(),
          expires_at timestamptz not null,
          used_at timestamptz,
          constraint ck_auth_tokens_purpose check (purpose in ('verify_email','reset_password')),
          constraint ck_auth_tokens_token_hash check (token_hash ~ '^[0-9a-f]{64}$'),
          constraint ck_auth_tokens_expiry check (expires_at > created_at)
        )"""
    )
    op.execute("create unique index uq_auth_tokens_token_hash on public.auth_tokens (token_hash)")
    op.execute(
        "create index ix_auth_tokens_user_purpose on public.auth_tokens (user_id, purpose) where used_at is null"
    )

    if has_auth_users:
        # Copy identities (no password hashes). Nothing is removed from auth.users.
        op.execute(
            """
            insert into public.users (id, email, email_verified_at, created_at)
            select u.id, lower(btrim(u.email)), u.email_confirmed_at, u.created_at
            from auth.users u
            where u.email is not null and btrim(u.email) <> ''
            on conflict do nothing"""
        )
        op.execute("drop trigger if exists ca_on_auth_user_created on auth.users")
        old_fk = _profiles_fk_to_auth_users()
        if old_fk:
            op.execute(f'alter table public.profiles drop constraint "{old_fk}"')
    op.execute("drop function if exists public.ca_handle_new_user()")
    op.execute(
        "alter table public.profiles add constraint fk_profiles_user "
        "foreign key (id) references public.users (id) on delete cascade"
    )

    # Current user for RLS: set per transaction by the API (`set_config('ca.user_id', ...)`).
    op.execute(
        """
        create or replace function public.ca_current_user_id() returns uuid
        language sql stable set search_path = '' as $$
          select nullif(current_setting('ca.user_id', true), '')::uuid
        $$"""
    )
    op.execute("revoke all on function public.ca_current_user_id() from public")
    op.execute("grant execute on function public.ca_current_user_id() to authenticated")
    _alter_policies(NEW_UID)

    # users: a signed-in user may read their own non-secret columns. Auth tables are API-only.
    op.execute("alter table public.users enable row level security")
    op.execute("revoke all on public.users from public")
    op.execute(
        f'create policy "ca_users_select_own" on public.users as permissive for select '
        f"to authenticated using (id = {NEW_UID})"
    )
    op.execute("grant select (id, email, email_verified_at, created_at) on public.users to authenticated")
    for table in ("auth_sessions", "auth_tokens"):
        op.execute(f"alter table public.{table} enable row level security")  # no policies: deny all
        op.execute(f"revoke all on public.{table} from public")
    for role in ("anon", "authenticated"):
        if _scalar("select 1 from pg_roles where rolname = :r", r=role):
            op.execute(f"revoke all on public.auth_sessions, public.auth_tokens from {role}")
    if _scalar("select 1 from pg_roles where rolname = 'anon'"):
        op.execute("revoke all on public.users from anon")


def downgrade() -> None:
    # Dropping these tables loses password hashes and sessions; opt-in only (local dev).
    if os.environ.get("CA_ALLOW_DESTRUCTIVE_DOWNGRADE") != "1":
        raise RuntimeError(
            "0003 다운그레이드는 비밀번호 해시와 세션을 삭제합니다. CA_ALLOW_DESTRUCTIVE_DOWNGRADE=1일 때만 실행됩니다."
        )
    if not _scalar("select to_regclass('auth.users') is not null"):
        raise RuntimeError("auth.users가 없어 0002 구조로 되돌릴 수 없습니다.")
    # Keep every account: copy users back so the old foreign key holds.
    op.execute(
        """
        insert into auth.users (id, email, email_confirmed_at, created_at)
        select id, email, email_verified_at, created_at from public.users
        on conflict (id) do nothing"""
    )
    _alter_policies(OLD_UID)
    op.execute("alter table public.profiles drop constraint if exists fk_profiles_user")
    op.execute(
        "alter table public.profiles add constraint profiles_id_fkey "
        "foreign key (id) references auth.users (id) on delete cascade"
    )
    op.execute("drop table public.auth_tokens")
    op.execute("drop table public.auth_sessions")
    op.execute("drop table public.users")
    op.execute("drop function if exists public.ca_current_user_id()")
    op.execute(
        f"""
        create or replace function public.ca_handle_new_user() returns trigger
        language plpgsql security definer set search_path = '' as $$
        declare
          kind text;
          version text;
        begin
          insert into public.profiles (id, display_name)
          values (new.id, {PROFILE_NAME})
          on conflict (id) do nothing;
          foreach kind in array array['terms', 'privacy'] loop
            version := new.raw_user_meta_data -> 'consents' ->> kind;
            if version is not null and char_length(version) between 1 and 32 then
              insert into public.consent_records (user_id, consent_type, document_version, granted, context)
              values (new.id, kind, version, true, '{{"source":"signup"}}'::jsonb);
            end if;
          end loop;
          return new;
        end $$"""
    )
    op.execute("revoke execute on function public.ca_handle_new_user() from public, anon, authenticated")
    op.execute(
        "create trigger ca_on_auth_user_created after insert on auth.users "
        "for each row execute function public.ca_handle_new_user()"
    )
