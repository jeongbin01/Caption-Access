# STEP 09 보고서 — 전체 시스템 작동 점검과 최종 개발 완료 판정

- 기간: 2026-12-05 11:0x ~ 17:10 UTC. 13:18 UTC PC 절전·16:40 UTC 재부팅으로 멈췄다가 복구해 이어서 진행(10.5장)
- 목표: Caption Access **v1.0 개인 프로젝트** 전체를 실제로 실행해 점검하고, 찾은 결함만 고쳐 개발을 마무리합니다. 기존 STEP 10(통합 점검)은 이 단계에 합쳤고, STEP 11(정식 배포)은 범위에서 제외했습니다.
- 판정 표기: **PASS** 실제로 실행해 확인함 · **FAIL** 문제가 남음 · **BLOCKED** 사용자 조치·승인이 있어야 진행 가능 · **NOT TESTED** 실행하지 않음(이유 표기)
- 원본 결과: [`docs/security/step09/`](security/step09/) (테스트 로그, 점검 스크립트, 외부 연결 감시 기록). 진행 기록: [STEP_09_PROGRESS.md](STEP_09_PROGRESS.md)
- 커밋하지 않았습니다(요청 시에만 커밋).
- 단계 상태: STEP 01~07 완료(승인), STEP 08 완료(승인 대기), STEP 09 **조건부 완료(최종 승인 대기)**. 결과 요약은 13장.
- 추가(2026-12-05 17:30~19:40 UTC, STEP 09-04): 네이버 SMTP 대신 기존 Supabase 프로젝트의 Auth로 인증·재설정 메일을 보내도록 연동(3.3장). Mailjet 시도는 사용자 요청으로 해당 변경만 원복.

## 1. 전체 검증 환경

| 항목 | 내용 |
|---|---|
| 호스트 | Windows 11, i5-1135G7(8스레드), RAM 7.8GB(점검 중 여유 0.7~1.0GB), GPU 없음, Docker Desktop(WSL2) 메모리 3.7GiB |
| 개발 환경 | `docker compose`: api(:8000), worker(메모리 상한 2,560MiB, 동시 1), beat, postgres(:15432), redis(:6379), mailpit(:8025). 프론트엔드 `pnpm dev`(:3000) |
| 격리 테스트 환경 | 컨테이너 `ca-pw`(Worker 이미지): API :8002 + 전용 Celery Worker, **테스트 DB `caption_access_test`**, **Redis DB 5**, 임시 저장소 `/tmp/e2e-storage`, 메일은 파일 메일함(`/tmp/e2e-outbox`), 링크 기준 `http://localhost:3100` |
| 테스트 프론트엔드 | `.next-e2e` 프로덕션 빌드를 :3100에서 실행(개발 서버의 `.next`와 분리) |
| 쓰기 보호 | 테스트 사용자 스크립트·통합 테스트·점검 스크립트는 DB 이름이 `_test`로 끝나지 않으면 실행을 거부합니다. 개발 DB·개발 Redis에는 테스트 데이터를 쓰지 않았습니다(10.4장) |
| 메모리 대응 | 메모리 확보를 위해 점검 중 `pnpm dev`를 잠시 멈췄고, 백엔드 테스트와 프론트엔드·브라우저 테스트를 동시에 돌리지 않았습니다 |

## 2. 인프라 검증 — PASS

근거: `infra.txt`

- `docker compose config` 정상, 6개 서비스 실행(postgres·redis·mailpit healthy).
- API Health 200, Readiness 200(DB·Redis 실제 연결), `pg_isready` 정상, Redis PONG, Worker Ping 1 node(동시 1, prefetch 1).
- Beat 주기 작업: `ai.recover_stale` 300초, `media.purge_expired` 3600초 — 실제 실행 로그와 결과(`requeued 0`, `purged 0`) 확인.
- 모델 상태: Whisper small, pyannote segmentation 3.0, 3D-Speaker ERes2Net(사용 중), CED-tiny 모두 `ready`(모델 볼륨). 비교용 WeSpeaker는 받아만 두고 사용하지 않음.
- 저장소: local, 경로 존재·쓰기 가능.
- 제한값: Worker `mem_limit` 2,560MiB·`appuser`, `AI_MAX_MEDIA_SECONDS=1800`(30분), `MAX_UPLOAD_MB=500`, `app.ai` import 뒤 `ORT_DISABLE_TELEMETRY=1`.
- Supabase: 실행 코드·패키지(`package.json`, lockfile, 백엔드 의존성)·컨테이너 환경변수의 참조 **0**. 남은 언급은 기록으로 보존한 마이그레이션·stub SQL과 그것을 확인하는 테스트뿐입니다(`static-checks.txt`).

## 3. 인증 및 이메일 검증

### 3.1 브라우저 흐름 — PASS

새 Playwright 스펙 `e2e/auth.spec.ts`(4개)를 만들어 실제 화면으로 확인했습니다. 메일은 격리 API의 파일 메일함에서 읽어 링크를 그대로 열었습니다.

| 시나리오 | 확인한 것 |
|---|---|
| 가입·인증 | 입력 검증(`aria-invalid`), 가입 안내, 인증 메일(24시간 안내·직접 가입하지 않았다면 안내), 미인증 로그인 거부, **재발송 시 이전 링크 만료**, 새 링크로 인증 성공(주소창 토큰 삭제), 같은 링크 재사용 거부, 잘못된 토큰 거부, 이미 가입된 주소로 가입 시 같은 안내 + "이미 가입된" 메일 |
| 로그인·세션 | 틀린 비밀번호와 없는 계정이 **같은 문구**(계정 존재 숨김), 로그인 후 대시보드 인사말에 이름, 쿠키 `ca_access`·`ca_refresh` 모두 HttpOnly, refresh 경로 `/api/v1/auth`, 새로고침 후 세션 유지, 액세스 쿠키를 지워도 refresh로 복구되며 **refresh 토큰이 회전**, 로그아웃 뒤 게스트 상태·쿠키 없음, **로그아웃 전 쿠키를 복사해 다시 보내도 401** |
| 비밀번호 재설정 | 다른 브라우저 세션을 만들어 둔 뒤 재설정 요청, 재설정 메일(30분 안내), 새 비밀번호 저장, 변경 안내 메일, 같은 링크 재사용 거부, 토큰 없는 주소 안내, **다른 세션 로그아웃**, 이전 비밀번호 거부·새 비밀번호 로그인 |
| 프로필·탈퇴 | 이름 저장·유지, 탈퇴 창: 다른 이메일이면 버튼 비활성, 틀린 비밀번호 경고, 올바르면 삭제(안내 메일), 이후 로그인 불가 |

### 3.2 실제 SMTP 발송·수신 — BLOCKED

- 방법: 사용자가 승인한 주소(SMTP 발신 계정 자신의 주소, 보고서에 적지 않음)로만 인증·재발송·재설정 3통. 격리 환경에서 `MAIL_PROVIDER=smtp`로 바꿔 실제 API 흐름을 실행(`smtp_real.py`).
- 앱 흐름: 가입 202, 재발송 202, **이전 링크 400**, 새 링크 204, 재사용 400, 재설정 요청 202, 재설정 204, 재사용 400, 이전 비밀번호 401 — 모두 기대대로.
- SMTP: 네이버 SMTP(587, STARTTLS, 인증서 검증)에 연결됐지만 **로그인이 거부**되었습니다(`authentication failed`, 재시도 대상 아님). 서버가 메일을 받아들이지 않았으므로 "SMTP 접수"와 "받은편지함 수신" 모두 확인되지 않았습니다. 계정 잠김을 피하려고 반복 시도하지 않았습니다.
- 원인 판단: 코드가 아니라 메일 계정 설정 문제입니다(같은 설정값이 API·Worker·테스트 환경에서 동일). 네이버에서 POP3/SMTP 사용 설정을 켜거나, 2단계 인증을 쓰는 경우 애플리케이션 비밀번호를 써야 합니다([email.md](email.md) 3장).
- SMTP 실패 시 개발용 메일함으로 몰래 전환하지 않고 실패를 로그에 남기는 동작은 의도대로 확인됐습니다.
- **마지막 재확인(17:07 UTC, `smtp-recheck.txt`)**: `.env`는 2026-11-30 이후 바뀌지 않았습니다(첫 시도 12-05 11:27 UTC). 메일을 보내지 않고 로그인만 1회 시도: 연결·STARTTLS·인증서 검증은 성공, **로그인 거부(SMTP 535)**. 설정이 바뀌지 않았으므로 실제 메일 3통은 다시 보내지 않았습니다.
- 기록 구분: **SMTP 실제 발송 0통(서버 접수 0)**, **받은편지함 수신 0통(확인 불가)**. 앱의 메일 생성·토큰·링크 흐름은 테스트 메일함으로 PASS(3.1장).
- 남은 절차: (1) 네이버 메일 → 환경설정 → POP3/IMAP 설정에서 SMTP 사용을 켬 (2) 2단계 인증을 쓰면 네이버 보안 설정에서 애플리케이션 비밀번호를 만들어 `.env`의 `SMTP_PASSWORD`에 넣음 (3) `SMTP_USER`는 아이디, `SMTP_FROM_EMAIL`은 같은 계정 주소 (4) `docker compose up -d api worker`로 설정 반영(재빌드 불필요) (5) `smtp_login_check.py`로 로그인 확인 → 사용자 확인 뒤 `smtp_real.py`로 인증·재발송·재설정 3통 발송 → 받은편지함에서 3통과 링크 동작 확인.

### 3.3 기존 Supabase Auth로 인증·재설정 메일 (STEP 09-04) — 구현·자동 검증 PASS, 실제 발송 승인 대기

- 범위: **회원가입 인증·인증 재발송·비밀번호 재설정 메일만** Supabase Auth가 보냅니다(`AUTH_EMAIL_PROVIDER=supabase`). 계정·Argon2id 비밀번호·JWT·HttpOnly 쿠키·Refresh 회전·CSRF·세션·계정 삭제·데이터 소유권은 모두 FastAPI에 그대로 있습니다. Supabase DB·Storage는 쓰지 않습니다. 그 밖의 메일(비밀번호 변경 알림 등)은 기존 `MAIL_PROVIDER`(개발: Mailpit)로 갑니다.
- 프로젝트: 이전에 쓰던 프로젝트(ref `nhuf…ubtp`)가 **활성 상태**임을 공개 키로 확인(Auth v2.199.0, 이메일 가입 켜짐, 메일 인증 필수). 주소·공개 키는 예전 개발 캐시(`.next/dev`)에서 찾은 한 쌍뿐이며 `.env`에만 넣었습니다. 서버용 secret 키는 쓰지 않으며, 설정 단계에서 secret·service_role 키를 거부합니다.
- 구조(DB 마이그레이션·새 패키지 없음): 기존 일회용 토큰(`auth_tokens`: 목적·사용자·만료·1회 사용)에서 HMAC으로 PKCE verifier를 만들고, Supabase에는 challenge와 돌아올 주소(`?rid=`)만 보냅니다. 링크를 열면 `?rid=…&code=…`로 돌아오고, API가 **토큰 행을 잠근 채 그 토큰의 verifier로만** code를 교환합니다. 이어서 Supabase 계정 이메일 = 로컬 계정 이메일, 흐름 종류(amr)가 목적에 맞는지, 만료를 확인한 뒤 토큰을 사용 처리하고 Supabase 세션은 바로 로그아웃합니다. 자세한 흐름은 [email.md](email.md) 4-1장.
- token_hash + verifyOtp도 검토했습니다. 서버 검증은 가능하지만 Supabase 메일 템플릿을 고쳐야 해서, 기본 템플릿으로도 요청 단위 결합이 되는 PKCE를 택했습니다.
- 메일 디자인: Supabase가 보내는 3종(가입 확인·Magic Link·비밀번호 재설정)용 한국어 HTML 템플릿을 기존 메일과 같은 레이아웃 코드로 만들었습니다(`docs/email-templates/supabase/`, `python -m app.tools.supabase_templates`). 버튼은 Supabase의 `{{ .ConfirmationURL }}`을 그대로 써서 PKCE 확인이 유지됩니다. **대시보드에 붙여 넣는 것은 사용자 조치**이며, 붙여 넣기 전에는 Supabase 기본 영어 메일이 갑니다.
- Supabase 기본 메일 제한(공식 문서): 프로젝트 **팀원 주소로만** 발송, **프로젝트 전체 시간당 2통**, 같은 주소 60초 1회, 운영용 아님. 429면 자동 재시도하지 않고 로그만 남깁니다.

| 보안 검증 (모의 GoTrue, 테스트 DB) | 결과 |
|---|---|
| 가입 인증·재발송·재설정 성공, 새 비밀번호 로그인 | PASS |
| 잘못된 토큰, `rid`만, 일반 Access Token, `rid`+Access Token | PASS(400/422) |
| 만료(Supabase 쪽·우리 토큰 쪽), 이미 사용한 링크, 재발송 후 이전 링크 | PASS(400) |
| 다른 사용자의 code, 다른 요청의 code(verifier 불일치) | PASS(400) |
| 목적 불일치(재설정 링크로 인증, 인증·magic link·password 세션으로 재설정) | PASS(400) |
| 같은 링크 동시 2회 사용 → 1건만 성공 | PASS(204, 400) |
| 비밀번호 재설정 후 기존 세션 무효화, 기존 프로젝트 유지 | PASS |
| Supabase 연결 실패 → 503, 같은 링크로 재시도 가능, 계정 손상 없음 | PASS |
| Supabase 429 → 같은 202 응답, 재시도 1회도 안 함 | PASS |
| 발송 제한(같은 주소 1분 1통 → 429 + Retry-After) | PASS |
| 없는 주소·이미 인증된 주소 → 같은 응답, Supabase 호출 0 | PASS |
| 운영 환경 리디렉션 = `APP_BASE_URL`(https), localhost면 거부 | PASS |
| 로그에 키·토큰·code·verifier·이메일 없음 | PASS(아래 11장 9번 수정 후) |
| 실제 개발 API: 토큰만·없는 rid+code·Access Token 재설정 | PASS(모두 400, 데이터 변경 없음) |
| 실제 Supabase 연결(메일 없이): 상태 200, 가짜 code 교환 404 거부 | PASS |
| **실제 네이버 메일 3통 수신·링크·비밀번호 변경** | **승인 대기(NOT TESTED)** |

- 결과 파일: `supabase-auth-tests.txt`, `backend-supabase/`, `supabase-live-check.txt`, `supabase-secret-scan.txt`, `supabase-playwright.txt`, `supabase-frontend-tests.txt`.

## 4. 프로젝트 및 미디어 검증 — PASS

근거: `media-probe.txt`(9/9), Playwright A·C·errors

| 항목 | 결과 |
|---|---|
| 프로젝트 생성·목록·상세·이름 변경·저장·재접속·삭제 | PASS — 로컬 영상으로 생성 → 계정 목록에 있음, 이름 변경이 라이브러리에 반영, 새로고침 후 스튜디오 다시 열림, 삭제 204 → 이후 404 |
| 다른 사용자 접근 차단 | PASS — Playwright "another user cannot open the project or its AI result" |
| 영상·음성 업로드 | PASS — MP4(Playwright A), WAV(동의 창 → 진행률 → 목록) |
| 업로드 진행 상태·취소 | PASS — 업로드 속도를 16KB/s로 제한해 진행률 표시 중 취소, 서버에 저장된 것 없음 |
| 지원하지 않는 형식·MIME·시그니처 | PASS — 텍스트를 `.mp4`로 위장한 파일 거부(안내 문구), 다시 시도 버튼 없음. 확장자·MIME·시그니처 3중 검사는 백엔드 테스트 |
| 최대 500MB | PASS(설정 500 확인 + 한도 초과 413 통합 테스트). 실제 500MB 파일 업로드는 하지 않음 |
| 재생·탐색 | PASS — 서명 링크로 음성 재생 1.43초, 7초 지점으로 이동 7.01초, Range 응답 206 |
| 서명 URL 발급·만료·갱신 | PASS — Range 206, **서명 변조 403**, `nosniff`, `default-src 'none'; sandbox`, `no-referrer`. 만료된 링크 자동 갱신은 Playwright "an expired signed link is renewed" |
| 미디어 삭제 | PASS — 삭제 후 조회 404 |
| 미디어 복원 | PASS — 새로고침 뒤 연결된 클라우드 파일로 다시 재생(Playwright C) |
| S3 | NOT TESTED — 실제 S3 서비스 없음(유료 서비스 가입 안 함). 로컬 저장소 기준 검증 |

## 5. AI 전체 파이프라인 검증 — PASS

모델은 바꾸지 않았습니다: faster-whisper small(int8), sherpa-onnx(pyannote seg 3.0 + 3D-Speaker), CED-tiny, 기존 CC 통합 파이프라인.

### 5.1 실제 흐름

Playwright A로 브라우저에서 전체 흐름을 실행했습니다: 영상 선택 → 업로드 동의 → 업로드 → AI 자막 생성 요청 → `queued` → `processing`(단계 표시) → 음성 추출 → 음성 인식 → 화자 분리 → 효과음·음악 태깅 → 자막 통합 → 결과 저장 → `needs-review` → 스튜디오 검토 화면 표시.

최종 실행(12:00~12:10 UTC)의 실제 단계 시간(초, 24초 테스트 영상, 메모리 부족 상태라 참고값):

| 작업 | 추출 | 음성 인식 | 화자 분리 | 태깅 | 통합 | 저장 | 전체 |
|---|---|---|---|---|---|---|---|
| 1차 실행 A | 3.18 | 27.69 | 15.66 | 0.89 | 0.009 | 0.094 | 47.8 |
| 1차 실행 재시도 | 2.55 | 17.96 | 14.10 | 1.19 | 0.009 | 0.093 | 36.1 |
| 2차 실행 A | 1.39 | 24.46 | 16.84 | 0.98 | 0.007 | 0.089 | 43.9 |
| 2차 실행 재시도 | 0.84 | 13.62 | 20.51 | 1.35 | 0.008 | 0.092 | 36.5 |

### 5.2 결과 검사 (`ai-result-check.txt`, `ai-english-two-speakers.txt`, `ai-two-speakers-pitch.txt`)

정답 자막 데이터가 없으므로 **정확도 수치는 내지 않았습니다**. 대신 결과의 구조와 대본 대비 눈에 띄는 차이를 적었습니다.

| 항목 | 결과 |
|---|---|
| 한국어 음성 인식 | PASS — 24초 영상에서 대사 6개. 대본과 다른 곳: "캡션 악세스"(Caption Access), "인공지는"(인공지능) |
| 영어 음성 인식 | PASS — 11초 음성(Zira TTS) 3문장이 대본과 같음 |
| 복수 화자 | PASS(한계 있음) — 한 목소리와 그 목소리를 낮춘 두 번째 화자를 번갈아 말한 23초 파일: **화자 2명** 검출, 대본 기준 7개 중 6개 자막의 화자가 맞음. 화자 불확실 2개·겹침 1개는 검토 필요로 표시 |
| 효과음 | PASS — 박수 소리(5.75~7.25초), 웃음소리(13.75~14.25초) |
| 음악 | PASS — "음악이 흐름"(1.75~17.75초) |
| 시작·종료 시간, 순서, 빈 자막, 중복 자막 | PASS — 잘못된 시간 0, 미디어 길이 초과 0, 빈 자막 0, 시간순 정렬, 중복 0, 같은 화자·같은 줄 겹침 0 |
| 영상과 자막 동기화 | PASS — 목록에서 Enter로 21초 자막 선택 → 영상 21.00초, 화면에 해당 자막 표시(`editor-probe.txt`) |
| 화자 이름 표시 | PASS — 검토 화면에서 화자 이름 변경(Playwright B), WebVTT `<v 민지>` 가져오기 후 화자 유지 |
| 사용량 | PASS — 완료 작업은 요청 기능별로 실제 길이(초)로 `settled` |

알려진 한계(실측):

- Windows TTS의 서로 다른 두 목소리(Zira 영어·Heami 한국어)를 번갈아 넣은 20초 파일은 **한 화자로 합쳐졌고**, 언어를 한국어로 고정하자 **영어 구간은 자막이 만들어지지 않았습니다**. STEP 02에서 기록한 한계(비슷한 합성 목소리가 0.5초 안으로 이어지면 합쳐짐)와 같은 현상입니다.

### 5.3 AI 작업 관리 — PASS

STEP 07 결과(장애 복구 7종, 30·60분 실측, 동시 5명)를 재사용하고 대표 시나리오만 다시 확인했습니다(30·60분 미디어는 다시 돌리지 않음).

| 항목 | 근거 | 결과 |
|---|---|---|
| 정상 완료 | Playwright A, 실제 작업 4건 `needs-review` | PASS |
| 대기 중·실행 중 취소, 취소 후 재시도 | Playwright errors "duplicate request, dropped connection, cancel and retry" | PASS(`canceled` → 재시도 `needs-review`) |
| 화자 분리 자식 프로세스 종료 | 백엔드 `test_diarization_process.py` + 실제 작업 취소 점검(`cancel-probe.txt`, 5.4장) | PASS — 취소 뒤 자식 프로세스 0(1.07초 안), 좀비 0, 고아 0 |
| 손상 미디어 | Playwright "damaged media fails clearly" | PASS(`failed`, 안내 문구) |
| 사용량 예약·정산·반환 | 완료 작업 `settled`, 취소 작업은 기능별 `released` 1행(취소 2건·3행, `reserved`·`settled` 0, 중복 0), 월 사용량 0초 | PASS |
| 월간 한도 차단 | Playwright "monthly limit reached" | PASS |
| 중복 요청·중복 실행·중복 정산 방지 | Playwright 중복 요청 + 백엔드 통합(행 잠금 `claim`, 정산 1회) | PASS |
| queued 메시지 유실 복구, Timeout, 최대 30분, 실제 디코딩 길이 정산, 한도 초과 파일 차단 | 백엔드 단위·통합(STEP 07·08 테스트) | PASS |
| 임시 파일 정리 | 모든 실행 뒤 `/tmp/ai-*` 0개 | PASS |
| 메모리 | STEP 09 동안 `ca-pw`(API+Worker) 최대 982MiB(상한 2,560MiB) | PASS |

유지 확인: WAV 직접 읽기, `malloc_trim`, 화자 분리 자식 프로세스, Worker 동시 1·메모리 상한, 기존 Celery 큐 — 코드 변경 없음.

### 5.4 실제 작업 취소·프로세스·정산 점검 — PASS (17/17)

근거: `cancel-probe.txt`(스크립트 `cancel_probe.py`). 격리 컨테이너에서 272초 음성으로 실제 작업을 만들고, **각 단계에 실제로 들어간 것을 확인한 뒤** 취소했습니다.

| 취소 시점 | 취소 API 응답 | Worker가 취소를 감지 | AI 자식 프로세스 0 확인 | 취소 뒤 결과 저장 | 임시 폴더 |
|---|---|---|---|---|---|
| 음성 인식 중(진행률 0.10) | 30ms | **13.80초** | 0.03초(자식 프로세스 없음) | 없음(상태 `canceled` 유지, 결과 행 0, 결과 API 404) | 삭제됨 |
| 화자 분리 중(진행률 0.74, 자식 프로세스 실행 확인) | 66ms | **0.95초** | **1.07초**(자식 프로세스 종료) | 없음(같음) | 삭제됨 |

- 취소 뒤 컨테이너 프로세스: 좀비 0, PID 1에 입양된 AI·FFmpeg 고아 프로세스 0(PID 1 아래에는 원래 떠 있는 Celery Worker만 있음).
- 사용량: 두 작업 모두 기능별 `released` 1행(음성 인식 272초, 화자 분리 272초), `reserved`·`settled` 0, 중복 행 0. 월 사용량 API `reserved 0`·`settled 0`.
- 음성 인식 중 취소 감지가 13.8초 걸리는 것은 Whisper가 구간 하나를 끝낼 때마다 진행을 보고하기 때문입니다. 그 사이에도 사용자 화면은 즉시 `canceled`가 되고 정산되지 않습니다(알려진 한계, 코드 변경 없음). 화자 분리는 STEP 07에서 만든 자식 프로세스 방식으로 1초 안에 멈춥니다.
- 스크립트 오류 기록: 첫 실행은 실행 중 상태를 `running`으로 기다려(실제 API 값은 `processing`) 준비 단계에서 취소해 버렸습니다(`cancel-probe-run1-probe-bug.txt`). 두 번째 실행은 사용자가 도구 실행을 중단해 출력이 끊겼습니다(`cancel-probe-run2-interrupted.txt`, Worker 로그로는 두 작업 모두 취소 감지). 스크립트만 고쳐 다시 실행한 결과가 위 표이며, API와 AI 코드는 바꾸지 않았습니다.

### 5.5 AI 모델 무결성 — PASS

근거: `model-sha256.txt`. 모델 볼륨을 읽기 전용으로 읽어 모든 파일의 SHA-256을 기록했습니다. 모델과 설정은 바꾸지 않았습니다.

| 모델(사용 중) | 파일 | SHA-256 | 대조 |
|---|---|---|---|
| faster-whisper small | `model.bin`(483,546,902바이트) | `3e305921506d8872816023e4c273e75d2419fb89b24da97b4fe7bce14170d671` | Hugging Face 내용 주소(blob 이름)와 일치. `config.json`·`tokenizer.json`·`vocabulary.txt`도 git blob SHA-1과 일치 |
| pyannote segmentation 3.0 | `model.onnx` | `220ad67ca923bef2fa91f2390c786097bf305bceb5e261d4af67b38e938e1079` | 09-02 기록(`infra.txt`)과 일치 |
| 3D-Speaker ERes2Net base | `3dspeaker_…_16k.onnx` | `f1ee61be04000b50392a63442e5dd9feaea7e81dddd494d3647cf1c3d88a1498` | 일치 |
| CED-tiny int8 | `model.int8.onnx` | `73aa22e783115f6a4ae169b36089907e07d0fd44795595eddea9c1bfc74cc945` | 일치 |

- 비교용으로만 받아 둔 파일(WeSpeaker, CED-mini, YAMNet, CED-tiny fp32)도 해시를 기록했습니다. 사용하지 않으며 삭제는 승인 대기입니다.

## 6. 자막 편집기 검증 — PASS

근거: Playwright B·C, `editor-probe.txt`(6/6)

| 항목 | 결과 |
|---|---|
| AI 결과 불러오기·검토·적용 | PASS — 종류별 필터, 원문 비교, 선택 2개 적용, 전체 적용, 같은 결과 중복 적용 방지(B) |
| 추가·수정·삭제 | PASS — 대사·효과음 추가와 내용 입력, Delete 키 삭제(편집기 점검) |
| 화자 이름·효과음·음악 수정 | PASS — 검토 화면에서 화자 "진행자", 효과음 "[큰 박수 소리]", 음악 "♪ 음악 시작 (피아노) ♪"(B) |
| 시작·종료 시간 수정 | PASS — 검토 화면 시작 시간 수정(B) |
| 타임라인·미디어 동기화 | PASS — 목록 Enter → 영상 21.00초, 화면 자막 표시 |
| Undo·Redo | PASS — 2 → 1 → 2 → 1(편집기 점검), 검토 적용 되돌리기(B) |
| 저장·새로고침 복원 | PASS — 계정 저장(C), 브라우저 저장 새로고침 후 자막 수 유지 |
| 접근성·자막 경고 | PASS — 기존 자막과 시간 겹침 경고(B), 목록은 방향키·Enter·Delete 안내 라벨 |
| SRT·WebVTT 가져오기·내보내기 | PASS — SRT·VTT 내보내기, UTF-8 한국어, 내보낸 SRT 다시 가져오기 시 같은 자막(C), VTT 줄바꿈·`<v>` 화자 유지(편집기 점검) |
| 잘못된 파일 형식 | PASS — "읽을 수 있는 자막이 없어요…" 안내, 자막 수 변화 없음 |
| STEP 08 자막 삽입·정규식 수정 유지 | PASS — Vitest `export-safety.test.ts` 포함 197개 통과, C의 내보내기·다시 가져오기 통과 |

## 7. 보안 회귀 검증

### 7.1 STEP 08 취약점 6건 — PASS

| 취약점 | 다시 확인한 방법 | 결과 |
|---|---|---|
| V1 FFmpeg 재생목록 위장 | 백엔드 `test_ai_audio.py`(위장 3종 거부, 허용 형식 10종) | PASS |
| V2 길이 헤더 위조 | 백엔드 테스트(위조 파일 `media_too_long`, 실제 길이 정산) | PASS |
| V3 onnxruntime 외부 텔레메트리 | 브라우저 전체 실행 3회 동안 외부 연결 0(8장), import 뒤 `ORT_DISABLE_TELEMETRY=1` | PASS |
| V4 SRT·WebVTT 자막 삽입 | Vitest `export-safety.test.ts`, Playwright C | PASS |
| V5 가져오기 정규식 지연 | Vitest(2만 번 반복 입력, 3만 개 자막 5초 상한) | PASS |
| V6 클릭재킹 | `:3100`의 `/`, `/login`, `/studio` 응답 `X-Frame-Options: DENY`, 개발 서버 `:3000`의 `/`에서도 DENY·`nosniff`·Referrer-Policy·HSTS·Permissions-Policy(17:09 UTC, `final-cleanup.txt`) | PASS |

### 7.2 추가 항목

| 항목 | 근거 | 결과 |
|---|---|---|
| JWT | `alg=none`·다른 알고리즘 거부, `iss/aud/typ/sid` 필수(백엔드) | PASS |
| HttpOnly 쿠키 | E2E: 두 쿠키 HttpOnly, refresh 경로 제한, 로그아웃 후 재사용 401 | PASS |
| Argon2id | `test_password_hash_is_argon2id_and_verifies` + 개발 DB 비밀번호 해시 2개 모두 `$argon2id$`(읽기 전용 조회, `argon2-devdb.txt`) | PASS |
| CSRF | 상태 변경 경로 자동 점검(`test_csrf_sweep.py`) | PASS |
| CORS | 허용 안 된 Origin에 CORS 헤더 없음, 운영 와일드카드·http 금지(백엔드) | PASS |
| XSS | `dangerouslySetInnerHTML`은 고정 테마 스크립트 1곳뿐, 사용자 내용 없음. 미디어는 `sandbox` CSP | PASS |
| SQL Injection | 앱 코드의 문자열 조립 SQL 2곳은 상수·바인딩 값만 사용(사용자 입력 없음) | PASS |
| IDOR·사용자별 접근 | `test_idor_sweep.py`(19개 경로 404), Playwright 다른 사용자 차단 | PASS |
| 파일 업로드 | 위장 파일 거부(브라우저), 3중 검사·크기 제한(백엔드) | PASS |
| 서명 URL | 변조 403·Range·보안 헤더(4장), 만료·갱신 | PASS |
| 비밀번호 재설정 토큰 | 일회용, 30분, 재발송 시 이전 토큰 무효, 재설정 시 모든 세션 종료(3장) | PASS |
| 사용자 미디어 보호 | 외부 연결 0, 서명 링크로만 제공, 저장 키는 소유자 id/UUID | PASS |
| 로그 마스킹 | 백엔드 테스트 + `log-masking.txt`(API 로그 4,381줄·Worker 152줄에서 평문 테스트 이메일 0, 토큰·JWT 0) | PASS |
| SMTP 보안 | 운영 설정 검증(암호화·인증·실제 도메인), 인증서 검증, 헤더 줄바꿈 거부(백엔드). 실제 서버 TLS 연결까지 확인(3.2장) | PASS |
| Secret 관리 | `.env`는 git 무시, 추적 중인 `.env*` 0, `.env`의 비밀값 2종이 git 대상 파일 495개에 0건, 개인키·클라우드 토큰 형태 0, `.env.example` 비밀 항목은 빈 값(`secret-scan.txt`). 비밀값은 출력하지 않음 | PASS |
| 계정 삭제 범위 | `test_data_lifecycle.py`(사용자 행 0, 파일 삭제) + 브라우저 탈퇴 | PASS |
| 미디어 보관·삭제 | 보관 기간 정리 주기 작업 실행 확인, 백엔드 테스트 | PASS |
| Redis 장애 시 정책 | 현재 로그인 속도 제한 fail-open(경고 로그 후 허용). 바꾸려면 정책 결정 필요 | BLOCKED(정책 결정) |
| CSP 전체 적용 | 프론트엔드 동작에 영향, 승인 필요 | BLOCKED(정책 결정) |
| AI 사용량 악용 방지 | 월 한도 차단·사용자당 활성 작업 1개·중복 요청 방지는 PASS. 시간당 요청 수 제한은 없음 | PASS(요청 수 제한은 BLOCKED, 정책 결정) |
| 의존성 취약점 검사 | 7.3장. 운영 의존성(`pnpm audit --prod`) 0건, 개발 도구 6건·Python 설치 도구 8건 | 검사 PASS · 조치 BLOCKED(의존성 변경 승인 필요) |

### 7.3 의존성 취약점 검사 — 검사 PASS, 조치 BLOCKED

`pnpm audit --fix`, 업그레이드·다운그레이드, lock 파일 변경은 하지 않았습니다(검사 전후 `pnpm-lock.yaml` 해시 같음).

**프론트엔드(`pnpm audit`, `pnpm-audit.txt`·`pnpm-audit.json`)**: 6건 — critical 1, high 2, moderate 2, low 1. **`pnpm audit --prod`(운영 의존성)는 0건**입니다.

| 심각도 | 패키지(버전) | 내용 | 들어온 경로 | 실제 사용·영향 | 해결 방안 |
|---|---|---|---|---|---|
| critical·high·high | `cross-spawn` 7.0.6 | Windows에서 배치 파일·인자 처리 시 명령·인자 주입(GHSA-ghv9-86vm-4v8m, GHSA-m6qr-m48x-3xhh, GHSA-w3gc-668g-rf8f) | 개발 의존성 `eslint`, `eslint-config-next`, `shadcn` CLI(31개 경로) | 개발 PC에서 린트·CLI 실행 때만 씀. 외부 입력을 명령으로 넘기지 않음. 배포 화면·API에는 포함되지 않음 | `pnpm.overrides`로 `cross-spawn>=7.1.1` 고정 또는 ESLint·shadcn 업데이트(승인 필요) |
| moderate·moderate | `minimatch` 10.2.5 | 패턴 증폭 DoS, `escape()` 결과 불일치 | `shadcn` CLI | 개발 도구 내부 | `shadcn` 업데이트(승인 필요) |
| low | `minimatch` 11.0.9 | 공유 캐시 키 우회 | `eslint-config-next` | 개발 도구 내부 | `eslint-config-next` 업데이트(승인 필요) |

**백엔드(`pip-audit` 대체, `pip-audit-osv.txt`)**: `pip-audit`이 설치되어 있지 않아(설치는 승인 범위 밖) API·Worker 이미지에 설치된 패키지 85개(두 이미지 동일, `pip-freeze-*.txt`)를 같은 취약점 DB인 OSV(PyPI)에 직접 조회했습니다(`osv_pip_audit.py`, 패키지 이름·버전만 전송). 고유 취약점 **8건**(GHSA와 PYSEC 중복 제외).

| 심각도 | 패키지 | 건수 | 실제 사용·영향 | 해결 방안 |
|---|---|---|---|---|
| moderate 5, low 1 | `pip` 24.0 | 6 | 이미지를 만들 때 패키지 설치에만 씀. 앱 코드는 `pip`을 import하지 않고 실행 중 패키지를 설치하지 않음 | 다음 이미지 빌드 때 `pip>=26.2` (승인 필요) |
| moderate 1, low 1 | `setuptools` 79.0.1 | 2 | 빌드 도구(sdist 생성, 레거시 wheel 설치). 실행 중 사용 안 함 | 다음 이미지 빌드 때 `setuptools>=84.1` (승인 필요) |

- 앱이 직접 쓰는 라이브러리(FastAPI, SQLAlchemy, psycopg, Celery, redis, faster-whisper, sherpa-onnx, onnxruntime 등)는 **0건**입니다.

## 8. 외부 연결 감시 결과 — PASS

- 방법: 격리 컨테이너(`ca-pw`) 안에서 `docs/security/step08/egress_monitor.py`를 실행했습니다. 0.1초마다 컨테이너 네트워크의 모든 TCP·UDP 소켓 표(`/proc/net/tcp|tcp6|udp|udp6`)를 읽어, 새로 나타난 상대 주소를 처음 본 시각과 함께 기록합니다. Docker 내부망·루프백은 internal, 그 밖은 external로 분류합니다. API·Worker·화자 분리 자식 프로세스가 모두 같은 네트워크를 쓰므로 함께 감시됩니다.
- 범위: **전체 AI 파이프라인**(업로드 받기 → FFmpeg 추출 → Whisper+VAD → 화자 분리 자식 프로세스 → CED-tiny 태깅 → 통합 → 저장)을 포함한 Playwright 전체 실행 3회.

| 감시 구간(UTC) | 실행 | AI 작업 | 새 상대 주소 | 외부 |
|---|---|---|---|---|
| 11:31:53 ~ 11:38:08(375초) | Playwright 14개 | 전체 CC 완료·재시도·취소·손상 미디어 | 45(Docker 게이트웨이 = 호스트 브라우저, Docker DNS) | **0** |
| 12:00:50 ~ 12:10:26(576초) | Playwright 14개 × 2회 | 전체 CC 4건, 취소 2건, 손상 미디어 2건 | 71(모두 Docker 게이트웨이) | **0** |

- 오래 유지되는 연결: PostgreSQL, Redis(내부)뿐입니다. 미디어는 로컬 저장소(`/tmp/e2e-storage`)에서만 읽었습니다.
- 모델 첫 로딩(11:32:57 Whisper, 이어서 VAD의 onnxruntime import)이 첫 감시 구간 안에서 일어났습니다. STEP 08에서 외부 연결이 시작되던 바로 그 시점이 감시에 포함됐습니다.
- STEP 08에서 메모리 부족으로 끝내지 못한 "전체 파이프라인 외부 연결 감시"를 이번에 완료했습니다.
- 한계: 0.1초보다 짧게 열렸다 닫힌 연결은 놓칠 수 있습니다. 네트워크를 물리적으로 끊은 상태의 실행은 하지 않았습니다(Docker 네트워크 구성 변경이 필요해 범위 밖).
- 추가 AI 점검 작업(영어·두 화자) 때 켜려던 감시는 실행 명령 오류로 시작되지 않았습니다(`egress-extra-jobs.jsonl`이 비어 있음). 그 작업들은 외부 연결 판정 근거로 쓰지 않았습니다.

## 9. UI/UX 및 접근성 — PASS

근거: `ui-probe-summary.txt`, `ui-probe.txt`(스크립트 `ui-probe.cjs`)

- 13개 화면(/, /pricing, /login, /signup, /reset-password, /dashboard, /library, /studio, /watch, /jobs, /account, /settings/appearance, /settings/captions) × 모바일(390)·태블릿(820)·데스크톱(1440) × 로그인 전·후 = **78회**.

| 검사 | 결과 |
|---|---|
| `h1` 존재, `main` 1개, `lang="ko"` | 78/78 |
| 가로 넘침(반응형) | 0 / 78 |
| 이름 없는 버튼·링크, 라벨 없는 입력, 대체 텍스트 없는 이미지 | 0 / 78 |
| 키보드 Tab 6단계 포커스 표시(데스크톱) | 26/26 화면 모두 표시 |
| 깨진 내부 링크 | 17개 확인, 0 |
| Console 오류·실패한 요청 | 예상된 것만 있음: 로그인 전 세션 확인 401(정상 동작), Vercel Analytics 스크립트 404(로컬에서는 제공되지 않음, STEP 06부터 있던 로그) |

- 화면 확인: 모바일 스튜디오(하단 내비게이션, 버튼 크기), 태블릿 대시보드.
- 로딩·빈 상태·오류·성공 메시지·버튼 비활성: 대시보드 빈 상태("보던 영상이 없어요", "아직 자막 프로젝트가 없어요"), 업로드 오류 문구, 저장·삭제 토스트, 탈퇴 버튼 비활성(3장), 업로드 진행률(4장)을 각 점검에서 확인.
- 화면 낭독기: 역할·이름·라벨 자동 검사 수준만 확인했습니다. 실제 화면 낭독기(NVDA·VoiceOver) 사용 점검은 하지 않았습니다(NOT TESTED).
- 텍스트 대비·자막 가독성: M6에서 검증한 대비 검사 기능과 토큰을 유지했고, 이번에 디자인을 바꾸지 않았습니다.
- **결함 1건 수정**: 로그인해도 대시보드 인사말이 "반가워요, 게스트님"으로 고정(11장 #2).

## 10. 전체 자동화 테스트

### 10.1 백엔드 — PASS

| 항목 | 결과 |
|---|---|
| Ruff check / format | 통과 / 134개 파일 통과 |
| pytest 단위(통합 전용 건너뜀) | **217개 통과**, 164개 건너뜀, 실패 0 (106초) |
| pytest 통합(`RUN_INTEGRATION=1`, 테스트 DB·Redis DB 5), 16개 그룹 | **159개 통과**, 5개 건너뜀(DB 생성·삭제가 필요한 마이그레이션 안전 테스트), 실패 0 |
| 합계 | **376개 통과, 실패 0, 오류 0** — STEP 08 기록(376)과 같음 |
| **STEP 09-04 재실행(Supabase 연동 후, 19:10 UTC)** | 단위 **248 통과**(+31), 통합 17개 그룹 **174 통과**(+`auth_supabase` 15), 5 건너뜀, **합계 422 통과, 실패 0**(`backend-supabase/summary.txt`, `counts.txt`). Ruff 통과 |

- 범위: 서비스 연결, 인증·세션, 이메일 인증, 비밀번호 재설정, Storage, AI 파이프라인, Worker, 작업 취소·복구, STEP 08 보안 회귀(IDOR·CSRF·데이터 수명·FFmpeg·길이 위조·텔레메트리·로그 마스킹).
- STEP 09에서 백엔드 코드는 바꾸지 않았습니다(STEP 08 보고서 이후 수정된 백엔드 소스 0개). 그래도 최종 확인으로 한 번 실행했습니다.
- 실행 방식(`run_backend_tests.sh`): 단위 1회 → 서비스 연결 → `tests/db` 15개 파일을 **하나씩 순차 실행**, 그룹마다 `timeout`(900~3,000초). 로그는 호스트 `docs/security/step09/backend/`에 바로 기록하고 그룹별 결과를 `summary.txt`에 남겨, 중단돼도 이미 끝난 그룹은 다시 돌리지 않습니다.
- 그룹: 서비스 연결 4, schema 9, constraints 23, rls 10, migration_safety 0(+5 건너뜀), me_db 11, settings_api 8, projects_api 25, media_api 7, **auth_api 14·auth_emails 6·auth_link 4(인증·세션·메일 토큰)**, **ai_jobs 33(AI 작업 관리)**, **idor_sweep 1·csrf_sweep 2·data_lifecycle 2(보안 회귀)**. Storage·FFmpeg·길이 위조·텔레메트리·로그 마스킹은 단위 217개에 포함.
- STEP 09에서 고친 버그 2건은 프론트엔드라 Playwright `auth` 1·2번이 회귀 테스트입니다(최종 14/14).
- 이전 두 번의 실행은 무효였습니다: 1차는 내부 시간 제한 1,400초, 2차(12:42 UTC)는 PC 절전(13:18 UTC)과 재부팅(16:40 UTC)으로 컨테이너가 exit 255로 끝나며 컨테이너 안 `/tmp` 로그와 함께 사라졌습니다.

### 10.2 프론트엔드 — PASS

| 항목 | 결과 |
|---|---|
| TypeScript | 통과 |
| ESLint | 오류 0, 경고 1(git 제외된 IPv6 우회 설정 파일) |
| Vitest | 15개 파일 **197개 통과** → STEP 09-04 뒤 **199개 통과**(Supabase 링크 읽기 2개 추가) |
| Next.js Production Build | 통과(`.next-e2e`, 22개 페이지). STEP 09-04 뒤 재빌드도 통과 |
| Next.js 개발 서버 | `pnpm dev` 재시작 후 `/`·`/login`·`/dashboard`·`/studio` 200, Console 오류는 로그인 전 세션 확인 401뿐(정상 동작, `final-cleanup.txt`) |
| 검사 뒤 수정된 파일 재검사 | `e2e/auth.spec.ts`(검사 뒤·Playwright 최종 실행 전 수정): ESLint 통과, `tsc --noEmit` 전체 통과(`frontend-recheck.txt`). 그 밖의 코드는 마지막 검사 이후 변경 0 → 기존 결과 재사용 |

### 10.3 Playwright — PASS (14/14)

| 스펙 | 테스트 |
|---|---|
| `ai-studio.spec.ts` | A 실제 AI 전체 분석, B 검토·수정·적용·중복 방지·Undo/Redo, C 저장·새로고침·로그아웃/로그인·SRT/VTT 내보내기·다시 가져오기 |
| `auth.spec.ts`(STEP 09 신규) | 가입·인증·재발송·링크 재사용, 로그인 오류·세션 복구·토큰 회전·로그아웃, 비밀번호 재설정·세션 종료, 프로필·탈퇴 |
| `errors.spec.ts` | 중복 요청·연결 끊김·취소·재시도, 저장 실패 시 기존 자막 유지, 서명 링크 갱신, 다른 사용자 차단, 세션 만료 표시, 손상 미디어, 월 한도 |

- 최종 코드 기준 최종 실행: **14 passed (4.1분)**, 1 worker, 재시도 없음(`playwright-final.txt`).
- **STEP 09-04 뒤 재실행(19:10~19:24 UTC): 13 passed, 1 failed**(`supabase-playwright.txt`). 실패는 `ai-studio` C의 API 요청 1건이 `socket hang up (ECONNRESET)`으로 끊긴 것입니다. 그 요청은 API 로그에 남지 않았고(서버에 도착하지 않음), API 재시작·OOM 기록도 없습니다. 같은 시각 호스트 여유 메모리가 약 0.8GB(8GB 중)였고, 시스템이 메모리 부족으로 개발 서버(:3000)와 테스트 화면 서버(:3100)를 강제로 종료했습니다. 인증·메일 스펙(`auth`)과 오류 스펙은 모두 통과했습니다. C 재실행은 메모리 확보 후 진행했습니다(아래).
- **STEP 09-05 재실행(2026-12-06 03:00~03:08 UTC) — PASS 14/14.** 원인 정리: 이전 실행 때 종료된 개발 서버의 `next dev` 프로세스 2개가 포트 없이 남아 메모리를 쓰고 있었고(호스트 여유 0.6~0.8GB), 그 상태에서 Chromium·운영 서버·실제 AI 분석이 겹쳐 Docker 포트 전달 연결이 끊긴 것으로 판단합니다(요청이 API에 도착하지 않음, ca-pw OOMKilled=false·재시작 0). 남은 프로세스만 정리하고 필요한 서버만 순서대로 켠 뒤(AI·E2E 동시 실행 없음, workers 1, 재시도 0, 테스트 조건 변경 없음):
  - `ai-studio` 스펙 단독(A→B→C, C는 A·B 상태를 이어받는 직렬 테스트): **3 passed (2.1분)** (`playwright-0905-ai-studio.txt`)
  - 전체: **14 passed (4.3분)** (`playwright-0905-full.txt`)
  - 자원(15초 간격, `memory-0905-samples.txt`): 호스트 여유 메모리 최소 389MB·최대 988MB, ca-pw 최대 996MiB(한도 2.5GiB), API 128MiB. OOM·재시작 0.
- 같은 최종 코드로 한 번 앞선 실행에서는 `auth` 2번이 실패했습니다: 로그아웃 버튼을 누르자마자 다음 페이지로 이동해 브라우저가 로그아웃 요청을 취소한 **테스트 타이밍 문제**였습니다(API 로그에는 204가 남았지만 쿠키 삭제 응답을 브라우저가 받지 못함). 테스트가 로그아웃 응답을 기다리게 고치고, 조건을 완화하지 않고 오히려 "이전 쿠키 재사용 401" 확인을 더했습니다. 앱 코드 결함은 아닙니다.

### 10.4 기존 사용자 데이터 보존 — PASS

- 개발 DB 읽기 전용 조회(`devdb-readonly.txt`): 사용자 2명(테스트 주소 패턴 0), 프로젝트 2개, 미디어·AI 작업·자막 0개 — 마지막 생성 시각이 모두 STEP 09 이전입니다.
- STEP 09 중 개발 DB에 생긴 세션 3개는 기존 사용자 한 명의 브라우저 로그인·자동 갱신이며(개발 서버 :3000 사용), 테스트 스크립트는 개발 API를 호출하지 않았습니다.
- Docker 볼륨·이미지·컨테이너를 지우지 않았고, `rm`·`down -v`·`prune`을 쓰지 않았습니다. DB 마이그레이션·패키지 변경 없음.

### 10.5 개발 환경 복구와 최종 정리 — PASS

근거: `recovery.txt`, `final-cleanup.txt`

- 원인: 12-05 13:18 UTC 시작 메뉴에서 **절전** → 16:38 깨어남 → 16:40 **시스템 재부팅**(Kernel-Power 577). 예기치 않은 종료 기록(41·6008)은 없습니다. 모든 컨테이너의 exit 255는 이 재부팅 때문입니다.
- 복구: `docker compose start`와 `docker start`만 사용(삭제·재빌드 없음). API Health·Readiness 200, `pg_isready`, Redis PONG, Worker 1 node, Beat 주기 작업 실행(`purge_expired`·`recover_stale` 성공). Docker 볼륨 4개 유지.
- 테스트 데이터 정리(**테스트 DB만**): STEP 09 테스트 계정은 각 스크립트가 지워 0개. STEP 07 성능·부하·장애 테스트 때 남은 계정 44개(`e2e-ai-perf/load/fault/dupe-*`)를 지움 → 테스트 DB에 남은 사용자 1명(테스트 스크립트 계정 패턴이 아니어서 그대로 둠), 활성 AI 작업 0.
- 개발 DB(읽기 전용 확인): 사용자 2, 프로젝트 2, 미디어 0, AI 작업 0, 테스트 계정 0 — STEP 09 시작 때와 같음.
- `ca-pw` 정지(삭제 안 함). 개발 API·PostgreSQL·Redis·Worker·Beat 정상, `pnpm dev`(:3000) 재시작, 프로젝트 목록 API는 로그인 없이 401(정상).
- 자원(17:09 UTC): Docker 메모리 api 143MiB, worker 687MiB/2,560MiB, beat 114MiB, postgres 59MiB, redis 15MiB, mailpit 25MiB. Windows 여유 RAM 1.22GB/7.8GB, C: 여유 21.3GB.

## 11. 발견한 오류 및 수정 내역

| # | 오류 | 원인 | 수정 | 재검증 |
|---|---|---|---|---|
| 1 | **이메일 인증 성공 화면에 "인증 링크가 만료되었거나 이미 사용되었어요."** 가 표시됨(서버는 204로 인증 완료) | 성공 후 주소창 토큰을 지우면 화면이 "토큰 없음 = 실패"로 판단 | `components/auth/auth-forms.tsx`: 결과를 확인한 토큰과 함께 저장해, 토큰이 지워져도 결과로 화면을 정함 | 재현 스크립트로 수정 전 실패·수정 후 성공 문구 확인(`verify-email-fix.txt`), Playwright auth 1번 |
| 1-b | 같은 탭에서 새 인증 링크를 열면(주소의 `#`만 바뀜) 이전 결과가 그대로 보임 | 메일 링크 토큰을 읽는 훅이 주소 변경을 구독하지 않음 | `lib/auth/use-hash-token.ts`: `hashchange` 구독 | Playwright auth 1번(재발송 후 같은 탭에서 새 링크 성공) |
| 2 | 로그인해도 대시보드 인사말이 **"반가워요, 게스트님"** | 문구가 고정값 | `components/dashboard/dashboard-view.tsx`: 로그인 상태면 이름, 게스트면 기존 문구, 확인 중이면 이름 없이 | Playwright auth 2번에 인사말 확인 추가, 최종 14/14 |
| 3 | (테스트) 로그아웃 직후 이동으로 요청이 취소되어 쿠키가 남음 | 테스트 타이밍 | `e2e/auth.spec.ts`: 로그아웃 응답 대기 + 이전 쿠키 재사용 401 확인 추가 | 최종 14/14 |
| 4 | (도구) ESLint가 증거로 보관한 점검 스크립트(`*.cjs`)의 `require`를 오류로 셈 | Node용 독립 스크립트 | 해당 3개 파일 맨 위에 규칙 예외 주석 | ESLint 오류 0 |
| 5 | (환경) 실제 SMTP 로그인 거부 | 메일 계정 설정(코드 아님) | 사용자 조치 필요(3.2장) | 17:07 UTC 재확인도 535 → BLOCKED |
| 6 | (환경) 첫 백엔드 전체 테스트가 내부 시간 제한 1,400초에 걸려 요약 없이 중단 | 호스트 여유 메모리 0.8GB로 테스트가 평소보다 크게 느려짐 | 테스트 화면 서버(:3100)를 멈춰 메모리를 확보하고 시간 제한을 늘려 재실행 | 10.1장 |
| 7 | (환경) 두 번째 백엔드 테스트 중 PC 절전·재부팅으로 컨테이너 exit 255, 결과 소실 | 절전 후 시스템 재부팅. 로그가 컨테이너 `/tmp`에만 있었음 | 컨테이너 재시작, 테스트를 그룹별로 나눠 호스트 폴더에 계속 기록하는 방식으로 재실행 | 10.1장(376 통과) |
| 8 | (테스트) 취소 점검 스크립트가 실행 중 상태를 `running`으로 기다림 | 실제 API 값은 `processing` | `cancel_probe.py`만 수정(API 변경 없음) | 5.4장 17/17 |
| 9 | **(보안) Supabase 호출 시 httpx가 INFO 로그에 요청 URL 전체를 남겨 `redirect_to` 안의 일회용 토큰이 로그에 나옴** | 라이브러리 기본 로그 | `supabase_auth.py`: httpx·httpcore 로그를 WARNING 이상으로. `logging.py`: URL 속 `rid`·`code`·`token`·`code_verifier`·`token_hash` 값(인코딩 포함) 마스킹 추가 | 로그 검사 테스트 + `test_logging` 2건 추가, 실제 컨테이너 로그 0건 |
| 10 | (테스트 환경) 격리 E2E 백엔드가 `.env`의 Supabase 설정을 물려받을 수 있음 | `docker compose run worker` | `e2e/backend.sh`: `AUTH_EMAIL_PROVIDER=mail` 고정 | ca-pw 환경 확인 |
| 11 | (환경) Playwright `ai-studio` C 연결 끊김(ECONNRESET) | 강제 종료된 개발 서버의 남은 `next dev` 프로세스 + 동시 실행으로 호스트 메모리 부족 | 남은 프로세스 정리, 필요한 서버만 순차 실행(코드·테스트 변경 없음) | 단독 3/3, 전체 14/14 |

- 기존 기능과 UI 디자인은 바꾸지 않았고, 새 기능·모델·패키지를 추가하지 않았습니다.

## 12. 미검증 항목

| 항목 | 상태 | 이유 |
|---|---|---|
| 실제 SMTP 발송·받은편지함 수신 | BLOCKED | SMTP 로그인 거부(535). 메일 계정 설정 필요(3.2장). Supabase 경로로 대체(3.3장) |
| Supabase Auth 실제 메일 3통 수신·링크·비밀번호 변경 | NOT TESTED(승인 대기) | 실제 발송은 사용자 승인 후. Supabase 대시보드 Site URL·Redirect URL 설정과 팀원 주소 확인도 사용자 조치 |
| Supabase용 한국어 템플릿 적용 | NOT TESTED | 대시보드에 붙여 넣는 것은 사용자 조치(파일은 준비됨) |
| 의존성 취약점 조치 | BLOCKED | 검사는 실행(7.3장). 패키지 변경·lock 변경은 승인 범위 밖 |
| `pip-audit` 도구 자체 | NOT TESTED | 설치돼 있지 않고 새 도구 설치는 승인 범위 밖. 같은 취약점 DB(OSV)를 직접 조회해 대체 |
| CSP 전체 적용, Redis 장애 시 로그인 제한, AI 요청 수 제한 | BLOCKED | 정책 결정 필요(STEP 08 9장) |
| 공개 평가 세트 기준 AI 정확도 | NOT TESTED | 정답 데이터 없음. 수치를 만들지 않음 |
| 실제 사람 여러 명이 녹음한 한국어 대화 | NOT TESTED | 허가된 녹음 없음. 합성 음성·피치 변환으로만 확인 |
| 30·60분·3시간 미디어, 실제 OOM | NOT TESTED(재실행 안 함) | STEP 07 결과 재사용, 범위 지시 |
| 실제 500MB 파일 업로드 | NOT TESTED | 한도 로직은 통합 테스트로 확인 |
| S3 실서비스 | NOT TESTED | 유료 서비스 가입 안 함 |
| 외부 네트워크를 끊은 상태의 AI 실행 | NOT TESTED | Docker 네트워크 구성 변경 필요. 감시 방식으로 대체(8장) |
| 실제 화면 낭독기·Chromium 외 브라우저 | NOT TESTED | 자동 검사만 수행 |
| 모델 파일 SHA-256 시작 시 검증 | NOT TESTED | 새 기능이라 범위 밖. 대신 이번에 전체 모델 파일 SHA-256을 기록하고 이전 기록·Hugging Face 내용 주소와 대조함(5.5장, PASS) |

## 13. 최종 개발 완료 판정

| 기준 | 판정 | 근거 |
|---|---|---|
| Docker 인프라 정상 | PASS | 2장 |
| 프론트엔드 정상 | PASS | 10.2장 |
| 백엔드 정상 | PASS | 10.1장 |
| 자체 회원가입 및 로그인 정상 | PASS | 3.1장 |
| 이메일 인증 정상 | PASS | 3.1장(테스트 메일함) |
| 비밀번호 재설정 정상 | PASS | 3.1장 |
| 실제 이메일 수신 확인 | **승인 대기** | 네이버 SMTP는 BLOCKED(3.2장). Supabase Auth 경로 구현·자동 검증 PASS, 실제 3통 발송은 승인 대기(3.3장) |
| 프로젝트 관리 정상 | PASS | 4장 |
| 미디어 업로드 및 재생 정상 | PASS | 4장 |
| AI 전체 파이프라인 정상 | PASS | 5장 |
| CC 자막 생성 정상 | PASS | 5.2장 |
| 자막 편집 및 저장 정상 | PASS | 6장 |
| SRT/VTT 가져오기 및 내보내기 정상 | PASS | 6장 |
| AI 작업 취소 및 재시도 정상 | PASS | 5.3장 |
| 사용량 관리 정상 | PASS | 5.3장 |
| STEP 08 보안 회귀 검증 정상 | PASS | 7.1장 |
| 필수 자동화 테스트 통과 | PASS | 10장(백엔드 422, Vitest 199, 운영 빌드, Playwright 14/14) |
| 필수 Playwright 테스트 통과 | PASS | 10.3장: STEP 09-05 재실행 14/14 |
| 기존 사용자 데이터 보존 | PASS | 10.4장 |
| 미해결 치명적 오류 없음 | PASS | 찾은 결함 모두 수정·재검증(11장) |
| 미해결 고위험 보안 취약점 없음 | PASS | 높음 등급 V1·V2 수정 유지. 남은 것은 정책 결정 항목(낮음~중간) |
| 최종 문서 작성 완료 | PASS | README, 본 보고서, 로드맵, AI_SYSTEM, PORTFOLIO |

**판정: 조건부 완료(v1.0)** — 필수 기준 22개 중 21개 PASS, 1개 BLOCKED(실제 SMTP 수신, 코드가 아닌 메일 계정 설정 문제).

- SMTP 설정을 고친 뒤 3.2장의 절차로 메일 3통 수신을 확인하면 완전 완료로 바꿀 수 있습니다.
- 정책 결정 3건(CSP, Redis 장애 시 로그인 제한, AI 요청 수 제한)과 의존성 업그레이드는 승인 대기이며, 운영 런타임에 영향을 주는 의존성 취약점은 0건입니다.
