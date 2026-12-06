# STEP 09 계획 — 전체 시스템 최종 점검 (Caption Access v1.0)

- 상태: **계획만 작성 (2026-12-05). 승인 전에는 실행하지 않습니다.**
- 위치: Caption Access 개인 프로젝트의 마지막 개발 단계입니다. 기존 STEP 10(통합 점검)은 STEP 09에 합쳤고, STEP 11(정식 서비스 배포)은 개발 범위에서 제외합니다.
- 원칙
  - 새 기능을 만들지 않습니다. 실제로 돌려 보고, 깨진 것만 최소 범위로 고칩니다.
  - 쓰기가 필요한 검증은 테스트 DB(`caption_access_test`), Redis DB 5, E2E 컨테이너(`ca-pw`)에서 합니다. 개발 DB·개발 Redis에는 테스트 데이터를 넣지 않습니다.
  - 실제 SMTP처럼 외부로 나가는 검증은 실행 전에 따로 승인을 받습니다.
  - 비밀값은 출력하지 않습니다. 이미지 재빌드, 볼륨 삭제, DB 마이그레이션은 하지 않습니다(필요하면 승인 요청).
  - 각 검증에 시간 제한을 두고, 결과는 `docs/security/step09/`(또는 `docs/perf/step09/`)에 파일로 남겨 중단돼도 이어서 할 수 있게 합니다.

## 0. 시작 조건 (자원)

- 이 PC는 RAM 7.8GB이고 STEP 08 동안 여유가 0.6~0.8GB까지 줄어 테스트가 5~10배 느려졌습니다.
- 시작 전에 Windows 여유 메모리 **2GB 이상**을 확인합니다. 부족하면 대용량 검증(전체 AI 파이프라인, Playwright 전체, Next 빌드)을 미루고 사용자에게 알립니다. 사용자 프로그램은 임의로 종료하지 않습니다.
- `next dev`(:3000)와 E2E 프론트(:3100)를 동시에 띄우지 않는 것을 기본으로 합니다.

## 1. Docker와 개발 환경 실제 작동

| 확인 | 완료 조건 |
|---|---|
| Docker Desktop, WSL, IPv4·IPv6 localhost | 모두 정상 |
| `docker compose config --quiet`, `ps` | 오류 0, postgres·redis·mailpit healthy, api·worker·beat 실행 |
| Health / Readiness | 200 / 200 |
| Worker Ping / Beat | 1 node online / `ai-recover-stale`, `media-purge-expired` 실행 기록 |
| 모델 캐시 | `python -m app.ai.models status` 모두 ready(내려받기 없음) |
| 설정 | `AI_MAX_MEDIA_SECONDS=1800`, 업로드 500MB, Worker `mem_limit 2560m` |

## 2. 회원가입과 로그인 (자체 인증)

- 브라우저에서 회원가입 → 로그인 → 새로고침 후 세션 유지 → 로그아웃 → 보호 화면 접근 시 로그인 화면.
- 잘못된 비밀번호, 인증 전 로그인, refresh 토큰 재사용 탐지(기존 통합 테스트 재사용).

## 3. 이메일 인증

- 개발 메일함(mailpit 또는 outbox)으로 인증 메일 수신 → 링크 열기 → 인증 완료. 링크 재사용·만료 거부.
- 링크가 `APP_BASE_URL`로만 만들어지는지 메일 원문으로 확인.

## 4. 실제 SMTP 발송·수신 (승인 필요)

- 사용자가 준비한 실제 SMTP 계정과 받을 메일함으로 1회 발송·수신. STARTTLS 또는 SSL, 인증서 검증 켜짐.
- 비밀번호는 환경변수로만 넣고 출력하지 않습니다. 계정이 없으면 **NOT TESTED**로 기록합니다.

## 5. 비밀번호 재설정

- 재설정 메일 → 새 비밀번호 → 기존 세션 모두 로그아웃 → 새 비밀번호로 로그인. 링크 재사용 거부.
- 있는 계정·없는 계정의 응답이 같은지(STEP 08 결과 재확인).

## 6. 프로젝트와 미디어 관리

- 프로젝트 만들기·이름 바꾸기·삭제, 업로드 동의 → 업로드(오디오·영상) → 재생(서명 링크) → 삭제.
- 지원하지 않는 형식·500MB 초과·위장 파일 거부(기존 테스트 + 브라우저 1회).

## 7. AI 전체 파이프라인

- 짧은 대표 미디어(E2E `cc-mix.mp4`)로 음성 인식 → 화자 분리 → 효과음·음악 → CC 통합 → 결과 저장.
- 결과: `needs-review`, 단계별 상태 ok, 정산 1회, 임시 폴더 0, Worker 최대 메모리 기록.
- 장시간 미디어는 다시 돌리지 않습니다(STEP 07 결과 사용).

## 8. 자막 편집과 저장

- 검토 → 수정 → 적용 → 저장 → 새로고침 후 유지, Undo·Redo, 저장 실패 시 기존 자막 유지(Playwright A·B, errors).

## 9. SRT·WebVTT 내보내기

- 내보내기 → 다시 가져오기 결과 동일, 화자 이름 유지(Playwright C).
- STEP 08 주입 방지: 줄바꿈이 든 화자·본문이 자막을 추가하지 않음(Vitest `export-safety`).
- 가능하면 실제 플레이어(브라우저 `<track>`) 1회 재생 확인.

## 10. AI 작업 취소와 재시도

- 대기 중 취소, 실행 중 취소(1초 이내 멈춤), 재시도 3회 제한, 같은 요청 중복 방지(Playwright errors + 통합 테스트).

## 11. STEP 08 보안 회귀

- `test_ai_audio.py`(위장 재생목록·길이 위조·10개 형식), `test_idor_sweep.py`, `test_csrf_sweep.py`, `test_data_lifecycle.py`, `test_logging.py`, Vitest `export-safety`.
- 응답 헤더: 프론트 `X-Frame-Options: DENY`, `nosniff`, `Referrer-Policy`, 미디어 파일 `CSP: default-src 'none'; sandbox`.

## 12. AI 외부 연결 전체 검사 (STEP 08 미완료분)

- STEP 08에서 전체 파이프라인 감시를 끝내지 못했다면 여기서 반드시 합니다.
- 방법: E2E 컨테이너 안에서 `docs/security/step08/egress_monitor.py`를 켠 채 실제 AI 작업 1건을 처리합니다.
- 완료 조건: 처리 중 사설망·루프백이 아닌 외부 주소 연결 **0건**, 내부 연결은 PostgreSQL·Redis만.
- 가능하면 Worker를 외부 네트워크가 없는 Docker 네트워크에 두고 같은 작업이 성공하는지도 확인합니다(구성 변경은 승인 후, 일회용 컨테이너로).

## 13. 프론트엔드·백엔드 최종 테스트

| 구분 | 항목 |
|---|---|
| 백엔드 | pytest 단위, 통합(테스트 DB, 마이그레이션 안전 5개는 승인 없이는 제외), Ruff check·format |
| 프론트엔드 | TypeScript, ESLint, Vitest, Next.js Build(`.next-e2e`) |
| 브라우저 | Playwright 10개(1 worker, 재시도 없음) |
| 선택 | 의존성 취약점 검사 `pip-audit`·`pnpm audit`(외부 조회라 승인 필요) |

## 14. README와 포트폴리오 문서

- `README.md`: 소개, 화면, 구성도(Next.js ↔ FastAPI ↔ PostgreSQL·Redis·Celery·AI Worker), 실행 방법(Docker Compose), 테스트 방법, 기술 선택 이유, 한계.
- 포트폴리오용 요약: 문제, 역할, 핵심 결정(자체 인증, 로컬 AI, 검토 후 적용), 측정 결과(RTF, 메모리, 보안 수정 6건), 회고.
- 문서의 수치는 보고서에 있는 실측값만 씁니다.

## 15. v1.0 개발 완료 판정

- 1~13의 필수 항목이 모두 PASS이고, NOT TESTED 항목은 이유와 함께 문서에 남아 있으면 **Caption Access v1.0 개발 완료**로 판정합니다.
- FAIL이 있으면 최소 범위로 고친 뒤 해당 항목과 관련 회귀만 다시 돌립니다.
- 커밋은 사용자 요청이 있을 때만 합니다(마일스톤 A~STEP 09 전체가 아직 커밋 전).

## 승인이 필요한 것

- 실제 SMTP 발송(외부 서비스)
- 의존성 취약점 검사(외부 조회)
- 네트워크 없는 Docker 네트워크로 Worker를 띄우는 구성
- STEP 08에서 결정 대기인 정책(Redis 장애 시 인증 속도 제한, CSP, AI 요청 속도 제한)
- 테스트 컨테이너(`ca-perf-*`, `ca-pw-fwd6`)와 비교용 모델 파일 삭제
