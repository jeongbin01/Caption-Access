# 메일 발송 (운영 기준)

가입 인증, 인증 메일 재발송, 비밀번호 재설정, 비밀번호 변경 안내, 회원 탈퇴 안내, 보안 알림(세션 탈취 의심), 가입 시도 안내를 보냅니다. 코드는 표준 SMTP만 쓰므로 발송 서비스를 바꿔도 `.env` 값만 바꾸면 됩니다.

## 1. 구조

```
회원가입·재설정 API ──(커밋 후)──► mail_delivery.dispatch
                                   ├─ 운영(MAIL_VIA_WORKER): Celery 큐 "mail.send_auth" ─► 워커 ─► SMTP
                                   │     일시 오류 30초·1·2·4·8분 재시도 / 인증 실패·5xx는 재시도 안 함
                                   │     큐 장애 시에만 API가 SMTP로 직접 발송
                                   └─ 개발: API 백그라운드 작업에서 직접 발송
MAIL_PROVIDER: smtp(실제 SMTP) | mailpit(로컬 메일함) | outbox(.eml 파일) | disabled
```

- 실제 SMTP가 실패해도 **개발용 메일함으로 전환하지 않습니다**(운영은 `smtp`만 허용, 실패는 로그와 재시도로 처리).
- 템플릿: `backend/app/services/email_templates.py` (한국어 기본, 영어 지원 — 프로필 언어 `locale=en`이면 영어). 텍스트+HTML, 표 기반 반응형(600px, 모바일 전체 폭 버튼), 원격 이미지 없음(CC 배지와 워드마크를 HTML로 그림).
- 링크는 `APP_BASE_URL`로만 만들고(요청의 Host 헤더를 쓰지 않음), 토큰은 `#` 뒤에 붙어 서버 로그·Referer에 남지 않습니다.

## 2. 환경변수

| 변수 | 설명 |
|---|---|
| `MAIL_PROVIDER` | `smtp` / `mailpit` / `outbox`. 비우면 `SMTP_HOST`가 있으면 smtp, 없으면 outbox(.eml) |
| `SMTP_HOST`, `SMTP_PORT` | SMTP 서버 |
| `SMTP_STARTTLS` | 587 등에서 STARTTLS (기본 true) |
| `SMTP_SSL` | 465의 암묵적 TLS. 포트 465면 자동으로 켜짐 |
| `SMTP_USER`, `SMTP_PASSWORD` | 인증 정보(서버 환경변수에만. 코드·저장소·로그에 남기지 않음) |
| `SMTP_FROM_EMAIL`, `SMTP_FROM_NAME` | 보내는 사람(`Caption Access <주소>`) |
| `SMTP_REPLY_TO` | 선택: 답장 받을 주소(없으면 발신 전용 안내만) |
| `APP_BASE_URL` | 메일 링크의 기준 주소. 운영은 https, localhost 금지 |
| `MAIL_VIA_WORKER` | 워커 큐 발송. 비우면 운영 on / 개발 off |
| `COMPOSE_PROFILES=mailpit` | 로컬 메일함 컨테이너 실행(+ `MAIL_PROVIDER=mailpit`, 프론트 `NEXT_PUBLIC_DEV_MAILBOX_URL=http://localhost:8025`) |

운영(`APP_ENV=production`)에서 다음이 어긋나면 서버가 시작되지 않습니다: `MAIL_PROVIDER`가 smtp가 아님, `SMTP_HOST` 없음·로컬 주소, 암호화 없음, 인증 정보 없음, 보내는 주소가 `.local`/`example.com` 등, `APP_BASE_URL`이 https가 아니거나 localhost, `RATE_LIMIT_ENABLED=false`.

## 3. 네이버 SMTP (개발·소규모 테스트용)

1. 네이버 메일 → 환경설정 → **POP3/IMAP 설정** → **POP3/SMTP 사용: 사용함** → 저장
2. 네이버 2단계 인증을 쓰면 내정보 → 보안설정 → **애플리케이션 비밀번호** 생성(로그인 비밀번호로는 SMTP 로그인 불가)
3. 루트 `.env`:
   ```
   MAIL_PROVIDER=smtp
   SMTP_HOST=smtp.naver.com
   SMTP_PORT=465
   SMTP_SSL=true
   SMTP_USER=아이디@naver.com
   SMTP_PASSWORD=<비밀번호 또는 애플리케이션 비밀번호>
   SMTP_FROM_EMAIL=아이디@naver.com      # SMTP_USER와 같아야 함(다르면 네이버가 거부)
   ```
   (587 + `SMTP_STARTTLS=true`도 가능)
4. `docker compose up -d api worker` → `docker compose exec api python -m app.tools.mail_check 받을주소`

제약: 개인 주소라 하루 발송량 제한이 있고, 운영 검증의 "서비스 도메인 발신" 요건과 맞지 않아 운영용으로는 권장하지 않습니다.

## 4. Mailjet SMTP (운영 권장 예시)

1. Mailjet 가입(무료 플랜 존재, 한도·요금은 가입 시 확인 — 계정 생성은 사전 승인 후 진행)
2. **Senders & Domains**에서 발신 도메인(예: `caption-access.app`) 추가 → 안내하는 SPF·DKIM 레코드를 DNS에 등록 → 인증 완료 확인
3. **API Key Management**에서 API Key / Secret Key 확인
4. `.env`:
   ```
   MAIL_PROVIDER=smtp
   SMTP_HOST=in-v3.mailjet.com
   SMTP_PORT=587
   SMTP_STARTTLS=true
   SMTP_USER=<API Key>
   SMTP_PASSWORD=<Secret Key>
   SMTP_FROM_EMAIL=no-reply@caption-access.app   # Mailjet에서 인증한 도메인
   SMTP_FROM_NAME=Caption Access
   ```
   (465 + `SMTP_SSL=true`도 지원)

## 4-1. 기존 Supabase 프로젝트로 인증·재설정 메일 보내기 (`AUTH_EMAIL_PROVIDER=supabase`)

네이버 SMTP 없이 **회원가입 인증·인증 재발송·비밀번호 재설정** 메일만 기존 Supabase 프로젝트의 Auth가 보내요. 나머지 메일(비밀번호 변경 알림, 탈퇴 안내, 보안 알림, 이미 가입된 주소 안내)은 그대로 `MAIL_PROVIDER`(개발: Mailpit)로 가요.

계정·비밀번호(Argon2id)·세션·CSRF·데이터는 모두 이 백엔드에 남아요. Supabase는 메일을 보내고 "이 주소의 주인이 링크를 열었다"는 것만 확인해 줘요. Supabase DB와 Storage는 쓰지 않아요.

```
AUTH_EMAIL_PROVIDER=supabase
SUPABASE_URL=https://<프로젝트 ref>.supabase.co
SUPABASE_PUBLISHABLE_KEY=sb_publishable_...   # 공개 키만. secret/service_role 키는 설정 단계에서 거부
```

### 제한 (Supabase 공식 문서 기준)
- 기본 메일 서비스는 **프로젝트 팀원(Organization Team) 주소로만** 보내요. 그 밖의 주소는 "Email address not authorized"로 거부돼요.
- **프로젝트 전체 시간당 2통**이에요(예고 없이 바뀔 수 있음). 같은 주소는 60초에 한 번만 요청할 수 있어요.
- 운영용이 아니에요(SLA 없음). 일반 사용자에게 보내려면 Supabase에 직접 SMTP를 연결해야 해요.
- 받는 사람에게 네이버 SMTP나 애플리케이션 비밀번호는 필요 없어요.
- Supabase가 429(발송 한도 초과)를 돌려주면 자동으로 다시 시도하지 않아요. 로그에 `supabase rate limited`가 남고, 화면 응답은 평소와 같아요(가입 여부 노출 방지). 1시간 뒤 "다시 받기"를 누르면 돼요.

### 흐름과 보안
1. 백엔드가 기존 일회용 토큰(`auth_tokens`: 목적·사용자·만료·1회 사용)을 만들고, 그 토큰에서 HMAC(`JWT_SECRET_KEY`)으로 PKCE verifier를 만들어요. Supabase에는 S256 challenge와 돌아올 주소(`/auth/verify-email?rid=…` 또는 `/reset-password/update?rid=…`)만 보내요.
2. 처음 쓰는 주소면 Supabase 계정을 무작위 비밀번호로 만들고 가입 확인 메일이 가요. 이미 확인된 Supabase 계정이면 인증에는 로그인 링크(magic link), 재설정에는 비밀번호 재설정 메일이 가요. 실제 비밀번호는 Supabase로 보내지 않아요.
3. 메일 링크를 열면 Supabase가 `?rid=…&code=…`로 돌려보내요. 페이지는 주소창에서 바로 지우고 `rid.code`를 API로 보내요.
4. API는 토큰 행을 잠근 채 그 토큰에서 만든 verifier로만 code를 교환해요. 그래서 다른 사람·다른 요청·다른 목적의 링크는 교환되지 않아요. 이어서 확인하는 것:
   - Supabase 계정 이메일 = 로컬 계정 이메일
   - 흐름 종류(amr): 인증은 `email/signup`·`magiclink`·`otp`, 재설정은 `recovery`·`email/signup`(Supabase 계정이 없던 주소)
   - 만료
5. 통과하면 토큰을 사용 처리하고(동시 요청은 1건만 성공), Supabase 세션은 즉시 로그아웃해요. Supabase 토큰은 저장하거나 브라우저로 돌려주지 않아요.
6. 일반 Supabase access token이나 `rid`만으로는 인증·재설정이 되지 않아요. 비밀번호 재설정은 기존과 같이 모든 세션을 끊어요.
7. Supabase에 연결할 수 없으면 503 "잠시 후 같은 링크로 다시 시도"로 응답해요. 링크는 그대로 쓸 수 있고, 로컬 계정은 바뀌지 않아요.

token_hash + verifyOtp 방식도 서버에서 검증할 수 있지만, Supabase 메일 템플릿을 고쳐야 해요. PKCE 방식은 기본 템플릿 그대로 요청 단위 결합을 보장해서 이 방식을 택했어요.

### Supabase 대시보드에서 확인할 것
- Authentication → URL Configuration
  - **Site URL**: `http://localhost:3000`
  - **Redirect URLs**: `http://localhost:3000/auth/verify-email*`, `http://localhost:3000/reset-password/update*` (전체 와일드카드 `/**`는 쓰지 않음)
- Authentication → Emails → Templates: Caption Access 한국어 템플릿을 붙여 넣어요(`docs/email-templates/supabase/`, 다시 만들기: `docker compose exec api python -m app.tools.supabase_templates /tmp/t`).
  - **Confirm signup** ← `confirm-signup.html`, 제목 `confirm-signup.subject.txt`
  - **Magic Link** ← `magic-link.html`, 제목 `magic-link.subject.txt`
  - **Reset Password** ← `reset-password.html`, 제목 `reset-password.subject.txt`
  - 링크는 반드시 `{{ .ConfirmationURL }}` 그대로 둬요(PKCE 확인에 필요). 붙여 넣지 않으면 Supabase 기본 영어 메일이 가요.
- Organization → Team: 메일을 받을 주소가 팀원이어야 해요.

## 5. 운영 도메인 DNS (스팸함 방지)

발송 서비스 화면이 정확한 값을 알려 줍니다. 아래는 형태 예시입니다.

| 레코드 | 이름 | 값 | 목적 |
|---|---|---|---|
| TXT (SPF) | `@` | `v=spf1 include:spf.mailjet.com ~all` | 이 서비스가 도메인 메일을 보내도 됨. **도메인당 SPF 한 줄**(이미 있으면 `include:`만 추가) |
| TXT (DKIM) | `mailjet._domainkey` 등 서비스가 준 이름 | 서비스가 준 공개키 | 메일 서명(위조 방지) |
| TXT (DMARC) | `_dmarc` | `v=DMARC1; p=none; rua=mailto:dmarc@caption-access.app` | 처음엔 `p=none`으로 보고서만 받고, 문제없으면 `p=quarantine` → `p=reject`로 강화 |

확인: Gmail에서 받은 메일의 "원본 보기"에 `SPF: PASS`, `DKIM: PASS`, `DMARC: PASS`가 나오면 완료입니다.

## 6. 보안

| 항목 | 내용 |
|---|---|
| 비밀값 | SMTP 비밀번호·키는 서버 환경변수(`SecretStr`)에만. `mail_check`도 "설정됨/없음"만 출력 |
| 토큰 노출 | 메일 본문을 로그에 남기지 않음. 워커 작업 결과로 저장하지 않음(`ignore_result`). 링크 토큰은 `#` 뒤 |
| 남용 방지 | 주소당 1분 1통(재발송 대기시간) + 1시간 3통, IP당 1시간 20통. 운영에서 끌 수 없음 |
| 계정 존재 노출 | 가입·재발송·재설정은 계정 유무와 관계없이 같은 202 응답(없는 주소엔 메일도 보내지 않음) |
| HTML 삽입 | 템플릿의 모든 동적 값은 HTML 이스케이프. 사용자 이름 등 입력값은 메일에 넣지 않음 |
| TLS | 시스템 CA로 인증서·호스트명 검증(`ssl.create_default_context`). 검증 실패는 재시도하지 않고 오류 |
| 실패 처리 | 요청 응답은 메일 결과와 무관(202). 실패는 분류해 로그(본문·토큰 제외), 일시 오류만 재시도 |

## 7. 점검

```
docker compose exec api python -m app.tools.mail_check 받을주소 [--en]
```
설정 여부(값 제외)·발송 결과·실패 힌트를 보여 줍니다. **"SMTP 전송 성공"은 서버가 받았다는 뜻**이고, 실제 수신은 받은편지함·스팸함에서 확인해야 합니다.
