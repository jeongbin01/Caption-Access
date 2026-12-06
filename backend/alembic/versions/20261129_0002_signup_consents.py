"""Record terms/privacy consent given at signup.

Revision ID: 0002
Revises: 0001
Create Date: 2026-11-29

With email confirmation on, a new user has no session at signup, so the API can't be
called yet. The signup form sends the agreed document versions in user metadata
(`consents: {terms, privacy}`); this trigger turns them into consent_records in the
same transaction that creates the auth user.
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

PROFILE_NAME = """left(coalesce(
              nullif(btrim(new.raw_user_meta_data ->> 'display_name'), ''),
              nullif(split_part(coalesce(new.email, ''), '@', 1), ''),
              '사용자'
            ), 30)"""


def upgrade() -> None:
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


def downgrade() -> None:
    op.execute(
        f"""
        create or replace function public.ca_handle_new_user() returns trigger
        language plpgsql security definer set search_path = '' as $$
        begin
          insert into public.profiles (id, display_name)
          values (new.id, {PROFILE_NAME})
          on conflict (id) do nothing;
          return new;
        end $$"""
    )
