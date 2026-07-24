# Tiny Secure Market

## v21 정밀 검토 반영 요약

- 한 사용자에게 동시에 활성 `UserSanction`이 여러 개 생기지 않도록 DB unique constraint를 추가하고, 여러 신고는 `SanctionEvidence`로 하나의 활성 제재에 누적 연결하도록 보강했습니다.
- 사용자 활성화는 전용 확인 화면에서 활성 제재와 진행 중 신고를 확인한 뒤 해제 사유를 필수 입력해야 하며, 진행 중 신고가 남아 있으면 활성화를 거부합니다. Django UserAdmin의 일괄 활성화 action도 제거했습니다.
- 이미 숨김 상태인 상품에 대한 두 번째 신고 처리도 `ProductModerationAction(state_changed=False)`으로 남겨, 상태 변경이 없더라도 어떤 신고가 어떤 관리자 판단에 연결됐는지 재구성할 수 있습니다.
- 메시지 신고로 상품을 자동 숨김 처리하지 못하게 하고, 위험한 신고 관리자 action은 한 번에 한 건만 실행하도록 제한했습니다.
- `Report` 상태별 처리 필드 제약조건을 `OPEN`, `REVIEWING`, `RESOLVED/REJECTED`별로 강화하고, `ReportAction`은 허용된 상태 전이만 DB에서 저장되게 했으며, 신고 삭제 시 이력이 사라지지 않도록 `PROTECT`를 적용했습니다.
- 제한 상품 조사는 `products.review_restricted_product` 전용 권한으로 분리했고, 슈퍼유저의 제한 상품 상세 열람도 감사 로그에 남깁니다.
- 상품 재공개는 사유 입력과 진행 중 상품 신고 확인을 요구하고, 신고 내역 화면에는 신고 접수, 관리자 상태 전이, 상품 숨김/공개, 계정 정지/해제의 공개 가능한 타임라인을 표시합니다.
- 송금 서비스는 `receiver_id` 단일 계약만 허용하며, 관리자 포인트 조정의 현재 비밀번호 실패에는 별도 rate limit을 적용했습니다.
- Docker 이미지에서 애플리케이션 코드·템플릿·설정은 appuser 쓰기 권한을 갖지 않도록 하고, `media`와 `staticfiles`만 쓰기 가능하게 분리했습니다.
- PostgreSQL에서 nullable join이 포함된 신고 조회에 `FOR UPDATE`가 붙지 않도록 신고 후보 조회와 실제 `Report` 행 잠금을 분리했습니다.
- `docs/evidence/*-v21.txt`에 SQLite 167개 테스트, PostgreSQL/Redis Docker 167개 테스트, Django check, migration dry-run, deploy check, Bandit, pip-audit, Docker build, 지갑 원장 검증 로그를 새로 생성했습니다.

## v20 정밀 검토 반영 요약

- 신고 처리와 실제 제재의 연결성을 높이기 위해 `UserSanction`과 `ProductModerationAction` 이력 모델을 추가했습니다. 관리자 계정 정지와 상품 숨김/공개는 이제 감사 로그뿐 아니라 구조화된 제재 원장에도 남습니다.
- `ReportAdmin`에 `처리완료 + 대상 상품 숨김`, `처리완료 + 대상 계정 정지` action을 추가해 신고 상태와 실제 조치가 다른 화면에서 따로 처리되며 어긋나는 위험을 줄였습니다.
- `Report` 종료 상태의 `processed_at/processed_by` 일관성과 `ReportAction`의 동일 상태 전이를 DB `CheckConstraint`로 차단합니다.
- 상품 목록 정렬은 `created_at/id`, `price/id` 보조 정렬을 사용해 동일 가격·동일 시각 상품의 pagination 순서가 흔들리지 않게 했습니다.
- `DB_ENGINE` 허용값을 `sqlite`, `postgres`로 제한해 오타가 SQLite 실행으로 조용히 대체되지 않도록 했습니다.
- 일반 메시지 신고는 대화 참여자만 가능하게 분리했습니다. 신고 조사 권한으로 타인 대화를 열람한 staff는 일반 사용자 신고를 새로 만들 수 없습니다.
- 정지 사용자 신고는 무관한 사용자의 UUID 기반 접근을 막고, 과거 대화/송금 관계가 있는 사용자는 증거 보존 목적으로 신고할 수 있게 했습니다.
- 메시지 상품 검색에 `conversation_product_search` rate limit을 추가하고, 로그인 실패 제한을 `IP+사용자명`, `IP 전체`, `계정 전체` 세 축으로 보강했습니다.
- 평문 403/500 응답을 줄이고 `PermissionDenied` 또는 전용 오류 템플릿/폼 오류를 사용하도록 상품, 메시지, 신고, 지갑 경로를 정리했습니다.
- 최종 버전은 최신 마이그레이션으로 생성한 신규 PostgreSQL 데이터베이스를 기준으로 검증합니다. 개발 과정에서 생성된 이전 버전 DB의 자동 업그레이드는 제출 지원 범위에서 제외합니다.
- v20 당시 `docs/evidence/*-v20.txt`에 SQLite 156개 테스트, PostgreSQL/Redis Docker 156개 테스트, Django check, migration dry-run, deploy check, Bandit, pip-audit, Docker build, 지갑 원장 검증 로그를 생성했습니다. 현재 해당 파일은 `docs/evidence/archive/v20/`에 보관합니다.

## v19 정밀 검토 반영 요약

- 제한 상품을 staff가 조사 권한으로 열람할 때 일반 구매·대화·신고 버튼이 노출되지 않도록 상품 상세 화면을 조사 모드와 일반 이용 모드로 분리했습니다.
- 상품 상세의 `관리자 계정 정지` 버튼은 실제 제재 서비스와 같은 `can_moderate_users()` 권한 조합을 사용합니다.
- `ProductAdmin` 숨김/공개 action에 `permissions=["moderate"]`와 `has_moderate_permission()`을 적용해 `products.change_product` 없이도 전용 `products.moderate_product` 권한으로 실제 Admin action을 수행할 수 있게 했습니다.
- 타인 대화 조사 권한은 `messaging.view_conversation`뿐 아니라 `moderation.view_report`도 요구하도록 강화했습니다.
- `WalletAdjustmentAdmin`은 더 이상 form validation 단계에서 지갑 잔액이나 원장을 변경하지 않습니다. 검증은 검증만 수행하고 실제 조정은 admin 저장 단계에서 한 번 실행됩니다.
- 상품 검색 rate limit 테스트는 시간 버킷 경계에 흔들리지 않도록 고정 시간으로 검증합니다.
- v19 당시 v17/v18 실행 증거는 `docs/evidence/archive/`로 분리하고, v19 제출 증거는 v19 파일만 루트에 두도록 정리했습니다.
- `docs/evidence/*-v19.txt`에 SQLite 146개 테스트, PostgreSQL/Redis Docker 146개 테스트, Django check, migration dry-run, deploy check, Bandit, pip-audit, Docker build, 지갑 원장 검증 로그를 새로 생성했습니다.

## v18 정밀 검토 반영 요약

- 사용자 제재 권한을 `accounts.suspend_user`, `products.moderate_product`, `moderation.view_report`, `moderation.change_report` 조합으로 강화했습니다. 신고를 볼 수 없거나 처리할 수 없는 staff는 제재 화면과 신고 종결 흐름에 들어갈 수 없습니다.
- 비슈퍼유저 staff가 다른 staff 계정의 제재 URL을 직접 열어도 신고 카드와 상세가 렌더링되기 전에 404로 차단합니다.
- Django UserAdmin의 일괄 사용자 정지 action을 제거했습니다. 사용자 정지는 근거 신고 1건을 명시 선택하는 전용 제재 화면을 통해서만 수행합니다.
- 공개 프로필의 `관리자 계정 정지` 버튼 표시 조건도 동일한 통합 권한 함수로 맞춰 UI와 서버 정책 불일치를 줄였습니다.
- `products.moderate_product` 권한을 가진 비슈퍼유저 Product Admin은 활성 판매자의 숨김 상품을 다시 검토하고 공개할 수 있습니다. 숨김 상품 상세를 Django Admin에서 열람하면 `admin.product_restricted_view` 감사 로그가 남습니다.
- `docs/evidence/*-v18.txt`에 SQLite 142개 테스트, PostgreSQL/Redis Docker 142개 테스트, Django check, migration dry-run, deploy check, Bandit, pip-audit, Docker build, 지갑 원장 검증 로그를 새로 생성했습니다.
- v15의 오래된 실행 증거 파일은 `docs/evidence/archive/v15/`로 분리하고, 최신 제출 증거는 버전 suffix가 붙은 파일을 우선 사용하도록 문서화했습니다.

## v17 정밀 검토 반영 요약

- `docs/evidence/*-v17.txt`에 SQLite, PostgreSQL/Redis Docker, Django check, migration dry-run, deploy check, Bandit, pip-audit, Docker build, Docker 환경 지갑 원장 검증 원본 로그를 새로 생성했습니다.
- 관리자 계정 정지 화면의 근거 신고 선택을 카드형 UI로 바꿔 신고 유형, 대상, 신고자, 상세 일부, 상태, 접수 시각을 함께 확인할 수 있게 했습니다.
- 사기·괴롭힘·기타 신고는 상세 내용을 20자 이상 요구해 빈약한 신고가 제재 근거가 되는 위험을 줄였습니다.
- 메시지의 새 대화 상품 선택은 전체 상품을 한 번에 렌더링하지 않고 검색과 12개 단위 페이지네이션으로 제한합니다. 기존 대화가 있는 상품은 “기존 대화 계속하기”로 표시합니다.
- 비참여 staff의 신고 조사 열람만 `admin.conversation_view` 감사 로그로 기록하고, 조사 권한이 있는 실제 참여자의 자기 대화 열람은 조사 로그로 오인하지 않게 했습니다.
- 비슈퍼유저 Product Admin은 공개·판매중·활성 판매자 상품만 볼 수 있게 제한해 제한 상품 조회를 감사 로그가 남는 조사 경로로 모았습니다.
- 판매 완료는 확인 화면을 거친 뒤 POST 처리하며, 400/403/404/429/500 오류 템플릿과 현재 메뉴 표시, 전역 금액 천 단위 표시를 보강했습니다.
- 관리자 포인트 조정 저장 직전 오류는 같은 admin form의 오류로 표시되어 입력값을 유지합니다.

## v16 정밀 검토 반영 요약

- 관리자 계정 정지 화면에서 진행 중 신고 1건을 `정지 근거 신고`로 명시 선택하도록 했고, 선택된 신고만 `OPEN -> REVIEWING -> RESOLVED` 전이와 `ReportAction`으로 처리합니다. 같은 사용자에 대한 다른 진행 중 신고는 자동 종료하지 않습니다.
- 계정 정지 감사 로그에는 선택된 `source_report_id`를 기록하고, 실제 제재가 없는 일반 신고 처리 완료 기본 문구는 “별도 제한 조치 없음”으로 중립화했습니다.
- 상품 검색 상단 폼을 grid 기반 반응형 레이아웃으로 바꿔 태블릿 폭에서 입력창과 select가 찌그러지지 않게 했고, 활성 필터 칩은 개별 제거 링크로 개선했습니다.
- 상품 가격은 `intcomma`로 표시하고, 검색 결과 없음 패널은 grid 전체 폭을 사용하도록 수정했습니다.
- 상품 이미지 보호 뷰는 `GET/HEAD`만 허용해 unsafe method가 파일 응답으로 이어지지 않게 했습니다.
- 관리자 포인트 조정은 저장 직전 서비스 오류가 발생해도 500으로 노출하지 않고 관리자 화면 오류 메시지로 되돌아가도록 보강했습니다.
- 기존 운영 DB의 레거시 사용자명·지갑 데이터 한계는 별도 마이그레이션/운영 백업 정책이 필요한 범위로 문서화된 상태를 유지합니다.

## v15 보안·기능 보강 요약

- 신고 조사 권한이 있는 staff의 메시지 목록을 `내 대화`와 `신고 조사` 탭으로 분리해 개인 대화가 조사 큐에 가려지지 않도록 했습니다.
- 계정 정지가 성공하면 근거가 된 진행 중 신고를 같은 트랜잭션 안에서 처리 완료로 닫고, `ReportAction`, 사용자 표시 결과, `AuditLog`에 source report 추적 정보를 남깁니다.
- 활성화 전용 staff도 정지 사용자 프로필에서 `사용자 활성화` 버튼을 볼 수 있고, non-superuser staff가 다른 staff 또는 자기 자신을 제재하는 버튼은 화면에서도 숨깁니다.
- 신고 내역에서 정지된 사용자 프로필 링크를 제거하고 신고 당시 snapshot username을 우선 표시해 404 이동을 방지했습니다.
- 공개 상품 이미지는 불필요한 대화 참여 여부 DB 조회를 건너뛰고 `private, max-age=300` 캐시를 허용하며, 숨김·증거성 이미지는 계속 `no-store`로 처리합니다.
- 상품 검색 화면에 결과 수, 활성 필터 칩, 조건부 초기화 버튼, 검색 결과 없음 CTA를 추가하고 상품 카드 이미지 영역 전체를 링크로 확장했습니다.
- skip link, `:focus-visible`, reduced motion, lazy loading을 보강하고, “인증 사용자/안전한 송금”처럼 실제 기능보다 강한 신뢰 표현을 제거했습니다.
- `seed_demo --reset`은 데모 비밀번호뿐 아니라 현재 잔액과 50,000P의 차이를 보정 `WalletAdjustment`로 기록해 원장 검증과 일치하도록 했습니다.

## v14 보안·기능 보강 요약

- 일반 사용자 직접 차단 모델과 런타임 로직을 제거하고, legacy 차단 URL은 404 fail-closed로 닫았습니다.
- 사용자 제재는 `accounts.suspend_user`와 `products.moderate_product` 권한을 모두 가진 staff가 진행 중 신고를 근거로 할 때만 가능하며, 다른 staff 계정 제재는 슈퍼유저에게만 허용합니다.
- 사용자 활성화는 별도 `accounts.activate_user` 권한으로 분리했습니다.
- 사용자 정지는 전용 제재 화면에서 근거 신고를 명시 선택하고, Django Admin의 일괄 정지/활성화 action은 제공하지 않습니다.
- Conversation/Message admin과 ProductImage admin은 슈퍼유저 조회 전용으로 제한해 staff의 우회 열람을 막았습니다.
- 신고 종료 시 관리자 메모 또는 사용자 표시 결과를 요구하고, 신고 내역 화면에 처리 결과 요약을 표시합니다.
- 포인트 송금 서비스는 수신자 username 대신 immutable PK를 기준으로 잠그고 송금해 username 변경에 의한 오송금을 방지합니다.
- `seed_demo`는 강한 데모 비밀번호를 사용하고, 데모 포인트를 `WalletAdjustment` 원장과 감사 로그로 생성합니다.
- 기존 이미지 수와 신규 이미지 수의 합이 제한을 초과하면 이미지 디코딩 전에 거부합니다.

## v13 UI·기능 보강 요약

- 상품 등록/수정 화면을 실제 마켓 폼 형태로 재구성하고, 상품 설명은 여러 줄 입력과 자동 줄바꿈이 가능한 입력창으로 제공합니다.
- 상품 수정 화면에서 기존 이미지가 사라져 보이지 않도록 현재 등록 이미지를 미리 보여주며, 필드와 이미지가 모두 동일하면 저장하지 않고 `수정된 내용이 없습니다.` 오류를 표시합니다.
- 상품 상세의 수정·판매 완료·삭제 버튼 높이와 정렬을 통일했습니다.
- 메시지 시작 화면에서 상품 한 개만 보이는 셀렉트 대신, 공개 상품 전체를 판매자 프로필 정보와 함께 카드 형태로 선택하도록 변경했습니다.
- 판매자 공개 프로필 화면과 상품·대화 상대 정보를 함께 보여주는 메시지 UI를 추가했습니다.
- 신고 내역에서 신고 대상, 상세 사유, 신고 당시 상품/메시지 스냅샷을 펼쳐 확인할 수 있습니다.
- 포인트 송금 대상은 현재 활성 상태인 플랫폼 사용자 목록에서만 선택할 수 있으며, 비밀번호 필드 문구를 간결하게 정리했습니다.
- `포인트 조정 내역`은 `관리자 포인트 지급·차감 내역`으로 명확히 표시하고 용도를 설명합니다.
- 상품 검색 화면에 `검색 초기화` 버튼을 추가했습니다.
- 회원가입 비밀번호는 12자 이상, 영문자·숫자·특수문자를 각각 포함해야 하며 공백은 사용할 수 없습니다.
- 일반 사용자는 사용자 차단을 직접 수행하지 않고 신고만 할 수 있습니다. 전용 제재 권한이 있는 관리자만 신고를 검토한 뒤 계정 정지/활성화를 수행합니다.
- 헤더, 상품 카드, 인증, 지갑, 메시지, 신고 화면을 반응형 마켓 UI로 전면 개선했습니다.

## 기존 v12 보안 보강 요약

- 사용자명은 모델 저장 경로에서도 최종적으로 NFKC 정규화, 소문자화, `a-z0-9_` 4~30자 정책을 강제합니다.
- 메시지 상세 화면은 50개 초과 대화에서 기본으로 마지막 페이지를 보여주고, 전송 후에도 최신 메시지가 있는 마지막 페이지로 이동합니다.
- 대화 조사 권한이 있는 staff도 전체 대화를 볼 수 없고, open/reviewing 상태의 메시지 신고가 연결된 대화만 열람할 수 있습니다.
- 상품 이미지는 `ProductImage.public_id` 기반 보호 뷰로만 제공하고, Django 개발 URL에서도 직접 `/media/...` 상품 이미지 제공을 제거했습니다.
- 관리자 포인트 조정은 자기 지갑 조정을 서비스와 DB 제약조건 양쪽에서 차단하고, 관리자 현재 비밀번호 재확인을 요구합니다.
- 과거 송금 잔액 스냅샷의 `0` 기본값은 알 수 없는 값으로 `NULL` 보정하고, 신규 송금은 양쪽 잔액 스냅샷 일관성 제약조건을 적용합니다.
- `python manage.py verify_wallet_ledger` 명령으로 Wallet, Transfer, WalletAdjustment 원장과 최종 잔액을 검증할 수 있습니다.
- production 설정은 `REDIS_URL`을 필수로 요구해 다중 서버 rate limit이 프로세스 로컬 메모리에 머물지 않도록 했습니다.
- CI는 PostgreSQL 전체 테스트, SQLite 전체 테스트, Docker 이미지 빌드, Bandit, pip-audit, deploy check를 수행하도록 갱신했습니다.
- 기존 DB에 남아 있을 수 있는 레거시 기본 10,000P 지갑을 보정하는 데이터 마이그레이션을 추가했습니다. 송금 또는 관리자 포인트 조정 원장이 있는 사용자는 보정 대상에서 제외합니다.
- 관리자 포인트 조정에 `idempotency_key`, 단일 조정 한도, 지갑 잔액 상한, staff 및 `wallets.add_walletadjustment` 권한 검증을 적용했습니다.
- 상품/신고 admin의 직접 add 권한을 차단하고, 사용자 플로우 또는 검증된 admin action을 통해서만 생성/처리되도록 했습니다.
- 레거시 인증 세션에 `session_version`이 없으면 fail-closed로 로그아웃 처리합니다.
- 관리자 숨김 또는 삭제 상품의 기존 대화는 읽기만 허용하고 새 메시지는 차단합니다.
- 상품 이미지 파일 저장 후 DB 저장이 실패하는 경우 저장된 파일명을 추적해 orphan 파일을 정리합니다.
- 공개 상품 검색과 상품 수정 POST에 rate limit을 추가했습니다.
- 내 상품, 신고 내역, 지갑의 관리자 포인트 지급·차감 내역 화면을 추가했습니다.
- 대화 목록과 메시지 목록에 pagination을 적용했습니다.
- 운영 설정에서 `DJANGO_SECRET_KEY`뿐 아니라 `POSTGRES_PASSWORD`의 placeholder/짧은 값을 거부합니다.
- CI를 PostgreSQL 전체 테스트와 SQLite 전체 테스트로 분리했습니다.

운영 설정 점검 예시는 다음처럼 placeholder가 아닌 충분히 긴 값을 사용합니다.

```powershell
$env:DJANGO_SECRET_KEY = "local-" + [System.Guid]::NewGuid().ToString("N") + [System.Guid]::NewGuid().ToString("N")
$env:DB_ENGINE = "postgres"
$env:POSTGRES_PASSWORD = "local-" + [System.Guid]::NewGuid().ToString("N") + [System.Guid]::NewGuid().ToString("N")
$env:DJANGO_ALLOWED_HOSTS = "localhost,127.0.0.1,testserver"
$env:REDIS_URL = "redis://127.0.0.1:6379/0"
python manage.py check --deploy --settings=config.settings.production
```

Tiny Secure Market은 보안 중심으로 설계한 소규모 중고거래 플랫폼입니다. 사용자는 가입, 상품 등록/조회, 검색, 상품 기반 메시지, 사용자·상품·메시지 신고, 가상 포인트 송금을 사용할 수 있고, 관리자는 신고를 검토한 뒤 계정 정지·활성화, 상품 숨김, 신고·송금 내역 관리를 수행할 수 있습니다.

## 구현 범위

- 회원가입, 로그인, 로그아웃
- 상품 등록, 조회, 수정, 삭제 처리
- 상품 이미지 업로드 및 서버 측 이미지 검증
- 상품 검색, 카테고리 필터, 정렬, 페이지네이션
- 상품별 1:1 비실시간 메시지
- 사용자/상품/메시지 신고 및 관리자 검토 기반 계정 정지
- 관리자 사용자 정지, 해제 사유 기반 활성화, 상품 숨김, 신고 처리
- 내부 가상 포인트 송금
- 감사 로그, 기능 테스트, 보안 테스트

실제 현금 송금, 카드 결제, 외부 소셜 로그인, 실시간 WebSocket 채팅은 과제 범위와 보안 위험을 고려해 제외했습니다. 송금은 플랫폼 내부 포인트 이전으로만 구현합니다.

## 빠른 실행

권장 실행 경로는 Docker Compose입니다. 송금은 PostgreSQL의 행 잠금에 의존하므로 SQLite에서는 안전을 위해 명시적으로 거부됩니다.

```powershell
cd tiny-secure-market
Copy-Item .env.example .env
docker compose up --build
```

관리자 계정은 컨테이너 실행 후 별도 터미널에서 만듭니다.

```powershell
docker compose exec web python manage.py createsuperuser
```

브라우저에서 `http://127.0.0.1:8000`을 엽니다.

직접 실행하려면 로컬 PostgreSQL을 먼저 준비하고 `.env`의 `POSTGRES_HOST`를 맞춘 뒤 실행합니다.

```powershell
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

SQLite로 화면만 확인하려면 `.env`에서 `DB_ENGINE=sqlite`로 바꿀 수 있습니다. 이 경우 상품·메시지·신고 같은 기본 CRUD는 확인할 수 있지만 송금과 관리자 포인트 조정은 PostgreSQL 행 잠금이 없어 실행을 거부합니다.

시연용 사용자와 포인트가 필요하면 개발 환경에서 별도 명령으로 생성합니다. 일반 회원가입 사용자의 초기 잔액은 0P입니다.

```powershell
python manage.py seed_demo
```

기존 데모 계정까지 비밀번호와 잔액을 재설정하려면 개발 환경에서만 다음 옵션을 사용합니다. 이미 데모 포인트 지급 원장이 있는 계정도 현재 잔액과 50,000P의 차이를 보정 `WalletAdjustment`로 기록하므로 `verify_wallet_ledger` 결과와 일치합니다.

```powershell
python manage.py seed_demo --reset
```

## Docker 실행

이 Docker Compose 구성은 과제 시연 및 로컬 개발용이며 PostgreSQL 16을 함께 띄우고 `127.0.0.1:8000`에만 바인딩합니다. 실제 운영 배포용으로 사용하려면 `DEBUG=False`, 안전한 `DJANGO_SECRET_KEY`, HTTPS, 별도 WSGI 서버와 운영용 정적 파일 제공 구성이 필요합니다.

## 검증 명령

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

`check --deploy`는 실제 운영 배포 전 점검용입니다. 로컬 개발 설정에서는 `DEBUG=True`를 사용하지만, 운영 설정에서는 HTTPS 쿠키, HSTS, SSL redirect를 켭니다. HSTS includeSubDomains와 preload는 실제 도메인과 하위 도메인의 HTTPS 운영 여부를 검증한 뒤 단계적으로 켜야 하므로 의도적으로 비활성화하고 `security.W005`, `security.W021`을 문서화된 예외로 처리합니다.

## 보안 설계 요약

- 인증: Django 기본 세션 인증과 CSRF 보호를 사용하고, 일반 로그인과 `/admin/login/` 모두 실패 횟수를 제한합니다.
- 비밀번호: Argon2를 우선 해시로 사용하고 Django password validators를 적용합니다.
- 세션 폐기: 사용자 정지 시 `session_version`을 증가시켜 정지 전 세션이 복구 후에도 재사용되지 않도록 합니다.
- 권한: 상품 수정/삭제, 대화 조회, 메시지 전송, 신고 대상 접근은 서버에서 매번 검사합니다.
- 대화 조사: 단순 `is_staff`가 아니라 `messaging.view_conversation` 권한이 있는 staff만 타인 대화를 조회할 수 있고, 조사 열람은 감사 로그에 남깁니다.
- 정지 사용자: 정지 판매자의 상품은 공개 목록과 상세에서 숨기고, 정지 시 활성 상품은 관리자 숨김으로 전환하며, 정지 사용자가 포함된 기존 대화에는 새 메시지를 보낼 수 없습니다.
- 관리자 권한: UserAdmin 추가/변경은 슈퍼유저에게만 허용해 일반 staff의 권한 상승을 막습니다.
- 사용자 제재: 일반 사용자는 신고만 할 수 있으며, 전용 제재 권한이 있는 관리자만 진행 중 신고 근거와 정지 사유를 확인한 뒤 계정을 정지합니다. 활성 제재는 사용자당 1건만 허용하고 여러 신고 근거는 `SanctionEvidence`로 연결하며, 활성화는 해제 사유와 진행 중 신고 부재를 요구합니다.
- IDOR 대응: 외부 URL에는 순차 id 대신 `public_id` UUID를 사용합니다.
- 이미지 업로드: 업로드 파일의 확장자와 Content-Type을 신뢰하지 않고 Pillow로 실제 이미지를 검증한 뒤 재인코딩하며, 재인코딩 결과 크기도 다시 제한합니다.
- 업로드 남용 방어: 상품 이미지는 5장을 초과하면 디코딩 전에 거부하고, Django 요청 파일 개수 제한도 5로 설정합니다.
- SQL Injection 대응: 직접 SQL 문자열 조립 없이 Django ORM과 정렬 화이트리스트를 사용합니다.
- XSS 대응: Django template autoescape를 유지하고 사용자 입력에 `safe`를 사용하지 않습니다.
- 송금 무결성: `transaction.atomic()`과 `select_for_update()`로 사용자·지갑 행을 잠그고, idempotency key 재사용 내용까지 검증해 중복·변조 송금을 방지합니다. SQLite처럼 행 잠금이 없는 DB에서는 송금을 거부합니다.
- 포인트 조정: 일반 회원가입 잔액은 0P이며, 관리자 지급/차감은 `WalletAdjustment` 불변 원장과 감사 로그를 통해서만 수행합니다.
- 요청 제한: 로그인, 관리자 로그인, 회원가입, 상품 등록, 대화·메시지, 관리자 제재, 신고, 송금 POST 요청에는 Django cache 기반 rate limit을 적용합니다. production 설정은 공유 Redis cache가 없으면 시작하지 않습니다.
- 관리자 보호: 송금 원장, 지갑, 메시지, 대화, 신고, 제재 원장, 감사 로그와 상품 소유권/상태는 admin에서 직접 수정·삭제하지 못하도록 제한하고, 상태 변경은 감사 로그와 원장이 남는 전용 서비스/action으로 처리합니다. 상품 판매 상태와 관리자 노출 상태는 별도 필드로 분리했습니다.
- 브라우저 보안: 로그인 후 응답에는 `Cache-Control: no-store`를 적용하고, 일반 사용자 화면에는 엄격한 Content-Security-Policy를 적용합니다.
- 비밀정보: `.env`, `.env.*`는 Git과 Docker context에 올리지 않고 `.env.example`만 제공합니다. production 설정은 예시 placeholder `DJANGO_SECRET_KEY`, 짧거나 placeholder인 `POSTGRES_PASSWORD`, 누락된 `REDIS_URL`을 거부합니다.

## 문서

- `docs/requirements.md`: 요구사항 분석
- `docs/design.md`: 시스템 설계
- `docs/threat-model.md`: 위협 모델과 대응
- `docs/test-plan.md`: 테스트 계획
- `docs/security-review-log.md`: 개발 중 발견한 보안 약점과 수정 기록
- `docs/maintenance.md`: 유지보수 계획
- `docs/ai-usage.md`: AI 도구 활용 내역

## 참고 기준

- Django 공식 보안 문서: https://docs.djangoproject.com/en/5.2/topics/security/
- Django 업로드 파일 문서: https://docs.djangoproject.com/en/5.2/ref/files/uploads/
- Django 트랜잭션/행 잠금 문서: https://docs.djangoproject.com/en/5.2/ref/models/querysets/
- OWASP ASVS 5.0: https://owasp.org/www-project-application-security-verification-standard/
- OWASP Top 10 2025: https://owasp.org/Top10/2025/
- NIST SSDF: https://csrc.nist.gov/pubs/sp/800/218/final
