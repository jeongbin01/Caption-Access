# Caption Access Backend

FastAPI API + Celery AI worker. 시간 값은 API 전체에서 **초(second)** 단위입니다.

## 구조

```
app/
  main.py            앱 생성, CORS, 요청 ID 미들웨어, 오류 핸들러
  core/              설정(env), 로깅(개인정보 마스킹), 공통 오류, 요청 ID
  db/                SQLAlchemy Base, 엔진·세션
  api/v1/            라우터 (/api/v1/...)
  models/ schemas/ repositories/ services/
  ai/providers/      교체 가능한 AI 공급자 (STEP 08~)
  workers/           Celery 앱 (Redis)
alembic/             DB 마이그레이션 (스키마 관리 주체)
tests/
```

## 로컬 실행 (Windows/macOS/Linux)

```bash
cd backend
python -m venv .venv
.venv/Scripts/python -m pip install -e ".[dev]"   # macOS/Linux: .venv/bin/python
cp .env.example .env
.venv/Scripts/python -m uvicorn app.main:app --reload --port 8000
```

- Swagger UI: http://localhost:8000/api/docs
- OpenAPI: http://localhost:8000/api/v1/openapi.json
- Liveness: `GET /api/v1/health` · Readiness(DB·Redis 실제 연결): `GET /api/v1/health/ready` (실패 시 503)

## Docker Compose (api, worker, postgres, redis)

```bash
docker compose up -d --build              # 저장소 루트에서
docker compose run --rm api alembic upgrade head
docker compose run --rm api pytest
docker compose run --rm -e RUN_INTEGRATION=1 api pytest -m integration
```

Celery prefork 워커는 Windows 네이티브에서 동작하지 않으므로 워커는 Docker로 실행합니다.

## 테스트·린트

```bash
.venv/Scripts/python -m pytest          # 단위 테스트 (통합 테스트는 자동 건너뜀)
.venv/Scripts/ruff check . && .venv/Scripts/ruff format --check .
```

## 오류 응답 형식

```json
{"error": {"code": "not_found", "message": "요청한 항목을 찾을 수 없어요.", "request_id": "…", "details": []}}
```

모든 응답에 `X-Request-ID` 헤더가 붙습니다. 500 오류는 내부 내용을 숨기고 요청 ID만 돌려줍니다.
