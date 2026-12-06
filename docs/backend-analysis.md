# 백엔드 구축을 위한 기존 프로젝트 분석 (STEP 01)

> **보관용 기록 (2026-11-30):** 이 문서는 Supabase를 쓰던 시점의 분석입니다. 현재 인증·파일 저장은 Supabase 없이 자체 백엔드로 동작하며 `docs/auth.md`와 `docs/database.md`에 정리되어 있습니다.

- 분석일: 2026-11-29
- 기준 브랜치: `feat/caption-access-product-pages` (커밋 `209c617` + 미커밋 Supabase 인증 작업)
- 기준선 검증: `pnpm typecheck` 통과, `pnpm lint` 통과, `pnpm test` 9개 파일 / 150개 테스트 통과 (`pnpm build`는 이번에 실행하지 않음)

---

## 1. 기존 프로젝트 구조

| 영역 | 내용 |
|---|---|
| 프레임워크 | Next.js 16.4 (App Router, `proxy.ts` 사용 — 16에서 `middleware.ts` 대체), React 19, TypeScript 5.7 |
| UI | Tailwind v4, shadcn/ui(base-nova, Base UI), Lucide, Sonner, motion |
| 폼·검증 | React Hook Form, Zod 4 |
| 테스트 | Vitest 5 (단위 테스트만, E2E 없음) |
| 인증 SDK | `@supabase/ssr`, `@supabase/supabase-js` (미커밋 상태로 추가됨) |
| 패키지 매니저 | pnpm 12 |

### 라우트

| 경로 | 화면 | 현재 데이터 출처 |
|---|---|---|
| `/`, `/pricing` | 랜딩, 요금제 | 정적 + `lib/billing/plans.ts` |
| `/login`, `/signup` | 인증 폼 | Supabase Auth (환경변수 없으면 "미연결") |
| `/auth/confirm` | 이메일 인증 Route Handler | Supabase (`exchangeCodeForSession` / `verifyOtp`) |
| `/dashboard`, `/library` | 대시보드, 라이브러리 | 데모 데이터 + `ProjectRepository`(로컬) |
| `/studio`, `/studio/[id]` | 자막 스튜디오 | `ProjectRepository`(로컬) |
| `/watch`, `/watch/[id]` | 플레이어 (`id=local`은 로컬 파일) | 데모 + 로컬 파일, `ca:v1:video:<id>` |
| `/jobs` | AI 작업 상태 | `captionAi`(미연결) |
| `/account` | 계정, 결제, 로컬 데이터 백업·삭제 | Supabase 사용자 + `billing`(미연결) + localStorage |
| `/settings/appearance`, `/settings/captions` | UI 테마, 자막 스타일 | localStorage |

### 로컬 저장 키 (`ca:v1:` 접두사)

| 키 | 내용 | 관리 모듈 |
|---|---|---|
| `ca:v1:projects` | 프로젝트 요약 목록 | `lib/studio/projects.ts` |
| `ca:v1:project:<id>` | 프로젝트 본문 (cues 포함) | `lib/studio/projects.ts` |
| `ca:v1:ui`, `ca:v1:themes`, `ca:v1:palettes`, `ca:v1:theme-cache` | UI 설정·사용자 테마 | `lib/theme/store.ts` |
| `ca:v1:caption-styles` | 현재 자막 스타일 + 저장 스타일 | `lib/captions/store.ts` |
| `ca:v1:video:<id>` | 영상별 재생 위치·언어·속도 | `lib/player/video-prefs.ts` |
| `ca:v1:sync` | 정의만 있고 사용처 없음 | `lib/storage/local.ts` |

---

## 2. 기능 구분

### 2.1 실제로 동작하는 기능 (서버 불필요, 유지 대상)

- 로컬 영상 재생 (`lib/player/local-media.ts`, 업로드 없음)
- SRT·VTT 파서·내보내기 (`lib/captions/format.ts`)
- 편집 엔진·Undo/Redo 200단계 (`lib/studio/editor.ts`, 순수 함수)
- 품질 검사 (`lib/studio/quality.ts`: 빈 자막, 0.7초 미만, 7초 초과, 겹침, 초당 12자 초과)
- 자막 스타일·가독성 검사, UI 테마·대비 검사
- 로컬 프로젝트 저장 (`ProjectRepository` 로컬 구현, 600ms 디바운스, 저장 직렬화)
- 로컬 데이터 내보내기·삭제 (`lib/account/local-data.ts`)

### 2.2 데모 데이터 (DEMO 표시됨)

- `lib/demo/media.ts`: 샘플 작품·수기 작성 자막. 실제 영상 파일 없음(정지 이미지 + 시뮬레이션 타임라인).
- 서버 연동 후에도 게스트 체험용으로 유지. DB에 넣지 않음.

### 2.3 인터페이스만 있음 (서버 연동 필요)

| 인터페이스 | 위치 | 현재 구현 | 비고 |
|---|---|---|---|
| `AuthProvider` | `lib/auth/schema.ts`, `provider.ts` | **Supabase 연결됨(미커밋)**, env 없으면 `notConnectedAuth` | 로그인·가입·로그아웃만. 비밀번호 재설정·계정 삭제·동의 기록 없음 |
| `ProjectRepository` | `lib/studio/repository.ts` | 로컬만. `getProjectRepository()`가 항상 로컬 반환 | `RepoErrorCode`에 `unauthorized`/`conflict`/`network` 이미 정의, `SaveOptions.baseUpdatedAt` 자리 있음 |
| `CaptionAiProvider` | `lib/ai/types.ts` | `notConnectedProvider` | `createJob/listJobs/getJob/cancelJob`. retry·apply 없음 |
| `BillingProvider` | `lib/billing/plans.ts` | `notConnectedBilling` | `startCheckout`만. 사용량·구독 조회 없음 |
| 자막 스타일·테마 동기화 | `lib/captions/store.ts`, `lib/theme/store.ts` | localStorage 직접 호출 | 저장소 추상화 없음 |

---

## 3. 프론트엔드 ↔ 백엔드 연결 지점

```
[브라우저]
  AuthProvider ───────────── Supabase Auth (직접, publishable key)
  ProjectRepository ──┬── local (localStorage, 게스트·기본)
                      └── remote → lib/api/client.ts → FastAPI /api/v1/projects, /tracks, /cues
  CaptionAiProvider ─────── lib/api → FastAPI /api/v1/ai/jobs (5초 polling 유지)
  BillingProvider ───────── lib/api → FastAPI /api/v1/plans, /usage, /subscription
  설정 저장소(신규) ──────── lib/api → FastAPI /api/v1/settings
  미디어 업로드(신규) ────── FastAPI /media/upload-url → Supabase Storage 서명 URL로 직접 PUT

[FastAPI] ── JWT 검증(Supabase JWKS) ── PostgreSQL(Supabase) / Storage(service key, 서버 전용)
          └─ Celery(Redis) ── AI Worker(FFmpeg, Faster Whisper, pyannote, 오디오 분류)
```

- 인증 토큰: 브라우저 Supabase 세션의 `access_token`을 `Authorization: Bearer`로 FastAPI에 전달. FastAPI가 서명·`iss`·`aud`·`exp`를 검증하고 `sub`만 사용자 ID로 사용.
- `proxy.ts`는 세션 갱신만 하며 권한 계층이 아님(코드 주석에도 명시) — 이 원칙 유지.

---

## 4. 재사용 가능한 코드

| 코드 | 재사용 방식 |
|---|---|
| `Cue`, `CueKind`, `CaptionTrack` (`lib/captions/types.ts`) | API 계약의 기준. Pydantic 스키마를 동일 필드로 정의 |
| `cueSchema` (`lib/studio/projects.ts`) | 서버 검증 규칙의 원본: id 1–64자, start ≥ 0, end > start, speaker ≤ 20자, text ≤ 2000자 |
| `CaptionJobStatus`, `CaptionJob`, `AiFeature`, `AI_FEATURES.minimumPlan` | 서버 enum·플랜 권한 표와 1:1 일치시킴 |
| `RepoResult`/`RepoErrorCode`, `REPO_MESSAGES` | 원격 저장소 오류를 같은 코드로 매핑 |
| `useCaptionJobs` 5초 polling | 그대로 사용, provider만 교체 |
| `jobs.ts` 헬퍼 (`jobGroup`, `sortJobs`, `jobProgressLabel`) | 그대로 사용 |
| `PLANS`, `planIncludes` | 서버 플랜 정의와 같은 ID 사용. 가격은 확정 전 |
| `cueToPlainText`, `toSrt`/`toVtt` | 표시 기호(`[화자]`, `[효과음]`, `♪`)는 렌더링 시에만 붙임 → 서버는 원문만 저장 |
| `lib/supabase/env.ts` 비밀키 차단 로직 | 유지. 서버 키는 backend `.env`에만 |
| `safeNextPath` | 비밀번호 재설정 리다이렉트에도 재사용 |

---

## 5. 수정 대상 파일 (최소 범위)

| 파일 | 변경 내용 | STEP |
|---|---|---|
| `lib/studio/repository.ts` | `getProjectRepository()`가 로그인 + API 설정 시 원격 저장소 반환 | 05, 12 |
| `lib/studio/store.ts` | 저장 시 `baseRevision` 전달, `conflict` 상태 처리 | 05 |
| `lib/studio/projects.ts` | 로컬 프로젝트에 `migratedTo?` 필드(선택, 하위 호환) | 05 |
| `lib/ai/types.ts` | `captionAi`를 env 기반 선택으로, `retryJob`/`applyJob` 추가, `error.code` 확장 | 07, 12 |
| `lib/billing/plans.ts` | `BillingProvider`에 사용량·구독 조회 추가, 결제는 기능 플래그 | 13 |
| `lib/auth/schema.ts`, `supabase-auth.ts` | 비밀번호 재설정, 계정 삭제(API 경유), 동의 기록 | 04 |
| `components/studio/ai-dialog.tsx` | 연결 시 동의 → 업로드 → 작업 등록 흐름 | 06, 07 |
| `components/jobs/jobs-view.tsx` | 검토·적용·취소·재시도 버튼 | 07, 12 |
| `components/account/account-view.tsx` | 프로필 수정, 계정 삭제, 사용량 표시 | 04, 13 |
| `lib/captions/store.ts`, `lib/theme/store.ts` | 로그인 시 선택적 서버 동기화(로컬 우선 유지) | 05 |
| `.env.example` | `NEXT_PUBLIC_API_URL` 추가 | 12 |
| `README.md` | 실행 방법·동작 범위 갱신 | 15 |

UI 컴포넌트 구조, 디자인 토큰, 라우트는 변경하지 않습니다.

## 6. 신규 생성 대상 파일

```
backend/
  app/
    main.py                 FastAPI 앱, 미들웨어(요청 ID, CORS), 예외 핸들러
    core/                   config(pydantic-settings), logging(PII 마스킹), security(JWT/JWKS)
    db/                     engine, session, base
    models/                 SQLAlchemy 모델
    schemas/                Pydantic 요청·응답 (Cue 계약 포함)
    repositories/           DB 접근
    services/               비즈니스 로직 (소유권·플랜 검증)
    api/v1/                 라우터: me, projects, tracks, media, ai_jobs, settings, billing, health
    ai/providers/           ASR, diarization, sound, music, translation, correction, alignment (Protocol + 구현)
    workers/                Celery 앱, 태스크, 재시도·타임아웃
    storage/                Supabase Storage 서명 URL
  alembic/                  마이그레이션 (관리 주체 결정 필요, 9절)
  tests/
  Dockerfile, pyproject.toml
docker-compose.yml          api, worker, redis, postgres(로컬 개발용)
lib/api/                    fetch 클라이언트(토큰 첨부, 오류 매핑), remote-repository, ai-provider, billing-provider
docs/backend-architecture.md, docs/ai-pipeline.md, docs/deployment-guide.md, docs/erd.md, docs/api-spec.md
```

---

## 7. 데이터 모델 매핑 주의사항

1. **프로젝트–트랙 구조 차이:** 현재 `StudioProject`는 `language` + `cues` 하나(단일 트랙). DB는 `projects 1 : N caption_tracks 1 : N caption_cues`. 원격 저장소는 프로젝트의 "기본 트랙"을 `StudioProject.cues`로 매핑하고, 다중 트랙(번역)은 별도 API로 추가. 편집기 변경 없이 시작 가능.
2. **시간 단위:** API는 **초(float, 소수 3자리)**. 편집기도 `round(t*1000)/1000`으로 ms 단위 반올림. DB는 `start_ms`/`end_ms` 정수 저장을 권장(부동소수 비교·인덱스 안정) — 변환은 Pydantic 스키마 한 곳에서만. CHECK: `start_ms >= 0`, `end_ms > start_ms`.
3. **Cue ID:** 클라이언트 생성 문자열(`c…`, `demo-…`, 최대 64자). DB PK는 uuid로 두고 `(track_id, client_id)` UNIQUE로 기존 ID 보존.
4. **텍스트 원문 저장:** `text`에 `[ ]`, `♪` 기호를 넣지 않음. 단, SRT 가져오기(`classifyText`)는 이미 기호를 벗겨서 저장하므로 일관됨.
5. **미디어:** 현재 `{kind:"local", name, size}` 메타데이터만. `media_assets`는 업로드 동의한 **음성 파일**에만 행 생성. 로컬 영상 정보는 projects의 jsonb 메타데이터로 유지.
6. **충돌 검사:** `SaveOptions.baseUpdatedAt`이 이미 있지만 시계 기반은 취약 → `projects.revision`(정수) 조건부 업데이트로 대체 권장.
7. **대량 Cue 저장:** 3,000개 Cue 기준 전체 PUT은 약 300–400KB. `PUT /tracks/{id}/cues`는 전체 교체를 유지하되, 변경분(upsert/delete id 목록) 모드를 함께 지원해 자동 저장 트래픽을 줄임.

---

## 8. 기존 기능에 미치는 영향

| 항목 | 영향 | 대책 |
|---|---|---|
| 게스트 모드 | 없음 | env 미설정·비로그인 시 항상 로컬 저장소. 기존 테스트 유지 |
| 로컬 영상 재생 | 없음 | 미디어 업로드는 AI 요청 + 동의 시에만 |
| 자동 저장 | 원격 시 지연·실패 가능 | 기존 `pending/error` 상태 재사용, `conflict`·`offline` 추가 |
| 로컬 데이터 | 서버로 자동 전송 없음 | 로그인 후 "이전할까요?" 선택형, 원본 보존 |
| 인증 화면 | 기능 추가만 | 비밀번호 재설정 페이지 신규(경로 추가) |
| 빌드 | Python 코드는 Next 빌드와 분리 | `backend/`를 tsconfig·eslint 대상에서 제외 확인 필요 |

---

## 9. 결정이 필요한 사항

1. **마이그레이션 관리 주체** — 권장: **Alembic 단일 관리**. RLS 정책·`auth.users` 트리거·Storage 정책도 Alembic에서 `op.execute()` SQL로 작성하고, Supabase 대시보드에서 DDL을 직접 수정하지 않음. (대안: Supabase CLI `supabase/migrations`를 주체로 두고 SQLAlchemy는 읽기 전용 모델 — 이 경우 Alembic은 사용하지 않음.)
2. **기존 Supabase 스키마 확인** — `docs/supabase-auth.md`에 `profiles` 자동 생성 트리거와 6개 테이블 RLS 확인 SQL이 있지만, 실제 DB에 무엇이 있는지는 이 환경에서 확인할 수 없음(`.env.local` 값이 비어 있음). STEP 03 전에 SQL Editor에서 아래 결과를 공유받아야 기존 테이블·enum을 보존한 마이그레이션을 쓸 수 있음.
   ```sql
   select table_name from information_schema.tables where table_schema = 'public';
   select t.typname, e.enumlabel from pg_type t join pg_enum e on e.enumtypid = t.oid order by 1;
   select tgname from pg_trigger where tgrelid = 'auth.users'::regclass and not tgisinternal;
   ```
3. **브랜치·커밋 방식** — 이번 지시는 "feature 브랜치 사용", 이전 합의는 "main에 직접 커밋". 현재 `feat/caption-access-product-pages`에 Supabase 인증 작업이 **미커밋** 상태.

---

## 10. 개발 순서

| STEP | 내용 | 선행 조건 |
|---|---|---|
| 02 | `backend/` 골격, 설정, DB 세션, Alembic 초기화, 헬스체크, 요청 ID, 공통 오류, Docker Compose | Python 3.11, Docker (로컬 확인됨) |
| 03 | 스키마·RLS·ERD | 9-1, 9-2 결정 |
| 04 | JWT 검증, `/me`, 동의 기록, 비밀번호 재설정, 계정 삭제 | Supabase 프로젝트 env |
| 05 | 프로젝트·트랙·Cue API, 원격 저장소, 충돌 검사, 로컬 이전 | 03, 04 |
| 06 | 서명 URL 업로드, 서버 검증(ffprobe), 7일 보관 삭제 | Storage 버킷 |
| 07 | Celery 작업 시스템, 상태 전이, 실제 진행률 | Redis |
| 08–10 | ASR → 화자 분리 → 효과음·음악 → 번역·교정·싱크 | 모델 검증 |
| 11–12 | API 정리·프론트 연결 | |
| 13–15 | 사용량·플랜, 보안 점검, 테스트·배포 | |

---

## 11. 예상 위험 요소

| 위험 | 내용 | 대응 |
|---|---|---|
| GPU 없음 | 로컬 개발 PC에 NVIDIA GPU 없음(`nvidia-smi` 없음). Faster Whisper `large-v3` CPU 처리는 실시간보다 느림 | 개발은 `small`/`medium` + int8, 운영 GPU 워커 분리. 처리 시간 실측 후 요금 결정 |
| pyannote 라이선스 | `pyannote/speaker-diarization-3.1`은 Hugging Face 약관 동의·토큰 필요(MIT, 모델 접근은 gated) | 토큰은 워커 env만. 미설정 시 화자 분리 "미연결" |
| 효과음 분류 정확도 | PANNs/YAMNet은 AudioSet 527 클래스, 한국어 설명 매핑 필요. 오탐 가능 | 신뢰도 임계값 + 모두 검토 대상(`needs-review`), 사전에 없는 소리는 생성 안 함 |
| 브라우저 음성 추출 | `MediaRecorder`/WebCodecs 지원 편차, 대용량 영상 메모리 | 지원 브라우저만 추출, 미지원 시 "음성만 추출 불가 — 별도 동의 후 영상 업로드" 또는 불가 표시 |
| Supabase JWT 방식 | 신규 프로젝트는 비대칭 키(JWKS, ES256/RS256), 구형은 HS256 공유 비밀 | JWKS 우선 + HS256 대체 설정, 둘 다 `aud=authenticated` 검증 |
| 이중 접근 경로 | 브라우저가 Supabase에 직접 쿼리 vs FastAPI 경유 | 데이터 접근은 FastAPI로 일원화, RLS는 최종 방어선으로 유지 |
| FastAPI의 DB 연결 권한 | service role/postgres 연결은 RLS를 우회 | 모든 쿼리에 `owner_id = :user_id` 조건(서비스 계층) + 테스트로 IDOR 검증 |
| Next.js 16 변경점 | `middleware`→`proxy` 등 학습 데이터와 다른 API | 프론트 수정 시 `node_modules/next/dist/docs/` 확인 |
| Windows 개발 환경 | Celery는 Windows 네이티브 미지원(prefork) | 워커·Redis는 Docker로 실행 |
| 비용 미확정 | 요금제 분량·가격 미확정 | 사용량 기록만 먼저, 한도는 설정값으로 |
