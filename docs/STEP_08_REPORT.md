# STEP 08 보고서 — 데이터와 AI 보안 검증

- 기간: 2026-12-05 (두 세션. 1차 세션은 호스트 메모리 부족으로 중단, 2차 세션에서 회귀·외부 연결 검증 완료)
- 상태: **완료(승인 대기)**. 커밋하지 않았습니다. STEP 09(2026-12-05)에서 보안 회귀를 다시 확인했고 남은 의존성 검사·모델 해시 기록을 실행했습니다.
- 기준: [STEP_08_PLAN.md](STEP_08_PLAN.md)
- 검증 환경: 공격 재현과 쓰기 테스트는 테스트 DB(`caption_access_test`), Redis DB 5, E2E 전용 컨테이너(`ca-pw`)에서만 했습니다. 개발 DB·개발 Redis·사용자 데이터·Docker Volume은 바꾸지 않았습니다. 외부 서비스는 쓰지 않았습니다.
- 비밀값은 출력하지 않았습니다(길이·출처만 확인).
- 원본 결과: [`docs/security/step08/`](security/step08/) (백엔드 회귀 결과, Playwright 로그, 외부 연결 감시 기록과 감시 스크립트)

## 1. 결과 요약

- 취약점 **6건 발견, 6건 수정**, 각 수정에 회귀 테스트 추가. 보강 1건(Worker 로그 마스킹).
- 전체 회귀: 백엔드 단위 217 / 통합 376 통과, Ruff 통과, TypeScript·ESLint·Vitest 197·Build 통과, **Playwright 10/10**.
- AI 전체 파이프라인 외부 연결 감시: **외부 연결 0건**(수정 전에는 onnxruntime이 Microsoft로 연결).
- 정책 결정이 필요한 3건(Redis 장애 시 인증 속도 제한, CSP, AI 요청 속도 제한)과 외부 조회가 필요한 의존성 검사는 실행·변경하지 않았습니다(9장).

## 2. 계획 항목별 판정

PASS: 실제로 실행해 확인함 / FAIL: 문제가 남아 있음 / BLOCKED: 승인·결정이 있어야 진행 가능 / NOT TESTED: 실행하지 않음

| 영역 | 판정 | 근거 |
|---|---|---|
| 자체 인증·세션 | PASS | 통합 테스트(로그인·로그아웃·세션 철회) 회귀 통과, Playwright 세션 만료 표시 통과 |
| JWT·Refresh Token | PASS | `alg=none`·다른 알고리즘 거부, refresh 회전·재사용 탐지(기존 테스트) 회귀 통과. 키는 운영에서 필수·32자 이상 |
| 비밀번호 재설정 | PASS | 있는/없는 계정 응답 동일(202·같은 본문), 시간 중앙값 163/188ms로 구분 불가, 재설정 시 모든 세션 철회(기존 테스트) |
| CSRF·CORS | PASS | 상태 변경 28개 경로 자동 점검(5.5장), CORS 와일드카드·운영 http 금지(설정 검증) |
| 사용자별 접근 권한(IDOR) | PASS | id를 받는 19개 경로 404, 소유자 9개 테이블 변화 0(5.1장) |
| 파일 업로드 | PASS | 확장자·MIME·시그니처 3중 검사(기존), 위장·비정상 파일 10종(5.2장) |
| FFmpeg 입력 보안 | PASS | V1 수정 |
| 실제 미디어 길이 검증 | PASS | V2 수정 |
| AI 사용량 정산 | PASS | 길이 위조 정산 회피 차단(V2), 중복 정산 0(STEP 07 결과 재사용) |
| 서명 URL | PASS | 만료·다른 미디어 id·만료 시각 변조·서명 변조·삭제 미디어 모두 거부, `Referrer-Policy: no-referrer` |
| 사용자 데이터 분리 | PASS | IDOR 점검 + RLS(기존 통합 테스트) |
| 계정 삭제 범위 | PASS | 사용자 열이 있는 모든 테이블에서 행 0, 저장 파일 삭제(5.4장) |
| Worker 로그 마스킹 | PASS | Celery 로그 처리기에도 마스킹 적용, 단위 테스트 |
| AI 외부 연결·개인정보 | PASS | V3 수정 후 전체 파이프라인 감시 외부 0건(6장) |
| SRT·WebVTT 입력·출력 | PASS | V4·V5 수정 |
| 클릭재킹 | PASS | V6 수정, `:3000`·`:3100` 응답에서 `X-Frame-Options: DENY` 확인 |
| SMTP 보안 | PASS | 운영 설정에서 암호화·인증·실제 도메인 강제, 인증서 검증, 헤더 줄바꿈 거부, 링크는 `APP_BASE_URL`만 사용. 실제 SMTP 발송은 STEP 09 |
| Secret 관리 | PASS | 저장소·git 이력·이미지 ENV·compose에 비밀값 0, `.env.example`은 빈 자리표시자 |
| 컨테이너 | PASS | 모든 서비스 `appuser`, 포트 127.0.0.1만, API의 모델 볼륨 읽기 전용, Celery JSON만 |
| 미디어 보관·삭제 정책 | PASS | 보관 기간 정리·AI 사용 중 보호(기존 테스트 회귀), 작업 후 임시 폴더 0(이번 실행 확인) |
| 의존성 취약점 검사 | NOT TESTED → STEP 09에서 실행 | 승인 후 STEP 09에서 실행: 운영 의존성 0건, 개발 도구 6건·Python 설치 도구 8건(조치 승인 대기). [STEP_09_REPORT.md](STEP_09_REPORT.md) 7.3장 |
| Redis 장애 시 인증 속도 제한 | BLOCKED | 현재 fail-open. 정책 결정 필요(9장) |
| CSP | BLOCKED | 프론트엔드 동작에 영향이 있어 승인 필요(9장) |
| AI 요청 속도 제한 | BLOCKED | 정책 결정 필요(9장) |
| 모델 파일 SHA-256 기록·시작 시 검증 | 기록 PASS(STEP 09) / 시작 시 검증 NOT TESTED | STEP 09에서 전체 모델 해시 기록·대조(STEP_09_REPORT 5.5장). 시작 시 자동 검증은 새 기능이라 범위 밖 |

## 3. 발견한 취약점과 수정

### V1. 재생목록 위장 업로드로 FFmpeg가 다른 파일을 읽음 (높음)

- 재현: `ID3` 헤더(업로드 시그니처 검사 통과) 뒤에 `ffconcat` 텍스트를 넣은 `source.mp3`. FFmpeg가 내용을 보고 concat 재생목록으로 열어 **같은 작업 폴더의 다른 파일(`audio.wav`)을 읽어 처리**했습니다. 길이는 0.00초로 보고되어 길이 제한과 정산이 0초 기준이 됐습니다. 같은 방식의 HLS·SDP(RTP 네트워크) 위장도 위험 범주입니다(이 FFmpeg 7.1.5에서는 다른 이유로 실패).
- 원인: `ffprobe`·`ffmpeg`가 입력 형식을 내용으로 추측했고, 프로토콜 제한이 없었습니다.
- 수정(`backend/app/ai/audio.py`): 검증된 확장자별로 demuxer 고정(`-f mp3|wav|aac|mov|ogg|flac|matroska`), `-protocol_whitelist file`. 알 수 없는 확장자는 FFmpeg에 넘기지 않습니다.
- 회귀 테스트(`backend/tests/test_ai_audio.py`): 위장 재생목록 3종(ffconcat·HLS·SDP) 거부, 미지원 확장자 거부, **허용 형식 10종 정상 추출**. 수정 전 재현 스크립트로 6종 모두 거부·외부 연결 0 재확인. Playwright A~C(실제 MP4 업로드·분석) 통과.

### V2. 헤더 길이 위조로 길이 제한·사용량 정산 회피 (높음)

- 재현: M4A의 `mvhd/mdhd/tkhd`를 2초로 고친 120초 파일. 길이 검사는 2초로 통과, 실제로는 제한(테스트 60초)까지 처리하고 **정산은 2초**. 운영 기준으로 30분 처리를 2초 요금으로 받을 수 있었습니다.
- 수정: 추출은 `제한 + 1초`까지만 하고, 길이 제한과 정산은 **디코딩된 WAV 샘플 수**와 헤더 길이 중 긴 값을 씁니다. 넘으면 `media_too_long`(예약·정산·결과 0). 최대 30분은 그대로입니다.
- 회귀 테스트: 위조 파일 `media_too_long`, 제한 안에서는 실제 길이(20초)로 정산. 기존 길이 제한·정산 통합 테스트 통과.

### V3. AI Worker에서 Microsoft로 외부 HTTPS 연결 (중간, 개인정보)

- 재현: 실제 모델 체인을 돌리며 컨테이너의 모든 소켓을 감시했더니, 처리 프로세스가 DNS 조회 후 Microsoft Azure 대역(`20.184.x`, `51.132.x`, `74.151.x` 등) 443 포트로 연결했습니다. Python 소켓 감사 훅에는 잡히지 않았습니다(네이티브 코드).
- 원인: faster-whisper의 Silero VAD가 쓰는 **onnxruntime 1.32.0에 들어 있는 Microsoft 1DS 텔레메트리**(`OneDsTelemetry`, libcurl). `import onnxruntime`만 해도 연결합니다. import 뒤 `disable_telemetry_events()` 호출로는 막히지 않았습니다. sherpa-onnx 내장 런타임은 연결하지 않았습니다.
- 수정(`backend/app/ai/__init__.py`): 모든 AI 모듈보다 먼저 `ORT_DISABLE_TELEMETRY=1`(자식 프로세스 상속). 이미지 재빌드·모델 변경 없음.
- 회귀 테스트: 단위 테스트(변수 설정). VAD 단독: 수정 전 외부 1건 → 수정 후 2회 모두 0건, VAD 결과 동일(구간 6개). **전체 파이프라인: 6장**.

### V4. 자막 내보내기에서 자막 끼워넣기 (낮음~중간)

- 재현: 화자 이름의 줄바꿈이나 본문의 빈 줄이 SRT/WebVTT 자막 구분자가 되어, 내보낸 파일에 **다른 시간의 자막이 추가**됐습니다(예: 5초에 "INJECTED"). WebVTT `<v …>` 태그도 깨졌고, 가져오기는 화자 이름의 `&lt;`를 풀지 않았습니다.
- 수정(`lib/captions/format.ts`): 내보낼 때 본문은 줄바꿈은 두고 빈 줄만 없애며, 화자 이름은 한 줄로 만듭니다. 가져올 때 화자 이름의 태그·엔티티를 정리합니다.
- 회귀 테스트(`lib/captions/export-safety.test.ts`): SRT·VTT 각각 자막 수 유지·원문 보존. Playwright C(SRT/VTT 내보내기·다시 불러오기) 통과.

### V5. 자막 가져오기 정규식의 이차 시간 (낮음, 브라우저 멈춤)

- 재현: 닫히지 않은 `<b `를 2만 번 넣은 자막 한 줄: 10,019ms(1만 번 2,963ms). 1MB 파일이면 탭이 멈춥니다.
- 수정: 태그 정리 정규식이 `<`를 넘어 검색하지 않게 했습니다(정상 태그에는 `<`가 없어 결과 동일).
- 회귀 테스트: 2만 번 **3ms**. 3만 개 자막·잘못된 시간 줄 처리 테스트(5초 상한).

### V6. 클릭재킹 방어 없음 (낮음)

- 프론트엔드 화면을 다른 사이트의 iframe에 넣을 수 있었습니다(계정 삭제·스튜디오 동작). 앱은 자기 화면을 iframe에 넣지 않습니다.
- 수정(`next.config.mjs`): `X-Frame-Options: DENY`. CSP 전체 도입은 승인 대기.
- 회귀: `next dev`(:3000)와 E2E 빌드(:3100) 응답 헤더 확인, Playwright 10/10.

### 보강: Worker 로그 마스킹 (취약점 아님)

- API 로그는 이메일·토큰·JWT·DSN 비밀번호를 가리지만, Celery Worker·Beat는 자체 로그 처리기를 써서 마스킹을 거치지 않았습니다. 현재 Worker 로그에는 id·예외 이름만 있어 실제 노출은 없었습니다(E2E 로그 2,252줄에서 이메일·토큰 0건).
- 수정(`app/core/logging.py` `mask_handlers()`, `app/workers/celery_app.py`): Celery 로그 처리기에도 같은 마스킹. 로그 형식 유지(개발 Worker 로그로 확인).

## 4. 수정·추가 파일

| 파일 | 내용 |
|---|---|
| `backend/app/ai/audio.py` | demuxer 고정, `-protocol_whitelist file`, 디코딩 길이 기준 제한·정산 |
| `backend/app/ai/__init__.py` | `ORT_DISABLE_TELEMETRY=1` |
| `backend/app/core/logging.py` | `mask_handlers()` |
| `backend/app/workers/celery_app.py` | Celery 로그 마스킹 연결 |
| `lib/captions/format.ts` | 내보내기 정리, 화자 이름 정리, 정규식 선형화 |
| `next.config.mjs` | `X-Frame-Options: DENY` |
| `backend/tests/test_ai_audio.py` | 위장 재생목록 3종, 미지원 확장자, 길이 위조, 10개 형식, 텔레메트리 |
| `backend/tests/test_logging.py` | Celery 마스킹 |
| `backend/tests/db/test_idor_sweep.py` (신규) | 전체 IDOR |
| `backend/tests/db/test_csrf_sweep.py` (신규) | 전체 CSRF·Origin |
| `backend/tests/db/test_data_lifecycle.py` (신규) | 서명 링크, 계정 삭제 범위 |
| `lib/captions/export-safety.test.ts` (신규) | 내보내기 주입, 대용량·비정상 가져오기 |
| `docs/security/step08/` (신규) | 결과 원본, `egress_monitor.py` |
| 문서 | 이 보고서, `AI_SYSTEM.md`, `DEVELOPMENT_ROADMAP.md`, `STEP_06_REPORT.md`, `STEP_07_REPORT.md`, `STEP_09_PLAN.md` |

DB 마이그레이션·이미지 재빌드·신규 모델·신규 패키지 없음. 수정 반영을 위해 개발 Worker·Beat(`docker compose restart worker beat`)와 E2E 컨테이너(`docker restart ca-pw`)를 재시작했습니다(데이터 영향 없음).

## 5. 영역별 검증 상세

### 5.1 권한과 격리 (`tests/db/test_idor_sweep.py`)

- 다른 사용자로 로그인해 소유자의 프로젝트·트랙·자막·미디어·AI 작업(조회·결과·결정 기록·취소·재시도)·설정(스타일·테마 삭제)·업로드·AI 요청(남의 미디어로 내 프로젝트에 요청 포함)을 호출: **모두 404**(업로드 403/404).
- 유효한 요청 본문을 보내 검증 오류(422)가 권한 검사를 가리지 않게 했습니다.
- 목록 API에 소유자 id를 필터로 넣어도 소유자 데이터 0. `GET /projects/{남의 id}/media`는 RLS로 빈 목록(200)이며, 없는 프로젝트와 응답이 같아 존재 여부가 드러나지 않습니다.
- 같은 `local_id`로 테마를 저장하면 침입자 자신의 행이 생기고 소유자 행은 그대로입니다.
- 소유자 9개 테이블 해시 전후 동일. Worker(RLS 우회 연결)는 작업의 `owner_id`·`media_key`만 쓰고, 작업 생성 시 미디어 소유자를 확인합니다(코드 점검).

### 5.2 업로드와 FFmpeg

| 파일 | 결과 |
|---|---|
| ID3 + ffconcat(상대·절대 경로) | 거부(수정 전: 상대 경로 파일을 읽음) |
| ID3 + HLS(http·file) / ID3 + SDP(RTP) | 거부, 연결 0 |
| ADTS 시작 + HLS 텍스트 | 거부 |
| 길이 위조 M4A | `media_too_long`(수정 전: 통과, 2초 정산) |
| 오디오 트랙 200개 WebM | 정상(첫 트랙만 사용), 0.5초 |
| 0.7MB / 29분 384kHz 8채널 무음(압축 폭탄형) | 35초에 정상 처리, 실제 길이로 정산 |
| 31분 무음(0.3MB) | `media_too_long`, 0.1초 |
| 패킷 없는 Ogg / 텍스트를 MP3로 위장 | `audio_extract_failed`, 안내 문구 |

- 저장 키는 `소유자 id/미디어 UUID.검증된 확장자`이고, 원래 파일 이름은 표시용으로만 정리해 저장합니다(기존 테스트).

### 5.3 AI 처리 데이터

- 외부 연결: V3와 6장.
- 임시 폴더: 이번 Playwright 실행(AI 작업 4건) 뒤 E2E·개발 Worker 모두 `/tmp/ai-*` 0개. 강제 종료 경로는 STEP 07 결과 재사용.
- 로그: 3장 보강.
- 로그·백업의 개인정보 범위: 로그에는 사용자 id·작업 id·수치·예외 이름만 남고 이메일·토큰은 마스킹됩니다. 미디어 원본·자막 본문은 로그에 쓰지 않습니다. DB 백업에는 계정(이메일·비밀번호 해시)·자막·AI 결과가 들어가므로 운영 백업은 암호화 저장이 필요합니다(운영 배포는 개발 범위 밖).

### 5.4 보관과 삭제 (`tests/db/test_data_lifecycle.py`)

- 계정 삭제 뒤, 카탈로그에서 찾은 `owner_id`·`user_id` 열이 있는 모든 테이블(12개 이상: 프로젝트, 트랙, 자막, 미디어, AI 작업, AI 결과, 사용량, 동의, 세션, 토큰, 설정, 스타일, 테마 등)에서 **사용자 행 0개**, 저장 파일 삭제.
- 보관 기간 정리, AI 사용 중 파일 보호, 지운 미디어로 재시도 시 `media_unreadable`은 기존 테스트 회귀 통과.

### 5.5 CSRF와 서명 URL (`tests/db/test_csrf_sweep.py`, `test_data_lifecycle.py`)

- 앱의 경로 목록을 자동으로 읽어(새 경로도 자동 포함) 상태 변경 28개 경로를 점검했습니다.
  - 세션이 필요한 20개 경로: 토큰 없음·다른 세션 토큰·임의 문자열 → 모두 `403 csrf_failed`, 세션·데이터 변화 0.
  - 전체 28개 경로: 외부 Origin·`null`·`localhost:3000.evil.example` → 모두 `403 forbidden_origin`.
- 서명 링크: 만료(서명은 정상) 403, 다른 미디어 id로 옮긴 서명 403, 만료 시각만 늘린 링크 403.

### 5.6 인증·속도 제한·SMTP·Secret·컨테이너

- 운영 설정 검증: CORS 와일드카드·http 금지, JWT 비밀키 필수(32자 이상), 속도 제한 끄기 금지, Secure 쿠키 강제, `APP_BASE_URL` https·localhost 금지, SMTP 암호화(465/STARTTLS)·인증 필수, 인증서 검증(`create_default_context`).
- 속도 제한의 IP는 소켓 주소만 씁니다(`X-Forwarded-For` 위조 불가).
- 메일 헤더: 수신자에 CR/LF를 넣으면 메시지 생성 단계에서 거부.
- Secret: `.env*` git 제외, compose의 비밀값 6개 모두 환경변수 참조, 이미지 ENV에는 베이스 이미지의 공개 `GPG_KEY`만, git 이력 비밀값 패턴 0건.

## 6. AI 전체 파이프라인 외부 연결 검증

- 방법: E2E 컨테이너(`ca-pw`, 수정 코드로 재시작) 안에서 감시 스크립트(`docs/security/step08/egress_monitor.py`)를 켜고 Playwright 10개를 실행했습니다. 0.1초마다 컨테이너 네트워크의 모든 TCP·UDP 상대 주소를 읽어 새 주소와 그 소켓의 프로세스를 기록합니다.
- 감시 구간 10:26:52~10:31:21에 처리된 실제 AI 작업

| 작업 | 결과 | 단계 시간(초) |
|---|---|---|
| A. 전체 CC(`cc-mix.mp4`) | `needs-review` | 받기 1.3, 추출 1.5, 음성 인식(Whisper+VAD) 52.8, 화자 분리(pyannote+3D-Speaker) 21.7, 태깅(CED-tiny 효과음·음악) 2.2, 자막 통합 0.02, 결과 저장 0.2 |
| 재시도 시나리오 | `needs-review` | 음성 10.4, 화자 14.0, 태깅 1.0, 저장 0.07 |
| 실행 중 취소 | `canceled` | |
| 손상된 미디어 | `failed / audio_extract_failed` | |

- 결과: 새 연결 35건 모두 **내부**(호스트 브라우저 → API `172.20.0.1`, Docker DNS `127.0.0.11:53`). 감시 시작 전부터 있던 연결은 Redis(`172.20.0.3:6379`)와 PostgreSQL(`172.20.0.4:5432`) 2개뿐. **외부 주소 연결 0건**, 따라서 사용자 미디어의 외부 전송 0건.
- 수정 전에는 같은 VAD 단계에서 Microsoft 주소로 연결했으므로, 텔레메트리 비활성화가 유지되고 있음을 뜻합니다.
- E2E 컨테이너(API + Worker) 최대 메모리 981MiB(상한 2,560MiB).
- 한계: 0.1초 간격 표본이라 0.1초보다 짧게 열렸다 닫힌 연결은 놓칠 수 있습니다(수정 전 텔레메트리 연결은 수 초 유지되어 매번 잡혔습니다). 외부 네트워크를 끊은 상태에서의 실행은 구성 변경이 필요해 하지 않았습니다(STEP 09 계획 12장).

## 7. 전체 회귀 테스트

| 구분 | 항목 | 결과 |
|---|---|---|
| 백엔드 | pytest 단위 | **217개 통과**(STEP 07 200 + 신규 17), 164개 건너뜀(통합 전용) |
| 백엔드 | 통합(테스트 DB, Redis DB 5) | **376개 통과**, 5개 건너뜀(DB 생성·삭제가 필요한 마이그레이션 안전 테스트) |
| 백엔드 | Ruff check / format | 통과 / 129개 파일 통과(신규 4개 파일 서식만 정리 후 해당 테스트 32개 재실행 통과) |
| 프론트엔드 | TypeScript / ESLint | 통과 / 오류 0(경고 1건은 git 제외된 IPv6 우회 설정 파일) |
| 프론트엔드 | Vitest | **15개 파일 197개 통과**(193 + 신규 4) |
| 프론트엔드 | Next.js Build(`.next-e2e`) | 통과 |
| 브라우저 | Playwright | **10/10 통과**(3.8분, 수정 코드로 재시작한 E2E 백엔드) — AI 분석, 검토·수정·적용·저장·Undo/Redo, SRT/VTT 내보내기·다시 불러오기, 중복 요청·연결 끊김·취소·재시도, 저장 실패, 서명 링크 갱신, 다른 사용자 차단, 손상 미디어, 세션 만료, 월 한도 |

- 백엔드 단위 실행은 호스트 메모리 부족으로 40분 54초가 걸렸습니다(평소 약 4분). 결과에는 영향이 없습니다.
- Playwright 로그의 `/_vercel/insights/script.js` 404와 화면 이동 중 취소된 요청은 STEP 06부터 있던 정상 로그입니다.

## 8. 시스템 자원 제한

- Windows 여유 메모리가 0.6~0.8GB(전체 7.8GB)로 줄어 1차 세션에서 모델 로딩이 10초 → 70~280초로 느려졌고, 전체 체인 외부 연결 감시는 그 세션에서 끝내지 못하고 중단했습니다. 2차 세션에서 실제 Worker 작업으로 다시 검증했습니다(6장).
- 처리 시간 수치는 이 상태에서 잰 참고값입니다.
- 관찰: 개발 Beat의 `ai-recover-stale`(5분 주기) 전송 간격이 10:16→10:27(11분), 10:32→10:54(22분)으로 늘어났습니다. 컨테이너 시계는 정상이었고, 전송된 작업은 Worker가 모두 정상 처리했습니다(requeued 0, resent 0). 코드는 STEP 07에서 5분 간격을 확인한 것과 같아 호스트 자원 부족(Docker VM 지연)으로 보지만 원인은 확정하지 못했습니다. STEP 09 1장에서 여유 메모리가 있을 때 다시 확인합니다.

### 종료 후 환경 (2026-12-05 10:55 UTC)

- 개발: api·worker·beat·postgres·redis·mailpit 실행, Readiness 200, `pg_isready` 정상, Redis PONG, Worker Ping 1 node. `pnpm dev`(:3000) 실행 유지.
- 테스트: E2E 프론트(:3100) 종료, `ca-pw` 정지(삭제하지 않음). `ca-perf-*`, `ca-pw-fwd6`는 계속 정지 상태로 보존.
- 개발 DB·개발 Redis에는 테스트 데이터를 쓰지 않았습니다. Docker 볼륨·이미지·컨테이너를 지우지 않았습니다.
- 호스트: 여유 메모리 0.65GB / 7.8GB, C 드라이브 여유 20.8GB(세션 시작 24.1GB, Next 빌드·테스트 로그 증가분).

## 9. 남은 위험과 결정이 필요한 것

| 항목 | 현재 | 제안 |
|---|---|---|
| Redis 장애 시 인증 속도 제한 | fail-open(경고 로그 후 허용). 장애 중 로그인 무차별 대입 제한이 없음(Argon2id가 속도를 늦추긴 함) | 로그인·재설정은 프로세스 메모리 임시 제한으로 대체(권장) 또는 fail-closed |
| CSP | 없음(`X-Frame-Options`만 추가) | `default-src 'self'`부터 단계 적용, Playwright로 확인 |
| 의존성 취약점 | STEP 09에서 검사함 | 업그레이드(`cross-spawn`, `minimatch`, `pip`, `setuptools`) 승인 필요 |
| AI 요청 속도 제한 | 없음. 대기 중 취소는 Worker 비용 0, 실행 중 취소는 1초 안에 멈추지만 그 사이 처리는 무료 | 사용자별 활성 작업 1개(이미 있음)에 더해 시간당 요청 수 제한 검토 |
| JWT 키 길이 | 최소 32자(HS256 기준 충족) | 운영 키 64자 이상 권장, 키 교체 시 이전 키 허용 기간 |
| Worker 모델 볼륨 | 읽기·쓰기(다운로드 명령용) | 운영에서는 다운로드 뒤 읽기 전용 |
| 다른 onnxruntime 기본 동작 | 라이브러리 업그레이드 시 텔레메트리 동작이 바뀔 수 있음 | 업그레이드 때 `egress_monitor.py`로 다시 확인 |

## 10. 미검증 항목

- 의존성 업그레이드(STEP 09에서 검사 완료, 변경은 승인 필요)
- 외부 네트워크를 끊은 Docker 네트워크에서 AI 작업 실행(구성 변경 필요, STEP 09)
- 모델 파일 SHA-256 기록(STEP 09)
- 실제 SMTP 서버로 발송·수신(STEP 09, 외부 서비스 승인 필요)
- Chromium 외 브라우저(STEP 09 범위 밖으로 둘지 결정 필요)

## 11. 판정

필수 검증(취약점 수정과 회귀, 전체 회귀 테스트, Playwright 10/10, AI 전체 파이프라인 외부 연결 0건)을 모두 통과했습니다. **STEP 08 완료(승인 대기)**. BLOCKED·NOT TESTED 항목은 위에 이유와 함께 남겼고, STEP 09 계획([STEP_09_PLAN.md](STEP_09_PLAN.md))에 넘겼습니다.
