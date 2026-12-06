# Caption Access 기여 가이드

## 브랜치

| 브랜치 | 시작점 | PR 대상 | 용도 |
| --- | --- | --- | --- |
| `main` | 기존 기본 브랜치 | — | 배포 가능한 릴리스 |
| `develop` | `main` | `main` | 기능 통합, 스테이징 검증, 릴리스 PR |
| `feature/<issue>-<slug>` | `develop` | `develop` | 사용자 기능 추가 |
| `fix/<issue>-<slug>` | `develop` | `develop` | 일반 결함 수정 |
| `refactor/<issue>-<slug>` | `develop` | `develop` | 사용자 동작을 유지하는 구조 개선 |
| `hotfix/<issue>-<slug>` | `main` | `main` | 운영 긴급 수정 |

핫픽스가 병합되면 `main → develop` 동기화 PR을 열고, 이후 스테이징에서 충돌과 회귀를 확인합니다. 이미 공유한 작업 브랜치는 대상 브랜치를 병합해 최신화합니다. 릴리스 성공 후 실제 배포에 사용한 커밋에 `vX.Y.Z` 태그와 릴리스 기록을 남깁니다.

## 이슈와 커밋

1. 이슈에 사용자 문제, 완료 조건, 재현 또는 검증 방법을 기록합니다. 접수 시 유형(`bug`, `enhancement`, `maintenance`), 우선순위, 담당자를 정합니다.
2. 한 커밋에는 리뷰와 되돌리기가 가능한 한 가지 목적을 담습니다. 동작 변경에 필요한 테스트, 계약, 마이그레이션은 해당 변경과 함께 포함합니다. 무관한 포매팅과 로컬 산출물은 제외합니다.
3. `git add -p` 또는 명시적 경로로 선택하고 `git diff --cached`를 검토합니다. 신규 파일은 내용을 확인한 뒤 개별 경로로 추가합니다.
4. 커밋과 PR 제목은 `type(scope): 설명`을 사용합니다. 예시는 `feat(auth): 비밀번호 재설정 추가`, `fix(worker): 재시도 중복 처리 방지`, `ci: PR 검증 워크플로 추가`입니다. 추가 유형은 `refactor`, `test`, `docs`, `build`, `chore`입니다. 호환성이 깨지면 `!` 또는 `BREAKING CHANGE:` 푸터로 영향과 전환법을 기록합니다. [Conventional Commits](https://www.conventionalcommits.org/en/v1.0.0/)

## 검증과 PR

- 프런트는 `pnpm install --frozen-lockfile` 후 `pnpm check`로 타입, 린트, 단위 테스트, 빌드를 확인합니다. 백엔드는 Python 3.11 가상환경에서 `backend/`로 이동해 `python -m pip install ".[dev]"`, `ruff check .`, `ruff format --check .`, `python -m pytest`를 실행합니다.
- PostgreSQL·Redis, 스키마, 실제 AI, 브라우저 흐름에 영향이 있으면 [README의 통합 검증 절차](README.md)를 따라 격리된 테스트 DB에서 확인합니다. CI 필수 검사에는 자격증명이나 모델 다운로드가 필요하지 않습니다.
- 이슈를 완료하는 기본 브랜치 대상 PR에는 `Closes #번호`를 사용합니다. GitHub 자동 종료는 기본 브랜치 대상에서 동작하므로 `develop` 대상에는 `Refs #번호`를 쓰고 릴리스 PR에서 완료를 연결합니다.
- 검토자는 요구사항, 회귀, 접근성, 개인정보, DB 호환성과 롤백을 확인합니다. 작성자는 검증 결과를 첨부하고 변경 요청 및 대화를 해결합니다.
- `Create a merge commit`으로 병합해 기능별 커밋과 PR 기록을 보존합니다. 기능 브랜치 삭제 전 대상 브랜치에 병합됐는지 확인합니다.

## GitHub 설정

관리자가 초기 두 CI 작업의 실행을 확인한 다음 `main`과 `develop`에 규칙을 적용합니다. PR과 대화 해결, 최신 대상 브랜치에서 성공한 `Frontend`·`Backend`를 요구하고, 브랜치 삭제와 강제 푸시를 제한합니다. merge commit을 허용하고 선형 이력 요구는 끕니다. 리뷰어가 합류하면 독립 승인 1건 및 새 리뷰 가능 변경 시 기존 승인 해제를 요구합니다. 단독 운영 중에는 승인 수 0으로 두고 PR에 자체 점검 근거를 기록합니다. 저장소 공개 여부와 플랜에 따라 규칙을 적용할 수 없는 경우 동일한 기준으로 수동 확인합니다. Issues를 활성화하고 비공개 취약점 신고 채널을 설정한 다음 템플릿을 확인합니다. [GitHub rulesets](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/available-rules-for-rulesets)

도입 순서는 [Git 상태 점검](docs/GIT_AUDIT.md), 운영 검증은 [배포 계획](docs/OPERATIONS.md)을 참고합니다.
