# 데이터베이스 명세

- DBMS: PostgreSQL 16 (로컬은 Docker `postgres:16-alpine`). 외부 관리형 서비스에 의존하지 않습니다.
- 스키마 관리 주체: **Alembic 단일 관리** (`backend/alembic/versions`). DDL을 손으로 바꾸지 않습니다.
- 모델: `backend/app/models`. 테스트(`tests/db/test_schema.py`)가 모델과 실제 DB를 비교하므로 둘이 어긋나면 실패합니다.
- 인증·파일 저장 구조는 `docs/auth.md`에 있습니다.

## 1. 설계 원칙

| 항목 | 결정 |
|---|---|
| 시간 단위 | **API는 초(float, 소수 3자리), DB는 정수 ms** (`start_ms`, `end_ms`). 변환은 API 스키마 한 곳에서만 합니다. 편집기도 ms 단위로 반올림하므로 손실이 없습니다. |
| Cue 규칙 | `start_ms >= 0`, `end_ms > start_ms`, `kind ∈ {dialogue, effect, music}`, 화자 1–20자, 본문 ≤ 2000자 (프론트 `cueSchema`와 동일) |
| Cue 원문 | `text`에 `[ ]`, `♪`, 화자 표시를 저장하지 않습니다. 렌더링할 때만 붙입니다. |
| Cue ID | DB PK는 uuid이고, 편집기 ID는 `client_id`로 보존합니다. `UNIQUE(track_id, client_id)` |
| 열거형 | Postgres enum 대신 `text + CHECK`를 씁니다. 값을 추가할 때 제약만 바꾸면 됩니다. |
| 소유권 | 모든 사용자 데이터에 `owner_id`(또는 `user_id`)를 둡니다. 하위 테이블은 `(parent_id, owner_id)` **복합 FK**로 부모와 소유자를 함께 참조하므로 다른 사람의 프로젝트에 행을 붙일 수 없습니다(IDOR 방지). |
| 충돌 검사 | `projects.revision`, `caption_tracks.revision`: 저장할 때 `where revision = :base`로 조건부 업데이트하고 1 올립니다. |
| 중복 방지 | 로컬 프로젝트 이전은 `UNIQUE(owner_id, local_id)`, 작업 등록은 `UNIQUE(owner_id, idempotency_key)` + 프로젝트당 진행 중 작업 1개, 사용량은 `UNIQUE(job_id, feature)` |
| AI 결과 | `ai_job_results`에 제안으로만 저장합니다. 사용자가 적용할 때까지 `caption_cues`를 바꾸지 않습니다. |
| 보관 | `media_assets.expires_at` 기본 7일(`MEDIA_RETENTION_DAYS`), 워커 작업 `media.purge_expired`가 지난 파일을 지웁니다. `ai_job_results.expires_at` 기본 30일. |
| 비밀값 | 비밀번호는 Argon2id 해시만, refresh·이메일 토큰은 SHA-256만 저장합니다. |

## 2. ERD

```mermaid
erDiagram
  users ||--|| profiles : "id (cascade)"
  users ||--o{ auth_sessions : "user_id (cascade)"
  users ||--o{ auth_tokens : "user_id (cascade)"
  profiles ||--o{ projects : owner_id
  profiles ||--o| user_preferences : user_id
  profiles ||--o{ caption_styles : owner_id
  profiles ||--o{ ui_themes : owner_id
  profiles ||--o{ consent_records : user_id
  profiles ||--o{ subscriptions : user_id
  profiles ||--o{ usage_records : owner_id
  profiles ||--o{ media_assets : owner_id
  projects ||--o{ caption_tracks : "(project_id, owner_id)"
  caption_tracks ||--o{ caption_cues : "(track_id, owner_id)"
  projects ||--o{ media_assets : "(project_id, owner_id) set null"
  projects ||--o{ ai_jobs : "(project_id, owner_id)"
  caption_tracks |o--o{ ai_jobs : track_id
  media_assets |o--o{ ai_jobs : media_asset_id
  consent_records |o--o{ ai_jobs : consent_record_id
  consent_records |o--o{ media_assets : consent_record_id
  ai_jobs ||--o{ ai_job_results : "(job_id, owner_id)"
  ai_jobs |o--o{ usage_records : job_id
  caption_styles |o--o| user_preferences : active_caption_style_id

  users { uuid id PK
    text email
    text password_hash
    timestamptz email_verified_at }
  auth_sessions { uuid id PK
    uuid family_id
    text token_hash
    timestamptz expires_at
    timestamptz revoked_at }
  projects { uuid id PK
    uuid owner_id FK
    text title
    jsonb media
    int revision }
  caption_cues { uuid id PK
    uuid track_id FK
    text client_id
    int start_ms
    int end_ms
    text kind
    text text }
  media_assets { uuid id PK
    text kind
    text status
    text storage_bucket
    text storage_path
    text sha256
    timestamptz expires_at }
```

## 3. 테이블 명세

모든 테이블은 `created_at`를 갖습니다. 변경 가능한 테이블은 `updated_at`도 갖고, `ca_set_updated_at` 트리거가 자동으로 갱신합니다.

| 테이블 | 용도 | 주요 제약 |
|---|---|---|
| `users` | 로그인 계정 (0003) | 이메일은 소문자로 정규화되며 UNIQUE, `password_hash`는 Argon2id(이전 계정은 NULL이라 재설정 필요) |
| `auth_sessions` | refresh 토큰 (0003) | `token_hash` SHA-256 UNIQUE, `family_id`로 회전 계보 관리, 폐기 사유 5종 |
| `auth_tokens` | 이메일 인증·비밀번호 재설정 일회용 토큰 (0003) | `purpose ∈ {verify_email, reset_password}`, 만료·사용 시각 |
| `profiles` | `users` 1:1 공개 프로필 | PK=FK `users.id` (cascade), 이름 1–30자. 가입 API가 생성 |
| `projects` | 스튜디오 프로젝트 | 제목 1–60자(공백만 불가), `media.kind ∈ {demo, local, none}`, `UNIQUE(owner_id, local_id)`, `revision ≥ 1` |
| `caption_tracks` | 언어별 자막 트랙 | 프로젝트당 `is_primary` 1개(부분 UNIQUE), `source ∈ {manual, import, ai, translation}` |
| `caption_cues` | 자막 단위 | 1절 Cue 규칙, `UNIQUE(track_id, client_id)`, 인덱스 `(track_id, start_ms)`, 신뢰도 0–1 |
| `consent_records` | 약관·개인정보·AI 업로드 동의 | `consent_type ∈ {terms, privacy, ai_audio_upload, ai_video_upload}`, **수정 불가**(UPDATE 트리거가 거부) |
| `media_assets` | 업로드 파일 | `kind ∈ {audio, video}`, 상태 5종, `size_bytes > 0`, sha256 형식, `deleted`면 `deleted_at` 필수. 프로젝트를 삭제하면 `project_id`만 NULL이 되고 행은 파일 정리에 쓰입니다 |
| `ai_jobs` | AI 작업 | 상태 8종, 기능 7종의 부분집합, `failed`면 `error_code` 필수, 진행률 0–1 또는 NULL(가짜 진행률 금지), 프로젝트당 진행 중 작업 1개 |
| `ai_job_results` | AI 제안 결과 | `kind ∈ {cues, translation, correction, sync}`, 적용·폐기는 둘 중 하나만 |
| `usage_records` | AI 사용량 예약·정산 | `reserved → settled / released`, `UNIQUE(job_id, feature)` |
| `subscriptions` | 구독 | `plan_id ∈ {free, starter, creator-pro, team}`, 사용자당 현재 구독 1개. 행이 없으면 Free |
| `caption_styles` | 저장한 자막 스타일 | 이름 1–40자, `style` jsonb 객체 |
| `ui_themes` | 사용자 UI 테마(개수 제한 없음) | 이름 1–40자, `theme` jsonb 객체 |
| `user_preferences` | 현재 UI 설정·자막 스타일 | 사용자당 1행, `revision` |

## 4. RLS·권한

모든 테이블에 RLS를 켭니다. 정책은 `authenticated` 역할에만 있고, 조건은 `소유자 컬럼 = (select public.ca_current_user_id())`입니다. 이 함수는 API가 트랜잭션마다 설정하는 `ca.user_id` 값을 읽습니다. `anon`에는 권한이 없습니다.

| 테이블 | 사용자(authenticated) | 쓰기 주체 |
|---|---|---|
| projects, caption_tracks, caption_cues, caption_styles, ui_themes, user_preferences | 본인 행 select/insert/update/delete | API(사용자 역할) |
| profiles | 본인 select, `display_name`·`locale`만 update (컬럼 권한) | API |
| consent_records | 본인 select/insert (추가만) | API |
| users | 본인 행의 `id, email, email_verified_at, created_at`만 select (`password_hash`는 읽을 수 없음) | **백엔드 전용** |
| auth_sessions, auth_tokens | 접근 불가 (RLS on, 정책 없음) | **백엔드 전용** |
| media_assets, ai_jobs, ai_job_results, usage_records, subscriptions | 본인 select만 | **백엔드 전용** |
| alembic_version | 접근 불가 | 마이그레이션 |

- FastAPI는 사용자 요청마다 트랜잭션에 `set local role authenticated`와 `ca.user_id`를 설정해서 API 쿼리에도 RLS가 적용되게 합니다. 인증 처리·파일 기록·워커만 권한이 높은 연결을 씁니다.
- 테스트 `test_no_policy_uses_supabase_auth_uid`가 예전 `auth.uid()` 기반 정책이 남아 있지 않은지 확인합니다.

## 5. 마이그레이션 이력

| 리비전 | 내용 | 비고 |
|---|---|---|
| 0001 | 초기 스키마·RLS | **보관용 이력.** 새 DB에서는 `backend/db/local-init/00_supabase_stub.sql`(역할·`auth` 스키마)이 먼저 있어야 실행됩니다. |
| 0002 | 가입 동의 트리거 | 보관용 이력(0003에서 트리거 제거) |
| 0003 | 자체 인증: `users`·`auth_sessions`·`auth_tokens`, `profiles` FK 교체, RLS 함수 교체 | 기존 `auth.users` 계정은 **복사**(삭제하지 않음), 비밀번호는 재설정 필요 |

- 기존 행을 지우는 마이그레이션은 없습니다. 다운그레이드는 데이터를 잃을 수 있어서 `CA_ALLOW_DESTRUCTIVE_DOWNGRADE=1`일 때만 실행됩니다.
- 운영 DB에 적용하기 전에 SQL을 먼저 확인하세요: `alembic upgrade head --sql > migration-preview.sql`

## 6. 로컬 개발

```bash
docker compose up -d                      # postgres, redis, api, worker
docker compose exec api alembic upgrade head
```

**통합 테스트는 개발 DB가 아니라 별도 테스트 DB에서만 돌립니다.** 테스트가 마이그레이션을 실행하고 데이터를 기록하기 때문입니다.

```bash
# 한 번만: 테스트 DB 만들기 + 이력용 bootstrap 적용
docker compose exec postgres sh -c 'createdb -U "$POSTGRES_USER" caption_access_test && psql -U "$POSTGRES_USER" -d caption_access_test -f /docker-entrypoint-initdb.d/00_supabase_stub.sql'

# 실행 (api 컨테이너 안에서 DB 이름만 바꿔서)
docker compose exec api sh -c 'export DATABASE_URL="${DATABASE_URL%/*}/caption_access_test"; RUN_INTEGRATION=1 python -m pytest tests'
```

- 단위 테스트(`pytest`)는 실제 서비스에 접속하지 않습니다. `tests/conftest.py`가 DB·Redis 주소와 비밀 환경변수를 지웁니다.
- 임시 DB를 만들고 지우는 테스트(`test_migration_safety.py`)는 `RUN_SCRATCH_DB=1`일 때만 실행됩니다.
- 호스트 포트: Postgres `127.0.0.1:15432`(`POSTGRES_HOST_PORT`로 변경 가능), Redis `127.0.0.1:6379`
- 호스트에서 백엔드를 직접 실행할 때 DSN은 `127.0.0.1`을 씁니다. Windows에서 `localhost`는 IPv6를 먼저 시도하느라 5초 지연됩니다.
