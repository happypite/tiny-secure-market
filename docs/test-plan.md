# Test Plan

## 기능 테스트

- 회원가입 시 지갑 자동 생성
- 일반 회원가입 지갑 초기 잔액 0P
- 상품 목록/상세/등록/수정/삭제
- 상품 검색과 정렬
- 대화 시작 및 메시지 전송
- 메시지 목록에서 상품 선택 후 첫 메시지로 새 대화 시작
- 일반 사용자 신고와 신고 기반 관리자 계정 정지
- 사용자/상품/메시지 신고
- 지갑 잔액 조회와 포인트 송금
- 관리자 포인트 지급/차감 원장
- 관리자 페이지 접근

## 보안 테스트

- 타인의 상품 수정 접근은 403
- CSRF 토큰 없는 상품 등록 요청은 403
- GET 대화 생성 요청은 405
- 메시지 목록의 새 메시지 폼은 공개된 타인 상품만 선택지로 제공
- 메시지 목록 POST는 대화를 생성하고 첫 메시지를 저장
- CSRF 토큰 없는 대화 생성 POST는 403
- 가짜 이미지 업로드는 ValidationError
- SVG와 과도한 픽셀 수 이미지는 ValidationError
- 참여하지 않은 사용자는 대화 조회 불가
- `messaging.view_conversation` 권한이 없는 staff는 타인 대화 조회 불가
- 대화 조사 권한이 있는 staff는 open/reviewing 메시지 신고가 연결된 대화만 조회 가능하며 감사 로그가 생성됨
- staff는 타인 대화에 메시지를 보낼 수 없음
- 일반 staff는 타인 메시지 신고 URL에 접근해도 404
- 정지 판매자의 상품은 무관한 사용자에게 신고 URL도 404
- 무관한 사용자는 관리자 숨김 상품 신고 URL에 접근해도 404
- 숨김 전 대화 참여자는 숨김 상품을 증거로 신고 가능
- 대화 조사 권한 staff는 이미 신고된 대화를 열람할 수 있지만 일반 메시지 신고를 새로 생성할 수 없음
- 정지 사용자가 포함된 대화에는 새 메시지 전송 불가
- 정지 사용자가 포함된 대화에서는 새 대화와 새 메시지 전송 불가
- 정지 판매자의 상품은 상품 목록에서 제외됨
- 정지 판매자의 상품 상세 URL을 직접 알아도 일반 사용자에게는 404
- 일반 사용자의 legacy 직접 차단 URL은 404로 fail-closed되고, 권한 있는 관리자만 진행 중 신고를 근거로 정지 사유를 입력해 사용자를 정지
- 정지 판매자의 상품은 공개 목록과 상세에서 숨겨짐
- 상품 조사 권한이 있는 staff만 정지 판매자 상품 상세 조회 가능
- 중복 idempotency key 송금은 한 번만 반영
- 기존 송금의 idempotency 재조회는 이후 수신자가 정지되어도 기존 결과 반환
- 같은 idempotency key에 다른 수신자/금액이 오면 거부
- SQLite처럼 행 잠금이 없는 DB에서는 송금 서비스가 명시적으로 실패
- PostgreSQL 환경에서 같은 idempotency key 동시 요청은 송금 1건만 생성
- PostgreSQL 환경에서 서로 다른 key의 동시 초과 송금은 한 건만 성공
- 잔액 부족 송금은 거부
- 지갑이 누락된 비정상 상태에서는 송금을 중단
- 지갑 대시보드는 누락된 지갑을 자동 재생성하지 않음
- 송금 전 현재 비밀번호 불일치 시 송금이 생성되지 않음
- 송금 전 현재 비밀번호 일치 시 송금 성공
- 관리자 포인트 지급/차감은 WalletAdjustment, 잔액, 감사 로그가 일치
- 신고 대상은 정확히 하나만 허용
- 같은 사용자의 같은 대상 중복 신고는 거부
- View를 통한 중복 신고는 500이 아니라 폼 오류로 처리
- 처리 완료/반려된 사용자·상품 신고 이후 새 사건은 다시 신고 가능
- 신고 상태는 허용된 전이만 가능하고 종료 상태에서 되돌릴 수 없음
- 신고 상태별 처리 필드 일관성은 DB 제약조건으로 강제됨
- `ReportAction`은 허용된 상태 전이만 DB에 저장되고 Report 삭제 시 보호됨
- 신고 대상 물리 삭제 시 Report는 보호됨
- 한 사용자에게 활성 `UserSanction` 2개는 DB에서 거부됨
- 이미 정지된 사용자에 대한 새 신고 처리는 기존 활성 제재에 `SanctionEvidence`를 추가함
- 활성화 시 해제 사유가 없거나 진행 중 신고가 남아 있으면 거부됨
- 이미 숨김 상품에 대한 두 번째 신고 처리도 no-op 상품 조치 원장으로 연결됨
- 메시지 신고는 기본 상품 숨김 action으로 처리할 수 없음
- 진행 중 상품 신고가 있으면 일반 상품 재공개가 거부됨
- 상품 재공개는 관리자 사유를 요구함
- 신고 내역 화면은 신고 접수, 상태 전이, 상품 조치, 계정 제재/해제 타임라인을 표시함
- 외부 `next` URL redirect는 거부
- Wallet, Transfer, AuditLog, Report, Product, ProductImage 관리자 삭제는 불가
- 이미지 오류가 포함된 상품 수정은 본문도 저장하지 않고 고아 파일도 남기지 않음
- 상품 생성 중 이미지 저장 실패 시 상품과 이미지가 모두 롤백되고 고아 파일도 남지 않음
- 이미지 6장 업로드는 디코딩 전에 거부됨
- 숨김 상품은 판매자가 삭제 처리할 수 없음
- 판매 완료 POST는 성공하고 GET은 405
- 판매 완료 상품은 공개 목록에서 제외됨
- 판매 완료 상품은 수정할 수 없음
- 관리자 숨김 action은 SOLD 판매 상태를 보존하고 관리자 노출 상태만 HIDDEN으로 변경
- 권한만 있고 staff가 아닌 사용자는 제한 상품을 조회할 수 없음
- 상품 삭제 중 감사 로그 실패 시 상품 상태가 롤백됨
- 관리자 사용자 정지 중 감사 로그 실패 시 계정 상태와 상품 숨김이 롤백됨
- 신고 생성 중 감사 로그 실패 시 Report가 롤백됨
- User `save(update_fields=["status"])` 후에도 `is_active`가 DB에서 동기화됨
- 일반 staff는 UserAdmin 변경 권한이 있어도 사용자 권한을 수정할 수 없음
- 사용자 정지 전용 화면과 서비스는 현재 관리자 본인과 superuser를 정지하지 않음
- 사용자 정지 전 세션은 정지 후 재활성화되어도 재사용 불가
- 관리자 로그인 실패 반복 요청은 rate limit으로 429 처리됨
- 정상 관리자 로그인 성공은 관리자 로그인 실패 카운터를 초기화함
- 로그인 후 민감 페이지 응답에는 `Cache-Control: no-store`가 포함됨
- 일반 사용자 화면에는 엄격한 Content-Security-Policy가 포함됨
- 로그인 실패 반복 요청은 rate limit으로 429 처리됨
- 로그인 실패 반복 요청은 IP+사용자명, IP 전체, 계정 전체 축에서 각각 rate limit으로 제한됨
- 정상 로그인 성공은 로그인 실패 rate limit 카운터를 초기화함
- 회원가입 rate limit은 User-Agent 변경으로 우회되지 않음
- production 설정은 짧거나 placeholder인 `DJANGO_SECRET_KEY`, 짧거나 placeholder인 `POSTGRES_PASSWORD`, 누락된 `REDIS_URL`을 거부하고 PostgreSQL이 아니면 시작을 거부함

## v21 추가 검증 항목

- `UserSanction`은 사용자당 활성 제재 1건만 허용하고, 해제 시각/해제자/해제 사유/시간 순서 제약을 DB에서 강제해야 한다.
- `SanctionEvidence`는 같은 신고가 같은 제재 또는 서로 다른 제재에 중복 연결되지 않게 해야 한다.
- 이미 정지된 사용자에게 새 근거 신고를 처리하면 새 활성 제재가 아니라 기존 활성 제재의 증거가 추가되어야 한다.
- 사용자 활성화 화면은 활성 제재, 근거 신고, 진행 중 신고를 보여주고 해제 사유를 요구해야 한다.
- 진행 중 신고가 있는 정지 사용자는 활성화 서비스가 거부해야 한다.
- 이미 숨김 상태인 상품에 대한 추가 신고도 `state_changed=False` 상품 조치 원장으로 남아야 한다.
- 메시지 신고는 관리자 상품 숨김 action에서 기본적으로 거부되어야 한다.
- 위험한 신고 admin action은 복수 선택 시 실행되지 않아야 한다.
- 제한 상품 열람은 `products.review_restricted_product` 권한이 있어야 하며 슈퍼유저 열람도 감사 로그가 남아야 한다.
- `transfer_points()`는 `receiver_username` 호환 인자를 받지 않아야 한다.
- 관리자 지갑 조정 현재 비밀번호 실패는 별도 rate limit으로 제한되어야 한다.
- Docker 이미지의 코드 파일은 appuser가 쓰기 불가능하고 media/staticfiles만 쓰기 가능해야 한다.
- PostgreSQL 환경에서 신고 후보 조회와 `Report` 잠금 쿼리가 nullable join `FOR UPDATE` 오류 없이 통과해야 한다.

## v21 실제 실행 결과

- `.venv\Scripts\python.exe manage.py test --verbosity 2`: 167개 통과, 24개 skip
- `.venv\Scripts\python.exe manage.py check`: 통과
- `.venv\Scripts\python.exe manage.py makemigrations --check --dry-run`: 통과
- `.venv\Scripts\python.exe manage.py check --deploy --settings=config.settings.production`: 통과
- `.venv\Scripts\python.exe -m bandit -r apps config -x "*/tests.py"`: 이슈 없음
- `.venv\Scripts\python.exe -m pip_audit -r requirements.txt --progress-spinner off --timeout 10`: 알려진 취약점 없음
- `docker compose build web`: 통과
- `docker compose run --rm web python manage.py test --verbosity 2`: PostgreSQL/Redis 환경 167개 통과, 3개 skip
- `docker compose run --rm web sh -c "python manage.py migrate --noinput && python manage.py verify_wallet_ledger"`: 통과
- `docker compose run --rm web sh -c "test ! -w /app/manage.py && test ! -w /app/apps/accounts/services.py && test -w /app/media && test -w /app/staticfiles"`: 통과
- `docker compose down`: 테스트 컨테이너/네트워크 정리 완료
- 비고: 현재 작업 디렉터리는 유효한 Git HEAD가 없어 v21 증거 파일 상단의 Git Commit SHA는 `NO_GIT_HEAD_UNCOMMITTED_WORKSPACE`로 기록했다. GitHub 제출 커밋 후 같은 명령을 다시 실행하면 커밋 SHA를 증거 파일에 채울 수 있다.

## 실행 명령

```powershell
python manage.py test
python manage.py makemigrations --check --dry-run
$env:DJANGO_SECRET_KEY="local-" + [System.Guid]::NewGuid().ToString("N") + [System.Guid]::NewGuid().ToString("N")
$env:DB_ENGINE="postgres"
$env:POSTGRES_PASSWORD="local-" + [System.Guid]::NewGuid().ToString("N") + [System.Guid]::NewGuid().ToString("N")
$env:REDIS_URL="redis://127.0.0.1:6379/0"
python manage.py check --deploy --settings=config.settings.production
bandit -r apps config -x "*/tests.py"
pip-audit -r requirements.txt
```

## v12 추가 검증 항목

- 사용자명은 모델 저장 시에도 최종 정규화/허용 문자/길이 정책을 통과해야 한다.
- 50개 초과 메시지가 있는 대화 상세는 기본으로 마지막 페이지를 보여주고 전송 후 마지막 페이지로 이동한다.
- 대화 조사 권한 staff도 신고가 해결된 대화나 신고가 없는 대화는 조회할 수 없다.
- 상품 이미지는 보호 URL을 사용하며 직접 `/media/...` 상품 이미지 URL은 제공되지 않는다.
- 숨김 상품 이미지는 공개 사용자에게 404이고 판매자 또는 권한 있는 관리자만 보호 뷰로 접근할 수 있다.
- 관리자 포인트 조정은 자기 자신의 지갑을 조정할 수 없다.
- 송금 현재 비밀번호 실패는 별도의 긴 rate limit으로 제한된다.
- 송금 잔액 스냅샷은 양쪽 모두 존재하거나 양쪽 모두 legacy unknown이어야 한다.
- `verify_wallet_ledger` 명령은 원장과 지갑 잔액이 일치하면 통과하고 직접 잔액 변경은 실패한다.
- 신고 상태 전환은 `moderation.change_report` 권한이 있는 staff만 가능하고 `ReportAction` 이력을 남긴다.
- 상품 신고 스냅샷에는 상품 상태, 판매자 상태, 이미지 SHA-256 해시가 포함된다.
- GitHub Actions는 PostgreSQL 전체 테스트, SQLite 전체 테스트, Docker 빌드를 수행한다.
- 기존 레거시 10,000P 지갑 보정 마이그레이션이 존재한다.
- 관리자 포인트 조정은 같은 idempotency key와 같은 내용이면 한 번만 반영된다.
- 관리자 포인트 조정은 같은 idempotency key를 다른 사용자, 다른 금액, 다른 사유로 재사용하면 거부된다.
- 관리자 포인트 조정은 staff가 아니거나 `wallets.add_walletadjustment` 권한이 없으면 거부된다.
- 관리자 포인트 조정은 단일 조정 한도와 지갑 잔액 상한을 초과할 수 없다.
- 수신자 지갑이 잔액 상한에 도달한 경우 송금이 거부된다.
- SQLite에서는 송금뿐 아니라 관리자 포인트 조정도 fail-closed로 거부된다.
- 인증 세션에 `session_version`이 없으면 로그아웃된다.
- 로그인, 회원가입, 관리자 로그인 페이지는 비인증 상태에서도 `Cache-Control: no-store`를 포함한다.
- 일반 로그인과 관리자 로그인은 사용자명을 같은 정규화 규칙으로 처리한다.
- 숨김 또는 삭제 상품의 기존 대화는 읽을 수 있지만 새 메시지 전송은 거부된다.
- 숨김 상품의 대화 시작 실패는 접근 불가 상세 페이지가 아니라 상품 목록으로 이동한다.
- 상품 검색은 rate limit을 초과하면 429를 반환한다.
- 상품 수정 POST는 rate limit을 초과하면 429를 반환한다.
- 타인의 상품 수정 URL은 404로 응답해 상품 존재 여부 노출을 줄인다.
- Product/Report admin은 add 권한을 허용하지 않는다.
- 내 상품과 신고 내역은 본인 데이터만 보여준다.
- 일반 사용자의 legacy 직접 차단 URL은 404로 fail-closed되고, 전용 권한이 있는 관리자만 진행 중 신고를 근거로 사용자를 정지할 수 있다.
- 상품 수정 내용과 신규 이미지가 모두 없으면 저장하지 않는다.
- 송금 대상 선택 목록에는 활성 플랫폼 사용자만 표시한다.
- 지갑 화면은 관리자 포인트 조정 내역을 보여준다.
- 대화 목록과 메시지 목록은 pagination으로 제한된다.

## v16 추가 검증 항목

- 관리자 계정 정지 화면에서 대상 사용자와 연결된 진행 중 신고 1건을 근거 신고로 선택해야 한다.
- 사용자 정지 성공 시 선택된 신고만 `OPEN -> REVIEWING -> RESOLVED`로 종료되고, 같은 사용자에 대한 다른 진행 중 신고는 열린 상태로 남아야 한다.
- 일반 신고 처리 완료 기본 공개 문구는 실제 제재가 없었다는 점을 명확히 표시해야 한다.
- 상품 검색 상단 폼은 태블릿 폭에서도 입력창과 select가 찌그러지지 않아야 하며, 활성 필터 칩은 개별 제거 링크를 제공해야 한다.
- 상품 이미지 보호 뷰는 `GET/HEAD` 외 unsafe method를 거부해야 한다.
- 관리자 포인트 조정 저장 직전 서비스 오류는 500이 아니라 관리자 화면 오류 메시지로 처리되어야 한다.

## v17 추가 검증 항목

- v17 소스 기준으로 SQLite 전체 테스트, PostgreSQL/Redis Docker 전체 테스트, Django check, migration dry-run, deploy check, Bandit, pip-audit, Docker build, 지갑 원장 검증 로그를 `docs/evidence/*-v17.txt`에 원본 출력으로 보관해야 한다.
- 관리자 계정 정지 화면의 근거 신고 선택지는 신고 유형, 대상, 신고자, 상세 일부, 상태, 접수 시각을 보여야 한다.
- 사기 의심, 욕설·괴롭힘, 기타 신고는 상세 내용 20자 미만이면 폼 오류로 거부되어야 한다.
- 신고 접수 성공 후 사용자는 상품 목록이 아니라 신고 내역으로 이동해 처리 상태를 확인할 수 있어야 한다.
- 메시지 시작 화면은 대화 가능한 전체 상품을 메모리에 list로 올리지 않고 검색어와 12개 단위 pagination을 사용해야 한다.
- 기존 대화가 있는 상품은 새 대화가 아니라 기존 대화 계속하기 상태로 표시되어야 한다.
- 조사 권한이 있는 사용자가 본인 참여 대화를 읽기 전용으로 열람할 때는 관리자 조사 열람 감사 로그로 오인 기록하지 않아야 한다.
- 비슈퍼유저 Product Admin은 공개·판매중·활성 판매자 상품만 조회할 수 있고, 제한 상품 객체 직접 열람 권한이 없어야 한다.
- 판매 완료는 확인 화면을 거친 뒤 POST로만 적용되어야 한다.
- rate limit 429는 HTML 오류 화면과 `Retry-After` header를 함께 반환해야 한다.
- 상품 상세, 내 상품, 판매자 프로필, 메시지 카드, 지갑, 신고 스냅샷의 가격·포인트 표시는 천 단위 구분을 일관되게 사용해야 한다.
- `seed_demo --reset`은 단일 관리자 포인트 조정 상한을 넘는 큰 차액을 하나의 원장으로 만들지 않고 명확한 오류로 중단해야 한다.
- 관리자 포인트 조정 저장 직전 서비스 오류는 같은 admin form의 non-field error로 표시되고 입력값은 유지되어야 한다.
- 이미지 RGB 변환 경로는 이전 Pillow 이미지 객체를 명시적으로 닫아 자원 해제를 가비지 컬렉션에만 의존하지 않아야 한다.

## v18 추가 검증 항목

- `accounts.suspend_user`와 `products.moderate_product`만 가진 staff는 사용자 제재 화면과 신고 종결 흐름에 접근할 수 없어야 한다.
- `moderation.view_report`만 추가된 staff도 신고를 종결하거나 사용자를 정지할 수 없어야 한다.
- `moderation.view_report`와 `moderation.change_report`까지 가진 staff만 신고 기반 사용자 제재를 수행할 수 있어야 한다.
- 비슈퍼유저 staff가 다른 staff의 제재 URL을 GET/POST로 직접 호출해도 신고 카드와 상세가 표시되기 전에 404로 차단되어야 한다.
- 공개 프로필의 `관리자 계정 정지` 버튼은 실제 제재 서비스 권한과 같은 조건에서만 표시되어야 한다.
- Django UserAdmin에는 일괄 사용자 정지 action이 없어야 하며, 사용자 정지는 근거 신고 선택 화면을 거쳐야 한다.
- `products.moderate_product` 권한이 없는 비슈퍼유저 Product Admin은 숨김 상품을 볼 수 없어야 한다.
- `products.moderate_product` 권한이 있는 비슈퍼유저 Product Admin은 활성 판매자의 숨김 상품을 보고 공개 action으로 되돌릴 수 있어야 한다.
- 비슈퍼유저가 숨김 상품 admin 상세 화면을 열면 `admin.product_restricted_view` 감사 로그가 생성되어야 한다.
- v15의 과거 증거 파일은 `docs/evidence/archive/v15/`에 분리되어 최신 제출 증거와 혼동되지 않아야 한다.

## v19 추가 검증 항목

- 제한 상품을 staff 조사 권한으로 열람하면 조사 배너가 표시되고, 판매자와 대화하기, 상품 신고, 판매자 신고 버튼은 표시되지 않아야 한다.
- 공개 상품 상세의 관리자 정지 버튼은 `can_moderate_users()`와 같은 권한 조합을 만족할 때만 표시되어야 한다.
- `products.view_product + products.moderate_product`만 가진 staff가 실제 Django ProductAdmin 목록에서 숨김/공개 action을 보고 POST로 실행할 수 있어야 한다.
- `products.moderate_product`가 없는 staff는 숨김 상품을 admin queryset과 action에서 볼 수 없어야 한다.
- `messaging.view_conversation`만 가진 staff는 신고가 연결된 타인 대화를 볼 수 없어야 한다.
- `messaging.view_conversation + moderation.view_report` 권한을 가진 staff만 신고 연결 대화를 조사할 수 있어야 한다.
- `WalletAdjustmentAdmin` form의 `is_valid()`만 호출해도 지갑 잔액, `WalletAdjustment`, `AuditLog`가 변경되지 않아야 한다.
- 포인트 조정 서비스 오류는 form validation 이후 저장 단계에서 발생해도 같은 admin form 오류로 표시되고 입력값을 유지해야 한다.
- 상품 검색 rate limit 테스트는 시간 버킷 경계에 의존하지 않아야 한다.

## v19 실제 실행 결과

- `.venv\Scripts\python.exe manage.py test --noinput`: 146개 통과, 23개 skip
- `.venv\Scripts\python.exe manage.py check`: 통과
- `.venv\Scripts\python.exe manage.py makemigrations --check --dry-run`: 통과
- `.venv\Scripts\python.exe manage.py check --deploy --settings=config.settings.production`: 통과
- `bandit -r apps config -x "*/tests.py"`: 이슈 없음
- `pip-audit -r requirements.txt --progress-spinner off --timeout 10`: 알려진 취약점 없음
- `docker compose build web`: 통과
- `docker compose run --rm web python manage.py test --noinput`: PostgreSQL/Redis 환경 146개 통과, 3개 skip
- `docker compose run --rm web python manage.py verify_wallet_ledger`: 통과
- `docker compose down`: 테스트 컨테이너/네트워크 정리 완료
- 비고: 현재 작업 디렉터리는 유효한 Git HEAD가 없어 v19 증거 파일 상단의 Git Commit SHA는 `NO_GIT_HEAD_UNCOMMITTED_WORKSPACE`로 기록했다. GitHub 제출 커밋 후 같은 명령을 다시 실행하면 커밋 SHA를 증거 파일에 채울 수 있다.

## v20 추가 검증 항목

- 사용자 정지 시 `UserSanction`이 근거 신고, 관리자, 정지 사유와 함께 생성되어야 한다.
- 사용자 활성화 시 열려 있는 제재 이력에 해제 관리자와 해제 시각이 기록되어야 한다.
- 상품 숨김/공개 시 `ProductModerationAction`이 생성되어야 하며 신고 기반 상품 숨김은 source report와 연결되어야 한다.
- ReportAdmin의 `처리완료 + 대상 상품 숨김` action은 `ReportAction`, `Product`, `ProductModerationAction`, `AuditLog`를 함께 변경해야 한다.
- `RESOLVED/REJECTED` 신고는 `processed_at`과 `processed_by` 없이 DB에 저장될 수 없어야 한다.
- `ReportAction`의 `OPEN -> OPEN` 같은 동일 상태 전이는 DB에서 거부되어야 한다.
- 동일 가격 상품 목록은 보조 정렬로 페이지 이동 중 중복·누락 가능성을 줄여야 한다.
- `DB_ENGINE` 허용값이 아니면 Django 설정 로딩 단계에서 실패해야 한다.
- 정지 사용자는 무관한 사용자가 UUID만 안다고 신고할 수 없어야 하며, 과거 대화 관계가 있는 사용자는 신고할 수 있어야 한다.
- 신고 조사 권한 staff는 타인 대화를 열람할 수 있어도 일반 메시지 신고를 생성할 수 없어야 한다.
- 메시지 상품 검색 반복 요청은 `conversation_product_search` rate limit으로 429 처리되어야 한다.
- 로그인 실패는 동일 IP의 여러 사용자명 시도와 여러 IP의 동일 계정 시도를 각각 제한해야 한다.
- 읽기 전용 대화에 direct POST가 들어오면 평문 403 대신 대화 화면의 오류 메시지로 전송 불가 사유가 표시되어야 한다.

## v20 실제 실행 결과

- `.venv\Scripts\python.exe manage.py test --noinput`: 156개 통과, 23개 skip
- `.venv\Scripts\python.exe manage.py check`: 통과
- `.venv\Scripts\python.exe manage.py makemigrations --check --dry-run`: 통과
- `.venv\Scripts\python.exe manage.py check --deploy --settings=config.settings.production`: 통과
- `bandit -r apps config -x "*/tests.py"`: 이슈 없음
- `pip-audit -r requirements.txt --progress-spinner off --timeout 10`: 알려진 취약점 없음
- `docker compose build web`: 통과
- `docker compose run --rm web python manage.py test --noinput`: PostgreSQL/Redis 환경 156개 통과, 3개 skip
- `docker compose run --rm web python manage.py verify_wallet_ledger`: 통과
- `docker compose down`: 테스트 컨테이너/네트워크 정리 완료
- 비고: 현재 작업 디렉터리는 유효한 Git HEAD가 없어 v20 증거 파일 상단의 Git Commit SHA는 `NO_GIT_HEAD_UNCOMMITTED_WORKSPACE`로 기록했다. GitHub 제출 커밋 후 같은 명령을 다시 실행하면 커밋 SHA를 증거 파일에 채울 수 있다.

## v18 실제 실행 결과

- `.venv\Scripts\python.exe manage.py test --noinput`: 142개 통과, 22개 skip
- `.venv\Scripts\python.exe manage.py check`: 통과
- `.venv\Scripts\python.exe manage.py makemigrations --check --dry-run`: 통과
- `.venv\Scripts\python.exe manage.py check --deploy --settings=config.settings.production`: 통과
- `bandit -r apps config -x "*/tests.py"`: 이슈 없음
- `pip-audit -r requirements.txt --progress-spinner off --timeout 10`: 알려진 취약점 없음
- `docker compose build web`: 통과
- `docker compose run --rm web python manage.py test --noinput`: PostgreSQL/Redis 환경 142개 통과, 3개 skip
- `docker compose run --rm web python manage.py verify_wallet_ledger`: 통과
- `docker compose down`: 테스트 컨테이너/네트워크 정리 완료
- 비고: 현재 작업 디렉터리는 유효한 Git HEAD가 없어 v18 증거 파일 상단의 Git Commit SHA는 `NO_GIT_HEAD_UNCOMMITTED_WORKSPACE`로 기록했다. GitHub 제출 커밋 후 같은 명령을 다시 실행하면 커밋 SHA를 증거 파일에 채울 수 있다.

## v17 실제 실행 결과

- `.venv\Scripts\python.exe manage.py test --noinput`: 138개 통과, 22개 skip
- `.venv\Scripts\python.exe manage.py check`: 통과
- `.venv\Scripts\python.exe manage.py makemigrations --check --dry-run`: 통과
- `.venv\Scripts\python.exe manage.py check --deploy --settings=config.settings.production`: 통과
- `bandit -r apps config -x "*/tests.py"`: 이슈 없음
- `pip-audit -r requirements.txt`: 알려진 취약점 없음
- `docker compose build web`: 통과
- `docker compose run --rm web python manage.py test --noinput`: PostgreSQL/Redis 환경 138개 통과, 3개 skip
- `docker compose run --rm web python manage.py verify_wallet_ledger`: 통과
- `docker compose down`: 테스트 컨테이너/네트워크 정리 완료
- 비고: 현재 작업 디렉터리는 유효한 Git HEAD가 없어 v17 증거 파일 상단의 Git Commit SHA는 `NO_GIT_HEAD_UNCOMMITTED_WORKSPACE`로 기록했다. GitHub 제출 커밋 후 같은 명령을 다시 실행하면 커밋 SHA를 증거 파일에 채울 수 있다.

## v16 실제 실행 결과

- `.venv\Scripts\python.exe manage.py test --noinput`: 132개 통과, 22개 skip
- `docker compose build web`: 통과
- `docker compose run --rm web python manage.py test --noinput`: PostgreSQL/Redis 환경 132개 통과, 3개 skip
- `.venv\Scripts\python.exe manage.py check`: 통과
- `.venv\Scripts\python.exe manage.py makemigrations --check --dry-run`: 통과
- `.venv\Scripts\python.exe manage.py verify_wallet_ledger`: 통과
- `docker compose down`: 테스트 컨테이너/네트워크 정리 완료

## v15 추가 검증 항목

- 신고 조사 권한이 있는 staff가 `내 대화` 목록에서 본인 일반 대화를 계속 확인할 수 있고, 신고 조사 대화는 `신고 조사` 목록에만 표시된다.
- 활성화 권한만 있는 staff는 정지 사용자 프로필에서 활성화 버튼을 볼 수 있으며, non-superuser staff는 다른 staff 프로필에서 정지 버튼을 보지 못한다.
- 정지된 사용자 프로필을 staff가 열람하면 `admin.restricted_user_profile_view` 감사 로그가 생성된다.
- 사용자 정지 성공 시 근거 신고 id가 `admin.user_suspend` metadata에 남고, 같은 트랜잭션에서 해당 신고가 `RESOLVED`와 `ReportAction`으로 처리된다.
- 사용자 신고 내역은 정지된 사용자 공개 프로필 링크를 제공하지 않고 신고 당시 snapshot username을 표시한다.
- 상품 검색 결과는 결과 수, 검색어/카테고리 필터 칩, 조건부 초기화 버튼, 검색 결과 없음 CTA를 표시한다.
- 공개 상품 이미지 요청은 대화 참여 여부 조회를 생략하고 short cache header를 반환한다.
- `seed_demo --reset`은 데모 거래 후 잔액을 50,000P로 되돌리는 보정 `WalletAdjustment`를 생성하고 `verify_wallet_ledger`를 통과한다.

## v15 실제 실행 결과

- `python manage.py check`: 통과
- `python manage.py makemigrations --check --dry-run`: 통과
- 현재 소스의 정적 테스트 메서드 수: 130개
- SQLite `python manage.py test --noinput`: 130개 통과, 21개 skip
- PostgreSQL Docker `python manage.py test --noinput`: 130개 통과, 3개 skip
- `python manage.py verify_wallet_ledger`: 통과
- `docker build .`: 통과
- `python manage.py check --deploy --settings=config.settings.production`: 통과, 문서화된 HSTS 관련 2개 check만 silenced
- `bandit -r apps config -x "*/tests.py"`: 이슈 없음
- `pip-audit -r requirements.txt`: 알려진 취약점 없음

## 보고서에 포함할 증거

- 테스트 통과 화면 또는 명령 출력
- `check --deploy` 결과
- Bandit 결과
- pip-audit 결과
- 보안 약점 수정 기록
- PostgreSQL 전용 송금 성공/동시성 테스트는 로컬 SQLite에서 스킵되므로 GitHub Actions 성공 화면
- SQLite에서는 송금 fail-closed 테스트가 실행되어야 함
