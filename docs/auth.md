# 인증과 파일 저장

Caption Access는 외부 인증·저장 서비스 없이 FastAPI + PostgreSQL + Redis로 동작합니다.

## 1. 구조

```
브라우저 (localhost:3000)
  └─ lib/auth/api-auth.ts ── fetch(credentials: include) ──▶ FastAPI (localhost:8000)
       · 세션 = HttpOnly 쿠키 (JS가 읽을 수 없음)                ├─ /api/v1/auth/*   로그인·가입·세션
       · 메모리에는 CSRF 토큰만                                    ├─ /api/v1/me       프로필·탈퇴
                                                                  ├─ /api/v1/media/*  파일
                                                                  └─ PostgreSQL (RLS) · Redis(rate limit) · Storage
```

- 프론트엔드와 API는 **같은 사이트**여야 쿠키가 전달됩니다. 로컬에서는 둘 다 `localhost`로 접속하세요(`127.0.0.1`은 다른 사이트로 취급됨). 운영에서는 `app.example.com` + `api.example.com`처럼 같은 상위 도메인을 씁니다.

## 2. API

| 메서드 | 경로 | 설명 |
|---|---|---|
| POST | `/api/v1/auth/register` | 가입. 항상 202 `accepted`(가입 여부 노출 없음). 인증 메일 발송 |
| POST | `/api/v1/auth/verify-email` | `{token}` 이메일 인증(일회용, 24시간) |
| POST | `/api/v1/auth/resend-verification` | 인증 메일 재전송(항상 202) |
| POST | `/api/v1/auth/login` | 로그인. 쿠키 설정 + `{user, csrf_token}` |
| POST | `/api/v1/auth/refresh` | refresh 쿠키 회전 |
| GET | `/api/v1/auth/session` | 현재 사용자 + CSRF 토큰(새로고침 후 복원) |
| POST | `/api/v1/auth/logout` | 이 브라우저 세션 종료 |
| POST | `/api/v1/auth/forgot-password` | 재설정 메일(항상 202) |
| POST | `/api/v1/auth/reset-password` | `{token, password}` 재설정(일회용, 30분). 모든 세션 종료 |
| POST | `/api/v1/auth/change-password` | 현재 비밀번호 확인 후 변경. 다른 세션 종료 |
| GET/PATCH | `/api/v1/me` | 프로필 조회·수정 |
| DELETE | `/api/v1/me` | 탈퇴(`confirm_email` + `password`). 모든 데이터와 업로드 파일 삭제 |

메일 링크는 `#token=` **fragment**를 씁니다. 서버 로그·프록시·Referer에 남지 않고, 페이지가 읽은 즉시 주소창에서 지웁니다.

## 3. 보안 설계

| 항목 | 구현 |
|---|---|
| 비밀번호 | Argon2id(argon2-cffi 기본값). 없는 계정도 같은 연산을 해서 응답 시간이 같음 |
| Access token | JWT HS256, 15분, `iss`/`aud`/`typ`/`sid` 필수. 쿠키 `ca_access`(HttpOnly, Path=/) |
| Refresh token | 256bit 무작위, DB에는 SHA-256만. 쿠키 `ca_refresh`(HttpOnly, Path=/api/v1/auth), 14일 |
| 회전·재사용 탐지 | 사용할 때마다 새 토큰. 이미 회전된 토큰이 다시 오면 그 세션 계보 전체를 폐기(다른 탭의 동시 갱신은 20초 유예) |
| 즉시 무효화 | 요청마다 세션 계보가 살아 있는지 확인 → 로그아웃·비밀번호 변경·재사용 탐지가 바로 반영 |
| CSRF | 쿠키로 인증한 쓰기 요청은 `X-CSRF-Token`(세션별 HMAC) 필요 + 허용 Origin만 통과 |
| 쿠키 | SameSite=Lax, 운영은 Secure 강제(`COOKIE_SECURE=false` 금지) |
| CORS | 정확한 출처만(`CORS_ALLOWED_ORIGINS`), 와일드카드 금지, 운영은 https만 |
| Rate limit | Redis 고정 창. 로그인 계정당 15분 10회·IP당 50회, 가입 IP당 시간당 10회, 메일 계정당 시간당 3회. 키에는 이메일·IP의 해시만 저장. Redis 장애 시 통과(로그 경고) |
| 계정 존재 노출 | 가입·재설정·재전송은 같은 응답. 로그인 실패 메시지 동일. 이미 가입된 이메일로 가입하면 그 주소로 안내 메일만 발송 |
| 로그 | `app.security` 로거에 user_id만 기록. 이메일·토큰·비밀번호는 기록하지 않고, 실수로 남아도 마스킹 |
| DB 권한 | `password_hash`·세션·토큰 테이블은 사용자 역할로 읽을 수 없음(RLS + 컬럼 권한) |

## 4. 파일 저장

| 항목 | 내용 |
|---|---|
| Provider | `STORAGE_PROVIDER=local`(Docker 볼륨 `app-data`의 `/data/storage`) 또는 `s3`(AWS S3·R2·MinIO 등, `S3_*`) |
| 업로드 | `POST /api/v1/projects/{id}/media?kind=audio&filename=…`, 본문 = 파일 바이트(스트리밍). 해당 AI 업로드 동의 필요 |
| 검증 | 확장자 + 선언 MIME + **실제 파일 시그니처**가 모두 일치해야 함. 최대 `MAX_UPLOAD_MB`(기본 500MB), 빈 파일 거부 |
| 저장 키 | `<owner id>/<media id>.<ext>`: 서버가 생성(사용자 파일명은 표시용으로만 저장). 경로 이탈 이중 검사, 덮어쓰기 금지 |
| 다운로드 | `GET /api/v1/media/{id}/download-url` → 5분짜리 서명 링크(S3는 presigned URL). Range 지원(영상 탐색), `nosniff`·CSP sandbox |
| 삭제 | `DELETE /api/v1/media/{id}`, 탈퇴 시 전체 파일 삭제, 보관기간(기본 7일)이 지나면 `media.purge_expired` 작업이 삭제. 진행 중인 AI 작업이 쓰는 파일은 삭제(409 `media_in_use`)·정리 모두 보류 |
| 동의 버전 | 업로드에는 `UPLOAD_CONSENT_VERSION`(기본 `2026-11-01`, `lib/auth/consent.ts`와 동일) 동의가 필요. 이전 버전 동의는 403 `consent_outdated` |
| 화면 | 스튜디오 영상 아래 ‘클라우드 파일’(계정 프로젝트만): 동의 모달 → 실제 진행률 업로드(XHR)·취소·재시도 → 목록·남은 보관일·재생·삭제. 로컬 파일 재생은 그대로 |
| 서명 링크 만료 | 재생 중 링크가 만료되면 `<video>` 오류 시 새 링크를 받아 같은 위치에서 이어서 재생(연속 2회 실패 시 중단) |

## 4-1. 정기 작업 (Celery Beat)

| 작업 | 주기 | 내용 |
|---|---|---|
| `media.purge_expired` | 1시간 | 보관기간 지난 파일 삭제. 500개 단위 배치(최대 20회), Redis 락으로 중복 실행 방지, `SKIP LOCKED`, AI 작업 중 파일 보호, DB 일시 오류 시 재시도(최대 3회) |
| `ai.recover_stale` | 5분 | 하트비트가 끊긴 AI 작업을 다시 대기열에 넣거나(시도 남음) 실패 처리 |

`beat` 서비스는 하나만 실행합니다. 워커가 멈춰 있던 동안 밀린 실행은 만료(`expires`)되어 쌓이지 않습니다.

## 4-2. AI 작업 (모델 미설치)

| 항목 | 내용 |
|---|---|
| API | `GET /ai/status`, `POST /projects/{id}/ai/jobs`, `GET /ai/jobs`, `GET /ai/jobs/{id}`, `POST /ai/jobs/{id}/cancel`, `POST /ai/jobs/{id}/retry`, `GET /ai/usage` |
| 현재 상태 | `AI_PROVIDER=none` → `available: false`, 요청은 503 `ai_unavailable`. 가짜 결과를 만드는 코드는 앱에 없음(테스트 대역만 `tests/`에 있음) |
| 흐름 | `queued → processing → needs-review → completed`, 실패 `failed`(사용량 해제), 사용자 취소 `canceled` |
| 워커 | 원본 다운로드 → FFmpeg로 모노 16kHz WAV 추출(영상 트랙 제외) → 사용량 예약 → Provider 전사(실제 진행률·하트비트·취소 확인) → 결과를 제안으로 저장 + 사용량 정산 |
| 중복 방지 | 프로젝트당 진행 중 작업 1개(부분 유니크 인덱스), `idempotency_key`, 워커는 `queued` 상태만 잠금 후 가져감 |
| 사용량 | `usage_records` 예약 → 정산/해제, `(job, feature)` 유니크로 재시도 이중 과금 방지, 사용자별 advisory lock. 월 한도 `AI_MONTHLY_LIMIT_SECONDS`(요금제 미확정이라 기본 미적용) |

## 5. 환경변수

| 위치 | 변수 |
|---|---|
| 프론트 `.env.local` | `NEXT_PUBLIC_API_URL=http://localhost:8000` |
| 루트 `.env` (compose) | `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB`, `JWT_SECRET_KEY`, 선택: `APP_BASE_URL`, `SMTP_HOST`, `STORAGE_PROVIDER`, `S3_*`, `MAX_UPLOAD_MB` |
| 백엔드 단독 실행 `backend/.env` | `backend/.env.example` 참고 |

개발용 docker compose는 `RATE_LIMIT_ENABLED=false`(로그인·가입·메일 요청 횟수 제한 끔)가 기본입니다. 제한을 시험하려면 `.env`에 `RATE_LIMIT_ENABLED=true`를 넣으세요. 운영에서는 끌 수 없습니다.

운영 필수: `JWT_SECRET_KEY`(32자 이상), `APP_BASE_URL`(https), SMTP 설정, https CORS. 빠지면 서버가 시작되지 않습니다.

## 6. 메일

운영 메일 구성(Provider 선택, 네이버·Mailjet 설정, DNS SPF·DKIM·DMARC, 보안, 점검 도구)은 [email.md](email.md)를 보세요. 로컬 메일함(Mailpit)은 선택 실행입니다: `.env`에 `COMPOSE_PROFILES=mailpit`, `MAIL_PROVIDER=mailpit`.

## 7. 이전 인증에서 옮겨 온 계정

마이그레이션 0003은 예전 `auth.users` 계정을 `users`로 **복사**합니다(id·이메일·인증 상태 유지). 비밀번호 해시는 옮길 수 없으므로 이 계정들은 로그인 화면의 "비밀번호를 잊으셨나요?"로 새 비밀번호를 정해야 합니다. 원본 `auth` 스키마는 지우지 않습니다.
