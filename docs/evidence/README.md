# 실행 증거 안내

이 디렉터리의 최신 원본 실행 로그는 버전 suffix가 붙은 파일이다. 이전 버전 증거는 `archive/` 아래로 분리했으며, 최종 보고서에는 가장 최신 버전의 `*-v*.txt` 파일을 우선 첨부한다.

현재 로컬 작업 디렉터리는 유효한 Git HEAD가 없어 최신 증거 파일의 `Git Commit SHA`가 `NO_GIT_HEAD_UNCOMMITTED_WORKSPACE`로 기록되어 있다. GitHub 제출 커밋을 만든 뒤 같은 명령을 다시 실행하면 해당 커밋 SHA를 증거 파일에 반영할 수 있다.

## v21 최신 증거

- `test-sqlite-v21.txt`: 로컬 SQLite 모드 전체 테스트 167개 통과, 24개 skip
- `test-postgresql-v21.txt`: Docker Compose PostgreSQL/Redis 환경 전체 테스트 167개 통과, 3개 skip
- `django-check-v21.txt`: Django 시스템 체크 통과
- `migrations-check-v21.txt`: migration dry-run 통과
- `deploy-check-v21.txt`: production 설정 deploy check 통과
- `bandit-v21.txt`: Bandit 정적 보안 검사 이슈 없음
- `pip-audit-v21.txt`: 의존성 취약점 검사 이슈 없음
- `docker-build-v21.txt`: Docker web 이미지 빌드 통과
- `docker-permissions-v21.txt`: 컨테이너 내부 appuser 코드 쓰기 불가, media/staticfiles 쓰기 가능 확인
- `verify-wallet-ledger-v21.txt`: Docker PostgreSQL/Redis 환경 지갑 원장 검증 통과
- `docker-compose-down-v21.txt`: PostgreSQL 테스트용 임시 Compose 리소스 정리 로그

`test-sqlite-v21.txt`와 `test-postgresql-v21.txt`에는 일부 테스트가 의도적으로 403/404/429/500 또는 감사 로그 실패를 발생시키며 Django logger가 warning/error를 출력한 기록이 포함될 수 있다. 최종 unittest 결과인 `OK`가 해당 시나리오의 기대 결과다.

## 이전 v20/v19/v18/v17 증거

- v20 증거: `archive/v20/`
- v19 증거: `archive/v19/`
- v18 증거: `archive/v18/`
- v17 증거: `archive/v17/`

## 이전 v15 증거

이전 v15 증거는 `archive/v15/`에 보관한다.

- `archive/v15/test-sqlite.txt`: v15 SQLite 모드 전체 테스트 130개 통과, 21개 skip
- `archive/v15/test-postgresql.txt`: v15 Docker Compose PostgreSQL/Redis 환경 전체 테스트 130개 통과, 3개 skip
- `archive/v15/django-check.txt`, `archive/v15/migrations-check.txt`: Django 시스템 체크와 migration dry-run
- `archive/v15/deploy-check.txt`: production 설정의 deploy check
- `archive/v15/bandit.txt`, `archive/v15/pip-audit.txt`: 정적 보안 평가와 의존성 취약점 평가
- `archive/v15/verify-wallet-ledger.txt`: 지갑 원장 무결성 검증 명령
- `archive/v15/docker-build.txt`: Docker 이미지 빌드 검증
- `archive/v15/docker-compose-down-after-postgresql-test.txt`: PostgreSQL 테스트용 임시 Compose 리소스 정리 로그

PostgreSQL 전용 송금 동시성 테스트는 SQLite에서 skip되고, SQLite에서는 송금 fail-closed 경로가 별도로 검증된다.
