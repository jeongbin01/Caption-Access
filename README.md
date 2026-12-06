# Caption Access

> 대사뿐 아니라 **화자·효과음·음악**까지 전하는 AI CC(Closed Captions) 자막 플랫폼. 자막을 만들고, 고치고, 내가 읽기 편한 모양으로 보는 곳.

```
[지훈] 오늘 무슨 일이 있었어?
[민지] 아무것도 아니야.
[문이 세게 닫히는 소리]
♪ 긴장감 있는 배경음악 ♪
```

- 버전: **v1.0 (개인 프로젝트·포트폴리오)**. 정식 서비스 배포와 결제는 개발 범위에서 제외했습니다.
- 상태: **v1.0 조건부 완료(최종 승인 대기, 2026-12-05)** — 백엔드 376·Vitest 197·Playwright 14 통과, 외부 연결 0건. 실제 SMTP 받은편지함 수신만 메일 계정 설정 문제로 미확인(18장).
- 개발 기록: [개발 로드맵](docs/DEVELOPMENT_ROADMAP.md) · [STEP 09 최종 점검 보고서](docs/STEP_09_REPORT.md) · [포트폴리오 정리](docs/PORTFOLIO.md)

---

## 1. 프로젝트 소개

Caption Access는 청각장애인·농인·난청인·인공와우 사용자·노년층과, 이들을 위해 자막을 만드는 영상 제작자를 위한 웹 서비스입니다.

- 영상이나 음성을 올리면 **내 컴퓨터(서버) 안의 AI 모델**이 대사·화자·효과음·음악을 찾아 CC 자막 초안을 만듭니다. 외부 AI API로 미디어를 보내지 않습니다.
- 사람이 **검토 화면**에서 확인하고 고친 뒤 자막에 적용합니다. AI 결과를 검토 없이 확정하지 않습니다.
- 자막은 스튜디오에서 편집하고 SRT·WebVTT로 내보낼 수 있습니다.
- 시청자는 글꼴·크기·배경·화자 색을 자기에게 맞게 바꿔서 봅니다.

## 2. 개발 배경

국내 영상 대부분은 자막이 없거나, 있어도 **대사만** 옮긴 자막입니다. 자동 자막도 대부분 음성 인식 결과를 그대로 보여 줄 뿐, 누가 말하는지, 어떤 소리가 났는지, 음악이 흐르는지는 알려 주지 않습니다. 소리를 듣지 못하는 시청자에게는 이 정보가 장면을 이해하는 데 꼭 필요합니다.

## 3. 청각 접근성 문제

| 문제 | 시청자에게 생기는 일 |
|---|---|
| 화자 정보 없음 | 여러 사람이 대화하면 누가 한 말인지 알 수 없음 |
| 효과음·환경음 없음 | 문이 닫히거나 전화가 울리는 등 줄거리에 중요한 소리를 놓침 |
| 음악 정보 없음 | 장면의 분위기와 긴장감이 전해지지 않음 |
| 고정된 자막 모양 | 저시력·노년층은 작은 글씨, 낮은 대비를 읽기 어려움 |
| 제작 비용 | 사람이 처음부터 CC 자막을 만들면 시간이 많이 들어 제작자가 포기함 |

## 4. 개발 목적

1. AI가 **CC 자막 초안**(대사·화자·효과음·음악)을 만들어 제작 시간을 줄인다.
2. 사람이 **검토·수정**해서 정확한 자막으로 완성한다(AI 결과를 검토 없이 확정하지 않음).
3. 시청자가 **자기에게 맞는 자막 모양**을 고르게 한다(사이트 테마와 독립).
4. 사용자 미디어를 **외부 AI 서비스로 보내지 않는다**(모든 모델을 로컬에서 실행).
5. 외부 인증·저장 서비스 없이 **자체 백엔드**로 계정과 데이터를 지킨다.

## 5. 주요 기능

| 영역 | 기능 |
|---|---|
| 계정 | 이메일 가입(약관·개인정보 동의 기록), 이메일 인증(24시간)·재발송, 로그인·로그아웃, 세션 유지·자동 갱신, 비밀번호 재설정(30분)·변경, 프로필 이름, 회원 탈퇴(이메일+비밀번호 확인, 모든 데이터·파일 삭제) |
| 프로젝트 | 내 영상으로 새 프로젝트, 자막 파일로 시작, 샘플 연습, 계정 저장(자동 저장·충돌 감지)·브라우저 저장, 이름 변경, 삭제 |
| 미디어 | 영상·음성 업로드(동의 창, 진행률, 취소), 형식·MIME·파일 시그니처 검사, 최대 500MB, 서명 링크로 재생·탐색, 링크 만료 시 자동 갱신, 삭제 |
| AI CC 자막 | 음성 인식(한국어·영어), 화자 분리, 효과음·환경음, 음악(악기 표시), 자막 통합과 품질 검사, 검토가 필요한 자막 표시 |
| AI 작업 | 대기·처리 단계 표시, 대기 중·처리 중 취소, 재시도, 중복 요청 방지, 월 사용량 한도, 작업 상태 화면(`/jobs`) |
| 검토 화면 | 종류별 필터(대사·효과음·음악), 원문과 비교, 수정, 화자 이름 바꾸기, 선택 적용·전체 적용·버리기, 기존 자막과 시간 겹침 경고 |
| 자막 스튜디오 | 목록·영상·속성·타임라인, 추가·수정·삭제·나누기·합치기, 시간 조절, 실행 취소·다시 실행(200단계), 품질 검사(빈 자막·겹침·읽기 속도), SRT·WebVTT 가져오기·내보내기, TXT 대본 |
| 시청 | 로컬 영상+자막 재생(업로드 없음), 자막 켜기·끄기·언어·속도, 영상별 위치 기억, 자막 전체 텍스트 |
| 자막 모양 | 글꼴·크기·굵기·색·배경·불투명도·테두리·그림자·간격·위치, 화자별 색, 효과음·음악 색, 프리셋 6종, 가독성(대비) 검사 |
| 사이트 테마 | 대표 색 하나로 21개 UI 토큰 자동 생성, 고급 수동 설정, 개수 제한 없는 테마, WCAG 2.2 AA 대비 검사와 보정 제안 |

## 6. 기술 스택

| 영역 | 사용 |
|---|---|
| 프론트엔드 | Next.js 16(App Router), React 19, TypeScript, Tailwind CSS v4, shadcn/ui(Base UI), Zod, Sonner |
| 백엔드 | Python 3.11, FastAPI, SQLAlchemy 2, Alembic, Pydantic Settings |
| 데이터 | PostgreSQL 16(행 수준 보안 RLS), Redis 7(작업 큐·속도 제한) |
| 비동기 처리 | Celery(AI 큐·메일 큐), Celery Beat(복구·정리 주기 작업) |
| AI | faster-whisper small(CTranslate2 int8), sherpa-onnx(pyannote segmentation 3.0 + 3D-Speaker ERes2Net), CED-tiny int8, FFmpeg |
| 인증 | Argon2id, JWT(HS256) HttpOnly 쿠키, refresh 회전, HMAC CSRF 토큰 |
| 인프라 | Docker Compose(postgres, redis, api, worker, beat, mailpit), 로컬 볼륨 또는 S3 호환 저장소 |
| 테스트 | pytest, Ruff, Vitest, Playwright(실제 AI·테스트 DB 사용) |
| 패키지 | pnpm(프론트엔드), pip(백엔드, `backend/pyproject.toml`) |

## 7. 시스템 아키텍처

```
브라우저 (Next.js, localhost:3000)
  │  fetch(credentials: include) · HttpOnly 쿠키 · X-CSRF-Token
  ▼
FastAPI API (localhost:8000) ─────────────┬── PostgreSQL 16 (RLS: 사용자별 행 접근)
  /api/v1/auth  /me  /projects  /media    ├── Redis 7: 속도 제한 · Celery 브로커
  /ai/jobs  /settings                     └── Storage: 로컬 볼륨(app-data) 또는 S3
  │  AI 요청: 작업 행 생성 → 큐에 메시지
  ▼
Celery Worker (동시 1개, 메모리 상한 2,560MiB)
  FFmpeg 음성 추출(16kHz WAV)
   → 음성 인식(faster-whisper + VAD)
   → 화자 분리(자식 프로세스: pyannote seg + 3D-Speaker)
   → 효과음·음악 태깅(CED-tiny, 한 번 실행을 둘이 공유)
   → CC 자막 통합·품질 검사 → 결과 저장 → 사용량 정산
Celery Beat: 멈춘 작업 복구, 유실된 대기 메시지 재전송, 보관 기간 지난 파일 정리
모델 파일: model-cache 볼륨 (API는 읽기 전용) · 작업 중 외부 다운로드 없음
```

## 8. 프로젝트 폴더 구조

```
app/                      Next.js 화면
  (app)/                  앱 셸: dashboard, library, studio, watch, jobs, account, settings/*
  (marketing)/            랜딩(/), 요금제(/pricing)
  login/ signup/ reset-password/ auth/   인증 화면(이메일 인증·재설정 링크 처리)
components/               화면 컴포넌트 (studio, auth, account, dashboard, library, jobs, captions, player …)
lib/
  auth/                   API 인증 클라이언트(쿠키·CSRF·탭 동기화), 메일 링크 토큰
  api/                    API 호출·오류 처리
  ai/                     AI 작업 요청·상태, 검토 결과 변환
  captions/               자막 모델, SRT·WebVTT 파서·내보내기
  studio/                 편집 엔진(Undo/Redo), 저장소(브라우저·계정), 클라우드 미디어
  color/ theme/           색 변환, 대비 계산, 테마 토큰
backend/
  app/api/v1/             FastAPI 라우터
  app/services/           인증, 메일, AI 작업, 사용량, 저장소 로직
  app/ai/                 음성 추출, 음성 인식, 화자 분리, 효과음·음악, 자막 통합, 모델 관리
  app/workers/            Celery 앱, AI 작업, 메일 작업, 주기 작업
  app/storage/            로컬·S3 저장소
  alembic/                DB 마이그레이션(0001~0003)
  tests/                  단위·통합 테스트(통합은 테스트 DB에서만)
e2e/                      Playwright 테스트와 격리 실행 스크립트
docs/                     설계·보고서 (STEP 06~09, 보안·성능 원본 결과)
docker-compose.yml
```

## 9. Docker 실행 방법

필요한 것: Docker Desktop(메모리 4GB 이상 권장), Node.js 20+, pnpm.

```bash
# 1) 환경변수 (값은 직접 채우기, 아래 10장)
cp .env.example .env
echo "NEXT_PUBLIC_API_URL=http://localhost:8000" > .env.local

# 2) 백엔드 컨테이너
docker compose up -d --build
docker compose exec api alembic upgrade head

# 3) AI 모델 한 번만 내려받기 (model-cache 볼륨)
docker compose exec worker python -m app.ai.models download
docker compose exec worker python -m app.ai.models status

# 4) 프론트엔드
pnpm install
pnpm dev                      # http://localhost:3000
```

| 서비스 | 주소(로컬만 열림) | 설명 |
|---|---|---|
| 프론트엔드 | http://localhost:3000 | `pnpm dev` |
| API | http://localhost:8000/api/docs | Swagger. `GET /api/v1/health`, `/health/ready`(DB·Redis 실제 확인) |
| PostgreSQL | 127.0.0.1:15432 | 볼륨 `postgres-data` |
| Redis | 127.0.0.1:6379 | 볼륨 `redis-data`(AOF) |
| Mailpit(선택) | http://localhost:8025 | `COMPOSE_PROFILES=mailpit` + `MAIL_PROVIDER=mailpit` |

- 프론트엔드와 API는 둘 다 `localhost`로 접속하세요. `127.0.0.1`은 다른 사이트로 취급되어 쿠키가 전달되지 않습니다.
- 모든 포트는 `127.0.0.1`에만 열립니다. 컨테이너는 root가 아닌 `appuser`로 실행합니다.
- 정지: `docker compose stop`. **`docker compose down -v`는 DB·업로드·모델 볼륨을 지우므로 쓰지 마세요.**

## 10. 환경변수 설정

전체 목록과 설명은 [`.env.example`](.env.example)에 있습니다. 비밀값은 `.env`에만 두고 저장소에 올리지 않습니다(`.env*`는 git 제외).

| 변수 | 설명 |
|---|---|
| `NEXT_PUBLIC_API_URL` | 프론트엔드가 부를 API 주소(`.env.local`). 비우면 로그인·서버 기능이 "미연결"로 표시됨. 브라우저에 그대로 노출되므로 비밀값 금지 |
| `POSTGRES_USER` / `POSTGRES_PASSWORD` / `POSTGRES_DB` | 로컬 DB 계정. 기존 볼륨을 만들 때 쓴 값과 같아야 함 |
| `JWT_SECRET_KEY` | 액세스 토큰 서명 키, 32자 이상(`python -c "import secrets; print(secrets.token_urlsafe(48))"`) |
| `APP_BASE_URL` | 메일 링크의 기준 주소(운영은 https, localhost 금지) |
| `MAIL_PROVIDER`, `SMTP_*` | 메일 발송(11·12장) |
| `STORAGE_PROVIDER`, `S3_*`, `MAX_UPLOAD_MB` | 파일 저장소(`local` 기본), 최대 업로드(기본 500MB) |
| `AI_PROVIDER`, `AI_MAX_MEDIA_SECONDS` | 로컬 AI 사용, AI 1건 최대 길이(1800초 = 30분) |
| `WHISPER_*`, `DIARIZATION_*`, `SOUND_*`, `MUSIC_*` | 모델과 임계값. 기본값은 실측으로 정했습니다([AI_SYSTEM.md](docs/AI_SYSTEM.md)) |

운영 설정(`APP_ENV=production`)에서는 약한 설정이면 서버가 시작되지 않습니다: CORS 와일드카드·http, 짧은 JWT 키, 속도 제한 끄기, Secure 아닌 쿠키, localhost 메일 링크, 암호화·인증 없는 SMTP.

## 11. 자체 인증 시스템

Supabase를 쓰다가 마일스톤 A~D에서 **자체 인증으로 바꾸고 Supabase를 완전히 제거**했습니다(실행 코드·패키지·환경변수·컨테이너 참조 0). 자세한 내용: [docs/auth.md](docs/auth.md)

| 항목 | 구현 |
|---|---|
| 비밀번호 | Argon2id. 없는 계정도 같은 계산을 해서 응답 시간으로 가입 여부를 알 수 없음 |
| 세션 | 액세스 JWT 15분(`ca_access`, HttpOnly) + refresh 14일(`ca_refresh`, HttpOnly, `/api/v1/auth` 경로만) |
| 갱신 | refresh는 쓸 때마다 새 토큰으로 회전. 이미 쓴 토큰이 다시 오면 그 세션 계열 전체 폐기 |
| 즉시 무효화 | 로그아웃·비밀번호 변경·재설정 즉시 반영(재설정은 모든 세션 종료) |
| CSRF | 쓰기 요청마다 세션별 HMAC 토큰(`X-CSRF-Token`) + 허용 Origin 확인 |
| 계정 존재 숨김 | 가입·재설정·재발송은 항상 같은 응답, 로그인 실패 문구 동일 |
| 메일 링크 | 토큰은 `#token=` 뒤에 붙음(서버 로그·Referer에 남지 않음), 일회용, 화면이 읽자마자 주소창에서 지움 |
| 속도 제한 | Redis. 로그인 계정당 15분 10회·IP당 50회, 가입 IP당 시간당 10회, 메일 계정당 시간당 3회 |
| 데이터 분리 | PostgreSQL RLS로 사용자 자기 행만 접근. 비밀번호 해시·세션·토큰 표는 사용자 역할로 읽을 수 없음 |

## 12. SMTP 설정 방법

가입 인증·재발송·비밀번호 재설정·변경 안내·탈퇴 안내를 표준 SMTP로 보냅니다. 자세한 내용: [docs/email.md](docs/email.md)

```env
# 개발: 로컬 메일함(외부로 안 나감)
COMPOSE_PROFILES=mailpit
MAIL_PROVIDER=mailpit

# 실제 발송 예: 네이버 메일
MAIL_PROVIDER=smtp
SMTP_HOST=smtp.naver.com
SMTP_PORT=465
SMTP_SSL=true
SMTP_USER=아이디@naver.com
SMTP_PASSWORD=<비밀번호 또는 애플리케이션 비밀번호>
SMTP_FROM_EMAIL=아이디@naver.com     # SMTP_USER와 같아야 함
APP_BASE_URL=http://localhost:3000
```

1. 네이버 메일 → 환경설정 → POP3/IMAP 설정 → **POP3/SMTP 사용: 사용함**
2. 2단계 인증을 쓰면 내정보 → 보안설정 → **애플리케이션 비밀번호**를 만들어 `SMTP_PASSWORD`에 넣기(로그인 비밀번호로는 SMTP 로그인 불가)
3. `docker compose up -d api worker`로 설정 반영(볼륨·데이터 유지)
4. 확인: `docker compose exec api python -m app.tools.mail_check 받을주소`

- SMTP가 실패해도 개발용 메일함으로 몰래 바꾸지 않습니다. 실패는 로그에 남고, 운영에서는 Worker가 재시도합니다(인증 실패·5xx는 재시도하지 않음).
- 개인 메일 계정은 하루 발송량 제한이 있어 운영용으로는 권장하지 않습니다(도메인 발신 서비스 권장, docs/email.md 4장).

## 13. AI 모델 구성

모든 모델은 CPU에서 로컬로 실행하며, 처리 중 외부 연결이 없음을 실측했습니다(15장). 자세한 내용: [docs/AI_SYSTEM.md](docs/AI_SYSTEM.md)

| 역할 | 모델 | 라이선스 | 비고 |
|---|---|---|---|
| 음성 인식 | faster-whisper **small**, int8 | MIT | 한국어·영어, Silero VAD로 무음 구간 제외 |
| 화자 분리 | sherpa-onnx + pyannote segmentation 3.0 + **3D-Speaker** ERes2Net | MIT / Apache-2.0 | 자식 프로세스에서 실행(취소·시간 초과 시 즉시 종료) |
| 효과음·환경음 | **CED-tiny** int8 (AudioSet 527종 → 36종 매핑) | Apache-2.0 | 2초 창, 0.5초 간격 |
| 음악 | CED-tiny 결과 재사용(추가 모델 없음) | - | 3초 이상, 피아노·기타·바이올린·드럼 표시 |
| 자막 통합 | 자체 구현(`fusion.py`, `caption_quality.py`) | - | 대사 우선, 겹침·읽기 속도·빈 자막 검사, 검토 필요 표시 |

- 화자 분리 비교용으로 받은 WeSpeaker는 연구 목적 라이선스라 운영에 쓰지 않습니다.
- onnxruntime의 Microsoft 텔레메트리는 `ORT_DISABLE_TELEMETRY=1`로 꺼 두었습니다(STEP 08에서 발견·수정).

## 14. AI 자막 사용 방법

1. 로그인 → **AI Caption Studio**(`/studio`) → **내 영상으로 시작**에서 영상을 고릅니다(이 단계에서는 업로드하지 않음).
2. 영상 아래 **클라우드 파일**에서 파일을 올립니다. 처음 한 번 **업로드 동의**를 확인해야 하며, 동의 없이는 어떤 파일도 처리하지 않습니다.
3. 툴바의 **AI 생성 → AI 자막 생성**에서 음성 언어와 요청할 작업(대사·화자·효과음·음악)을 고르고 요청합니다. 서버는 파일에서 음성만 추출해 로컬 모델로 처리합니다.
4. 진행 상황은 스튜디오와 **AI 작업 상태**(`/jobs`)에 단계별로 표시됩니다. 대기 중·처리 중 언제든 취소할 수 있습니다.
5. 끝나면 **검토 화면**에서 자막을 확인하고 고친 뒤 골라서 적용하거나 전체 적용합니다. 검토가 필요한 자막은 따로 표시됩니다.
6. 스튜디오에서 다듬고 **내보내기 → SRT / WebVTT**로 저장합니다.

- 한 번에 1건, 최대 30분 길이, 최대 500MB. 월 사용량을 넘으면 요청이 막히고 안내가 나옵니다.
- 취소·실패한 작업은 예약한 사용량을 돌려받습니다. 사용량은 파일 헤더가 아니라 **실제 디코딩한 길이**로 계산합니다.

## 15. 테스트 실행 방법

```bash
# 프론트엔드
pnpm typecheck && pnpm lint && pnpm test      # TypeScript, ESLint, Vitest
pnpm build

# 백엔드 단위 테스트(실제 서비스에 접속하지 않음)와 Ruff
cd backend
.venv/Scripts/python -m pytest
.venv/Scripts/ruff check . && .venv/Scripts/ruff format --check .
```

**통합 테스트**는 별도 테스트 DB(`caption_access_test`)에서만 실행합니다. 처음 한 번 DB를 만드는 방법은 [docs/database.md](docs/database.md)를 참고하세요.

```bash
docker compose exec api sh -c 'export DATABASE_URL="${DATABASE_URL%/*}/caption_access_test" REDIS_URL=redis://redis:6379/5; RUN_INTEGRATION=1 python -m pytest tests'
```

메모리가 적은 PC에서는 그룹별로 나눠 순차 실행하고 로그를 호스트 폴더에 남기는 `sh docs/security/step09/run_backend_tests.sh`를 쓸 수 있습니다(E2E 컨테이너 `ca-pw` 실행 중일 때, 중단 뒤 다시 실행하면 이어서 진행).

**Playwright**는 개발 환경과 분리된 API·Worker·화면을 따로 띄워 실제 AI로 실행합니다(테스트 DB, Redis DB 5, 메일은 파일로 저장).

```bash
sh e2e/backend.sh up            # 격리 API :8002 + 전용 Worker (컨테이너 ca-pw)
sh e2e/frontend.sh build        # 테스트용 빌드(.next-e2e, 개발 서버의 .next와 분리)
sh e2e/frontend.sh start        # http://localhost:3100
pnpm exec playwright test       # 14개, 1개씩 순서대로(약 4분)
docker stop ca-pw               # 끝나면 정지
```

- 테스트 영상(`e2e/.fixtures/`)은 git에 포함되지 않습니다(직접 만든 TTS 음성과 CC0 음원으로 만든 파일).
- 실제 AI를 쓰므로 Docker에 메모리 여유가 있어야 합니다. 백엔드 통합 테스트와 Playwright를 동시에 실행하지 마세요(같은 테스트 DB를 씀).

## 16. 성능 최적화

STEP 07에서 실제 Worker로 측정했습니다. 측정 환경: i5-1135G7(8스레드), RAM 7.8GB, GPU 없음, Docker 메모리 3.7GiB, Worker 동시 1개. 원본 데이터: [docs/perf/step07/](docs/perf/step07/)

| 항목 | 결과 |
|---|---|
| 처리 속도(10분 파일, 전체 CC) | 351초, 실시간 대비 0.58배(최적화 전 기준값) |
| 긴 파일 | 30분 982초(최대 1,874MiB), 60분 1,717초(최대 2,386MiB, 상한 2,560MiB 안) |
| 화자 분리 취소 반응 | **16분 51초 → 0.9초**(화자 분리를 자식 프로세스로 옮기고 취소 시 종료) |
| 효과음 분석 메모리 | **209MiB → 170MiB**(WAV 직접 읽기, 중간 복사 제거) |
| 작업 후 잔류 메모리 | **876MiB → 711MiB**(단계마다 `malloc_trim`, A/B 2회 같은 방향) |
| 대기 메시지 유실 | Redis가 데이터 없이 재시작해도 오래 대기한 작업을 찾아 다시 보냄(중복 실행·중복 정산 0) |
| 장애 복구 | 정상·취소·재시도·Worker 재시작·중복 메시지·Redis 장애·메시지 유실·원본 누락·시간 초과·OOM 모의·동시 5명 확인 |

자세한 결과는 [STEP_07_REPORT.md](docs/STEP_07_REPORT.md)에 있습니다. 3시간 미디어와 실제 OOM은 측정하지 않았습니다.

## 17. 보안 적용

STEP 08에서 공격을 재현해 취약점 6건을 찾아 고쳤고, STEP 09에서 다시 확인했습니다. 자세한 내용: [STEP_08_REPORT.md](docs/STEP_08_REPORT.md), [STEP_09_REPORT.md](docs/STEP_09_REPORT.md)

| 발견·수정 | 내용 |
|---|---|
| FFmpeg 재생목록 위장 | MP3로 위장한 재생목록이 같은 폴더의 다른 파일을 읽음 → 확장자별 형식 고정, `file` 프로토콜만 허용 |
| 길이 헤더 위조 | 2초로 위조한 파일로 길이 제한·정산 회피 → 실제 디코딩한 길이로 판단·정산 |
| AI 외부 전송 | onnxruntime 텔레메트리가 Microsoft로 연결 → 비활성화, 전체 파이프라인 외부 연결 0건 확인 |
| 자막 끼워넣기 | 화자 이름 줄바꿈으로 내보낸 SRT·VTT에 다른 자막이 생김 → 내보내기·가져오기 정리 |
| 정규식 지연 | 특정 입력 한 줄에 약 10초 → 약 3ms |
| 클릭재킹 | `X-Frame-Options: DENY` |

그 밖에 적용한 것: 업로드 확장자·MIME·시그니처 3중 검사, 서명 링크(만료·변조 거부, `nosniff`, `default-src 'none'; sandbox`), 사용자별 접근 차단(남의 id 19개 경로 모두 404), 상태 변경 28개 경로 CSRF·Origin 검사, 로그의 이메일·토큰 마스킹(API·Worker), 탈퇴 시 사용자 행 0·파일 삭제, 보관 기간 지난 원본 자동 삭제, 비밀값 저장소·이미지·git 이력 0건, 컨테이너 비 root·로컬 포트만.

## 18. 현재 제한사항

- **실제 SMTP 수신 미확인(BLOCKED)**: 앱의 메일 흐름(인증·재발송·재설정 링크, 일회용, 만료)은 테스트 메일함으로 검증했지만, 실제 SMTP 서버 로그인이 거부(535)되어 실제 발송·받은편지함 수신은 0통입니다(12장 설정 필요). 그래서 v1.0은 **조건부 완료**입니다. [STEP_09_REPORT.md](docs/STEP_09_REPORT.md)
- **AI 정확도**: 정답 자막이 있는 공개 평가 세트로 측정하지 않았습니다. 목소리가 비슷한 두 사람이 빠르게 주고받으면 한 화자로 합쳐질 수 있고, 언어를 한국어로 고정하면 섞인 영어 구간이 빠질 수 있습니다. 개 짖는 소리·발걸음·실제 전화벨은 허가된 음원이 없어 확인하지 못했습니다.
- **처리 구조**: GPU 없이 CPU에서 한 번에 1건만 처리합니다. 사용자별 순번이 없어 긴 파일이 뒤의 짧은 작업을 기다리게 합니다.
- **보안 정책 결정 대기**: CSP 전체 적용, Redis 장애 시 로그인 속도 제한(현재 통과시킴), AI 요청 횟수 제한.
- **의존성 취약점(조치 승인 대기)**: 운영 의존성은 0건. 개발 도구 경로의 `cross-spawn`·`minimatch`(pnpm audit 6건)와 이미지의 설치 도구 `pip`·`setuptools`(OSV 8건)는 업그레이드 승인이 필요합니다.
- **AI 취소 반응**: 화자 분리 중 취소는 약 1초 안에 멈추지만, 음성 인식 중 취소는 Whisper가 한 구간을 끝낼 때까지(실측 13.8초) 계산이 이어집니다. 화면은 바로 취소되고 정산되지 않습니다.
- **외부 리소스**: 화면 글꼴을 Google Fonts에서, 분석 스크립트를 Vercel Analytics에서 불러옵니다(로컬에서는 Analytics 스크립트가 404). 사용자 미디어와는 관계없습니다.
- **검증 범위**: 브라우저 테스트는 Chromium만, 저장소는 로컬 볼륨만(S3는 실제 서비스 없이 미검증) 확인했습니다.
- **범위 밖**: 결제(요금제 화면의 가격은 임시이며 결제는 연결되지 않음), 번역·AI 교정, 정식 서비스 배포·도메인.
