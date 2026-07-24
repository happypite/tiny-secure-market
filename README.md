# Tiny Secure Market

Tiny Secure Market은 Django 기반의 작은 중고거래 플랫폼입니다. 회원가입, 로그인, 상품 등록/검색/수정, 상품별 메시지, 신고 및 관리자 검토, 플랫폼 포인트 송금 기능을 포함합니다.

## 주요 기능

- 사용자 회원가입, 로그인, 로그아웃
- 상품 등록, 목록 조회, 검색, 수정, 삭제, 판매 완료 처리
- 상품 이미지 업로드 및 서버 측 이미지 검증
- 상품 기반 1:1 메시지
- 사용자/상품/메시지 신고와 관리자 검토
- 사용자 포인트 송금 및 관리자 포인트 조정
- 관리자 감사 로그와 기본 보안 테스트

## 기술 스택

- Python 3.13
- Django 5.2
- PostgreSQL 16
- Redis 7
- Docker Compose

## 실행 요구사항

권장 실행 방식은 Docker Compose입니다.

- Docker Desktop
- Git

로컬 직접 실행을 원하면 다음이 필요합니다.

- Python 3.13
- PostgreSQL
- Redis

## Docker Compose로 실행

Windows PowerShell:

```powershell
git clone https://github.com/happypite/tiny-secure-market.git
cd tiny-secure-market
Copy-Item .env.example .env
docker compose up --build
```

Linux / WSL / macOS:

```bash
git clone https://github.com/happypite/tiny-secure-market.git
cd tiny-secure-market
cp .env.example .env
docker compose up --build
```

처음 실행 후 관리자 계정이 필요하면 새 터미널에서 아래 명령을 실행합니다.

```powershell
docker compose exec web python manage.py createsuperuser
```

시연 데이터가 필요하면 컨테이너 안에서 아래 명령을 실행합니다.

```powershell
docker compose exec web python manage.py seed_demo
```

브라우저에서 접속합니다.

```text
http://127.0.0.1:8000
```

## 로컬에서 직접 실행

먼저 PostgreSQL과 Redis를 실행해 둔 뒤 진행합니다. `.env.example`을 `.env`로 복사한 뒤 `POSTGRES_HOST`, `POSTGRES_PORT`, `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, `REDIS_URL` 값을 로컬 환경에 맞게 수정합니다.

Windows PowerShell:

```powershell
git clone https://github.com/happypite/tiny-secure-market.git
cd tiny-secure-market
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
Copy-Item .env.example .env
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

Linux / WSL / macOS:

```bash
git clone https://github.com/happypite/tiny-secure-market.git
cd tiny-secure-market
python -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
cp .env.example .env
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

접속 주소는 다음과 같습니다.

```text
http://127.0.0.1:8000
```

## 주요 환경변수

`.env.example` 파일을 복사해서 `.env`를 만들고 사용합니다. `.env`는 Git에 올리지 않습니다.

| 변수 | 설명 | 예시 |
| --- | --- | --- |
| `DJANGO_SETTINGS_MODULE` | Django 설정 모듈 | `config.settings.local` |
| `DJANGO_SECRET_KEY` | Django 비밀키 | 긴 랜덤 문자열 |
| `DJANGO_DEBUG` | 개발 모드 여부 | `True` |
| `DJANGO_ALLOWED_HOSTS` | 허용 호스트 | `127.0.0.1,localhost` |
| `DB_ENGINE` | DB 종류 | `postgres` |
| `POSTGRES_DB` | PostgreSQL DB 이름 | `tiny_secure_market` |
| `POSTGRES_USER` | PostgreSQL 사용자 | `tiny_market` |
| `POSTGRES_PASSWORD` | PostgreSQL 비밀번호 | 직접 변경 |
| `POSTGRES_HOST` | PostgreSQL 호스트 | `127.0.0.1` 또는 `db` |
| `POSTGRES_PORT` | PostgreSQL 포트 | `5432` |
| `REDIS_URL` | Redis 접속 URL | `redis://127.0.0.1:6379/0` |

포인트 송금은 동시성 제어를 위해 PostgreSQL 실행을 기준으로 설계했습니다. SQLite에서는 안전한 송금을 지원하지 않도록 처리되어 있으므로 Docker Compose 또는 PostgreSQL 환경으로 실행하는 것을 권장합니다.

## 테스트

```powershell
python manage.py test
python manage.py makemigrations --check --dry-run
python manage.py check
```

보안 점검 도구를 설치한 환경에서는 다음 명령도 사용할 수 있습니다.

```powershell
bandit -r apps config -x "*/tests.py"
pip-audit -r requirements.txt
```

## 종료, 로그 확인, 초기화

```powershell
# 컨테이너 종료
docker compose down

# web 컨테이너 로그 확인
docker compose logs -f web

# 컨테이너와 데이터 볼륨까지 초기화
docker compose down -v

# 다시 빌드 및 실행
docker compose up --build
```

`docker compose down -v`는 PostgreSQL 데이터와 업로드 미디어 볼륨을 삭제합니다. 기존 데이터가 필요하면 사용하지 마세요.

## 보안 관련 안내

- 실제 비밀값은 `.env`에만 저장하고 GitHub에 올리지 않습니다.
- `.env.example`의 기본 비밀번호와 비밀키는 예시값이므로 실행 전에 변경하는 것이 좋습니다.
- 운영 환경에서는 `DJANGO_DEBUG=False`, 강한 `DJANGO_SECRET_KEY`, 강한 `POSTGRES_PASSWORD`, HTTPS 설정을 사용해야 합니다.
- 업로드 이미지, 권한 검사, CSRF, rate limit, 송금 멱등성 및 DB 트랜잭션 처리를 코드에 포함했습니다.
