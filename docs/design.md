# System Design

## 기술 스택

- Python 3.13
- Django 5.2.16 LTS
- PostgreSQL 16
- Django Template
- Pillow
- Docker Compose
- Bandit, pip-audit, Django deploy check

## 앱 구조

```text
apps/accounts   회원가입, 사용자 상태, 세션 버전
apps/products   상품, 이미지, 검색, 판매/노출 상태 전이
apps/messaging  상품 기반 1:1 메시지
apps/moderation 신고, 관리자 제재
apps/wallets    지갑, 가상 포인트 송금, 포인트 조정 원장
apps/core       감사 로그, 공통 보안 유틸
```

## 주요 모델

- User: `public_id`, `status`, `session_version`
- Product: 판매자, 제목, 설명, 카테고리, 가격, 판매 상태 `status`, 관리자 노출 상태 `moderation_status`, `public_id`
- ProductImage: 상품 이미지, 보호용 `public_id`, 순서, SHA-256 해시
- Conversation: 상품, 구매자, 판매자, `public_id`
- Message: 대화, 발신자, 본문, `public_id`
- Report: 신고자, 신고 대상, 사유, 상태, 처리 결과 요약
- ReportAction: 신고 상태 전이, 내부 메모, 사용자 표시 결과
- UserSanction: 근거 신고와 연결된 사용자 정지·해제 이력
- SanctionEvidence: 하나의 사용자 제재에 연결된 여러 근거 신고
- ProductModerationAction: 근거 신고와 연결 가능한 상품 숨김·공개 이력
- Wallet: 사용자별 포인트 잔액
- Transfer: 송금자, 수신자, 금액, idempotency key, 송금 후 잔액 스냅샷
- WalletAdjustment: 지급/차감 대상, 금액, 사유, 처리 관리자, 조정 후 잔액
- AuditLog: 주요 상태 변경 기록

## 요청 처리 흐름

1. 인증 여부 확인
2. 정지 사용자 여부 확인
3. 객체 소유권 또는 참여자 권한 확인
4. CSRF 확인
5. Form 기반 입력값 검증
6. 서비스 계층에서 업무 규칙 실행
7. DB 제약조건과 트랜잭션으로 무결성 보장
8. 감사 로그 기록
9. autoescape된 HTML 응답

## 데이터 무결성 원칙

- 사용자의 id, 판매자 id, 메시지 발신자 id, 송금 발신자 id는 클라이언트 입력을 신뢰하지 않고 `request.user`에서 결정한다.
- 외부 URL에는 UUID `public_id`를 사용한다.
- 송금은 PostgreSQL 행 잠금이 있는 환경에서만 수행하고, 한 함수 안에서 사용자와 지갑 잠금, 상태 재검증, 잔액 검증, 잔액 변경, 송금 기록 생성을 처리한다.
- 상품 상태 변경은 판매 상태와 관리자 노출 상태를 분리하고 전용 서비스에서 `select_for_update()`로 잠근 뒤 처리한다.
- 주요 상태 변경과 감사 로그는 같은 DB 트랜잭션에 저장한다.
- 파일 업로드는 DB 롤백 시 고아 파일이 남지 않도록 저장된 파일명을 추적해 예외 발생 시 삭제한다.
- 접수된 신고는 처리자·처리 시각·공개 결과가 비어 있어야 하고, 검토 중 신고는 처리자만 있어야 하며, 종료된 신고는 처리자·처리 시각·비어 있지 않은 공개 결과가 있어야 한다.
- 신고 상태 이력은 `OPEN -> REVIEWING`, `OPEN -> REJECTED`, `REVIEWING -> RESOLVED`, `REVIEWING -> REJECTED`만 허용한다.
- 사용자 활성 제재는 사용자당 1건만 허용하고, 여러 신고 근거는 `SanctionEvidence`로 연결한다.
- 제재 해제는 해제 시각, 해제 관리자, 비어 있지 않은 해제 사유가 함께 있어야 하며 해제 시각은 정지 시각보다 빠를 수 없다.
- 최종 제출은 신규 PostgreSQL 데이터베이스 기준으로 검증하며, 레거시 개발 DB 자동 업그레이드는 별도 운영 마이그레이션 범위로 분리한다.

## v21 설계 보강

- Sanction ledger
  - `UserSanction`은 현재 제재 상태를 표현하고, `SanctionEvidence`는 해당 제재를 뒷받침한 여러 신고를 연결한다.
  - DB는 `one_active_sanction_per_user`, `unique_sanction_report_evidence`, `unique_report_sanction_evidence`로 중복 활성 제재와 중복 근거 연결을 차단한다.
  - 사용자 활성화는 전용 화면에서 활성 제재와 진행 중 신고를 보여주고 해제 사유를 입력받는다. 진행 중 신고가 남아 있으면 서비스가 활성화를 거부한다.
- Product moderation ledger
  - 상품 숨김/공개 원장에는 실제 상태 변경 여부와 변경 전후 `status`, `moderation_status`를 함께 저장한다.
  - 이미 숨김 상태인 상품을 새 신고 근거로 다시 처리해도 `state_changed=False` 원장을 남겨 신고와 관리자 판단의 연결을 보존한다.
  - 상품 재공개는 사유를 요구하고, source report 없이 진행 중 상품 신고가 있으면 거부한다.
- Report workflow
  - `ReportAction`은 삭제 보호 대상이며 DB에서도 허용된 상태 전이만 저장할 수 있다.
  - 메시지 신고는 기본 상품 숨김 action 대상에서 제외하고, 사용자 제재 등 메시지 위반에 맞는 조치로 분리한다.
  - 위험한 신고 admin action은 한 번에 한 건만 처리해 선택 실수로 여러 사용자나 상품이 동시에 제재되는 일을 줄인다.
- Restricted review and UI
  - 제한 상품 조사는 `products.review_restricted_product` 권한으로 분리하고, 슈퍼유저 열람도 감사 로그에 남긴다.
  - 사용자의 신고 내역은 접수, 상태 전이, 상품 조치, 사용자 제재와 해제를 공개 가능한 타임라인으로 보여준다.
  - 상단 내비게이션은 URL 이름을 `active_section`으로 매핑해 상세·수정·송금·신고 하위 화면에서도 현재 영역이 일관되게 표시된다.
- Operations
  - Docker 런타임에서는 appuser가 코드·템플릿·설정 파일을 수정할 수 없고, media/staticfiles 경로만 쓰기 가능하다.
  - PostgreSQL 잠금 쿼리는 nullable join이 포함된 queryset에 직접 `FOR UPDATE`를 붙이지 않고, 후보 ID 조회 후 대상 행만 잠근다.

## v20 설계 보강

- Moderation ledger
  - 사용자 정지는 `UserSanction`에 근거 신고, 관리자, 정지 사유, 정지 시각을 저장한다.
  - 사용자 활성화는 열려 있는 제재 이력에 해제 시각, 해제 관리자, 해제 사유를 기록한다.
  - 상품 숨김/공개는 `ProductModerationAction`에 상품, 선택적 근거 신고, 관리자, 사유를 저장한다.
- Report admin workflow
  - `ReportAdmin`은 단순 상태 변경 action과 별도로 `처리완료 + 대상 상품 숨김`, `처리완료 + 대상 계정 정지` action을 제공한다.
  - 신고 기반 상품 숨김은 `OPEN -> REVIEWING -> RESOLVED`, `ProductModerationAction`, `AuditLog`를 같은 트랜잭션에 기록한다.
  - 신고 기반 계정 정지는 기존 전용 제재 서비스로 연결해 `ReportAction`, `UserSanction`, 관련 상품 숨김 이력을 함께 남긴다.
- Database invariants
  - `Report`의 처리 필드 일관성과 `ReportAction`의 동일 상태 전이는 DB constraint로 차단한다.
  - 상품 목록 정렬은 보조 key를 포함해 pagination 중복·누락 가능성을 줄인다.
  - `DB_ENGINE` 오타는 시작 단계에서 `ImproperlyConfigured`로 실패한다.
- Reporting and messaging boundaries
  - 일반 메시지 신고는 실제 대화 참여자만 생성할 수 있다.
  - 신고 조사 권한으로 타인 대화를 열람하는 staff는 일반 신고 생성 경로와 분리한다.
  - 정지 사용자 신고는 공개 상태 또는 과거 관계가 있는 경우에만 허용한다.
- Rate limit and error handling
  - 로그인 실패 제한은 `IP+사용자명`, `IP 전체`, `계정 전체` 세 축으로 적용한다.
  - 메시지 상품 검색은 별도 rate limit을 사용한다.
  - 권한 실패는 평문 응답 대신 전용 403 템플릿 또는 기존 폼의 non-field error로 노출한다.

## v19 설계 보강

- Restricted product review
  - 상품 상세는 공개 이용과 관리자 제한 상품 조사를 구분한다.
  - 제한 상품 조사 모드에서는 구매, 대화 시작, 일반 신고 action을 숨기고 조사 배너만 표시한다.
  - 관리자 계정 정지 버튼은 실제 제재 서비스와 동일한 `can_moderate_users()` 권한 조합을 사용한다.
- Product admin action
  - 상품 숨김/공개 action은 Django Admin의 custom action permission인 `moderate`를 사용한다.
  - `products.moderate_product` 권한이 있으면 `products.change_product` 없이도 readonly ProductAdmin에서 숨김/공개 action을 수행할 수 있다.
- Conversation review
  - 타인 대화 조사는 신고와 연결된 업무이므로 `messaging.view_conversation`과 `moderation.view_report`를 함께 요구한다.
- Wallet admin
  - 포인트 조정 form validation은 DB 상태를 변경하지 않는다.
  - 실제 지갑 변경, `WalletAdjustment`, `AuditLog` 생성은 admin 저장 단계에서 한 번만 실행한다.
- Evidence
  - v19 당시 v17/v18 증거는 archive로 이동하고, v19 제출 증거는 v19 파일을 루트에 두었다.

## v18 설계 보강

- User sanction
  - 사용자 제재는 `accounts.suspend_user`, `products.moderate_product`, `moderation.view_report`, `moderation.change_report` 권한을 모두 가진 staff만 수행한다.
  - 제재 대상 검사는 GET 화면, POST 서비스, 공개 프로필 버튼 표시에서 같은 `can_sanction_target()` 정책을 사용한다.
  - 비슈퍼유저 staff는 다른 staff 계정의 제재 화면을 열 수 없고, 신고 카드가 렌더링되기 전에 404로 차단된다.
  - Django UserAdmin의 일괄 정지 action은 근거 신고 자동 선택을 유발하므로 제거하고, 사용자 정지는 전용 제재 화면으로만 수행한다.
- Product admin
  - `products.moderate_product` 권한을 가진 비슈퍼유저 Product Admin은 활성 판매자의 숨김 상품을 검토하고 공개 action으로 되돌릴 수 있다.
  - 비슈퍼유저가 숨김 상품 상세를 Django Admin에서 열람하면 `admin.product_restricted_view` 감사 로그를 남긴다.
- Evidence
  - 이전 v15 증거는 `docs/evidence/archive/v15/`로 분리하고, 최신 제출 증거는 버전 suffix가 붙은 파일을 기준으로 안내한다.

## v17 설계 보강

- Evidence
  - v17 검증은 `docs/evidence/*-v17.txt` 원본 로그로 관리한다. 현재 로컬 작업 디렉터리는 Git HEAD가 없어 증거 파일에 `NO_GIT_HEAD_UNCOMMITTED_WORKSPACE`를 기록하며, GitHub 제출 커밋 이후 SHA를 보강할 수 있다.
- Moderation
  - 계정 정지 근거 신고는 카드형 선택 UI로 제공해 신고 유형, 대상, 신고자, 상세 일부, 상태, 접수 시각을 함께 확인한다.
  - 사기·괴롭힘·기타 신고는 상세 내용을 20자 이상 요구한다.
  - 일반 신고 접수 후에는 상품 목록이 아니라 신고 내역으로 이동해 처리 상태 확인 흐름을 유지한다.
- Messaging
  - 새 대화 상품 선택은 검색어와 12개 단위 pagination을 사용해 전체 상품 렌더링을 피한다.
  - 기존 대화가 있는 상품은 UI에서 기존 대화 계속하기 상태로 표시한다.
  - 관리자 조사 감사 로그는 비참여 staff가 신고 조사 권한으로 열람할 때만 남긴다.
- Admin and product state
  - 비슈퍼유저 Product Admin은 공개·판매중·활성 판매자 상품만 조회한다.
  - 판매 완료는 확인 화면을 거친 뒤 POST로 상태를 변경한다.
- UX and operations
  - 400/403/404/429/500 오류 템플릿을 제공하고, rate limit 응답은 HTML 오류 화면과 Retry-After header를 함께 반환한다.
  - 관리자 포인트 조정 서비스 오류는 같은 admin form에 non-field error로 표시해 입력값을 유지한다.

## v16 설계 보강

- Report and sanction
  - 관리자 계정 정지 화면은 대상 사용자와 연결된 진행 중 신고 중 1건을 `source_report`로 선택하게 한다.
  - 계정 정지 서비스는 선택된 신고 1건만 잠그고 처리하며, 같은 사용자에 대한 다른 진행 중 신고는 별도 검토를 위해 유지한다.
  - 선택된 신고가 `OPEN`이면 `REVIEWING` 액션을 먼저 남긴 뒤 `RESOLVED`로 종료해 신고 상태 전이 정책과 제재 처리가 일치하게 한다.
  - 일반 신고 처리 완료 기본 공개 문구는 실제 제재가 없었다는 점을 명확히 표현하고, 계정 정지처럼 실제 제재가 있는 흐름은 별도 사용자 표시 결과를 사용한다.
- Product search and images
  - 검색 폼은 태블릿 폭에서 한 줄 압축 대신 단일 열로 접히는 grid 레이아웃을 사용한다.
  - 활성 필터 칩은 개별 제거 링크로 제공하고, 검색 결과 없음 패널은 상품 grid 전체 폭을 차지한다.
  - 상품 이미지 보호 뷰는 `GET/HEAD`만 허용한다.
- Wallet admin
  - 관리자 포인트 조정 저장 직전 서비스 검증 실패는 관리자 화면 오류 메시지로 반환해 500 노출을 방지한다.

## v15 설계 보강

- Message
  - `messaging.view_conversation` 권한이 있는 staff의 목록 화면은 개인 대화와 신고 조사 대화를 별도 쿼리와 페이지네이션으로 분리한다.
  - 신고 조사 대화는 open/reviewing 메시지 신고가 연결된 대화만 포함하고, UI에서 관리자 조사 모드와 메시지 전송 불가 상태를 분명히 표시한다.
- Report and sanction
  - 사용자 정지 서비스는 진행 중 신고를 `select_for_update()`로 잠그고, 정지 감사 로그 metadata에 `source_report_ids`를 기록한다.
  - 계정 정지가 성공하면 같은 트랜잭션 안에서 근거 신고를 `RESOLVED`로 전환하고 `ReportAction`, `resolution_summary`, `admin.report_resolved_by_user_suspend` 감사 로그를 생성한다.
  - 일반 관리자 신고 처리도 내부 메모 또는 사용자 표시 결과 없이는 종료할 수 없고, 표시 결과가 비어 있으면 신고 대상 유형별 기본 공개 결과를 생성한다.
- Profile and report list
  - 공개 프로필의 제재/활성화 버튼은 서버에서 계산한 `can_activate_profile`, `can_suspend_profile`만 사용한다. 자기 자신, superuser, non-superuser가 보는 staff 대상에는 제재 버튼을 표시하지 않는다.
  - 정지된 사용자 프로필을 staff가 열람하면 `admin.restricted_user_profile_view` 감사 로그를 남긴다.
  - 사용자의 신고 내역은 현재 접근 가능한 사용자에게만 공개 프로필 링크를 제공하고, 제한된 사용자는 신고 당시 snapshot username을 우선 표시한다.
- Product search and images
  - 검색 화면은 결과 수, 활성 필터 칩, 조건부 초기화 버튼, 검색 결과 없음 CTA를 제공한다.
  - 공개 상품 이미지는 공개 가시성 확인 후 대화 참여 여부 조회를 생략하고 `Cache-Control: private, max-age=300`을 적용한다.
  - 숨김 상품, 삭제 상품, 증거 보존 목적의 비공개 이미지 응답은 `no-store`를 유지한다.
- Wallet demo data
  - `seed_demo --reset`은 직접 잔액만 덮어쓰지 않고 현재 데모 잔액과 기준 50,000P의 차이를 보정 `WalletAdjustment`로 기록한다.
- Accessibility and trust copy
  - skip link, `:focus-visible`, `prefers-reduced-motion`, 이미지 lazy loading을 적용한다.
  - 실제 인증·에스크로 기능이 없는 상태에서 “인증 사용자”, “안전한 송금”처럼 과도한 신뢰를 줄 수 있는 표현은 사용하지 않는다.

## v14 설계 보강

- User moderation
  - 일반 사용자의 직접 사용자 차단 모델과 런타임 로직을 제거하고, legacy 차단 URL은 404로 fail-closed 처리한다.
  - 사용자 정지는 `accounts.suspend_user`와 `products.moderate_product` 권한을 모두 가진 staff가 진행 중 신고를 근거로 할 때만 수행한다.
  - 사용자 활성화는 `accounts.activate_user` 권한으로 분리하고, 일반 staff가 다른 staff 계정을 정지/활성화하지 못하도록 서비스 계층에서 검사한다.
  - v14 당시 Django UserAdmin은 사용자 활성화 action만 제공하고, 사용자 정지는 근거 신고를 명시 선택하는 전용 제재 화면으로 수행했다. v21 이후에는 일괄 활성화도 제거하고 해제 사유 입력 전용 화면으로만 활성화한다.
- Report
  - 신고 종료 시 내부 메모 또는 사용자 표시 결과를 필수로 요구한다.
  - 사용자가 본인 신고 내역에서 처리 결과 요약을 확인할 수 있도록 `resolution_summary`를 저장한다.
- Admin
  - Conversation, Message, ProductImage admin은 슈퍼유저 조회 전용으로 제한한다.
  - 상품 숨김/공개 action은 `products.moderate_product` 권한을 확인하는 서비스만 통과한다.
- Wallet
  - 송금 form은 사용자를 UUID로 선택하지만, 서비스는 수신자 PK를 기준으로 잠그고 처리해 username 변경에 따른 오송금을 방지한다.
  - `seed_demo` 포인트는 직접 잔액 수정이 아니라 `WalletAdjustment` 원장과 감사 로그로 생성한다.
- ProductImage
  - 기존 이미지 수와 신규 업로드 수의 합이 제한을 초과하면 이미지 파싱 전에 거부한다.

## v12 설계 보강

- User
  - 모델 저장, 일반 생성, superuser 생성, 회원가입 form에서 동일한 정규화/검증 함수를 사용한다.
- Message
  - 대화 상세는 `created_at`, `id` 오름차순으로 페이지를 구성하되 기본 페이지를 마지막 페이지로 둔다.
  - 메시지 전송 가능 여부와 실제 전송 서비스는 같은 denial 함수를 사용한다.
  - staff 조사 열람은 open/reviewing 메시지 신고가 있는 대화에 한정한다.
- ProductImage
  - 외부 템플릿은 media 파일 경로 대신 `ProductImage.public_id` 보호 URL을 사용한다.
  - 보호 뷰는 상품 가시성, 소유자, 상품 조사 권한을 검사한 뒤 파일을 반환한다.
- Wallet
  - Transfer 잔액 스냅샷은 신규 데이터에서는 양쪽 모두 기록하고, 레거시 unknown은 양쪽 모두 `NULL`로만 표현한다.
  - WalletAdjustment는 자기 조정을 DB constraint와 서비스에서 모두 차단한다.
  - 원장 사후 점검은 `verify_wallet_ledger` management command로 수행한다.
- Report
  - 상태 전환은 `ReportAction`에 from/to/note/actor를 남긴다.

## v11 설계 보강

- Wallet
  - 모든 지갑 잔액은 `MAX_WALLET_BALANCE` 이하로 제한한다.
  - 레거시 기본 10,000P는 송금 또는 관리자 조정 원장이 없는 경우에만 데이터 마이그레이션으로 0P 보정한다.
- WalletAdjustment
  - 관리자 포인트 조정은 actor별 `idempotency_key` unique 제약을 가진다.
  - 같은 actor와 같은 key의 재시도는 사용자, 유형, 금액, 사유가 모두 같을 때만 기존 결과를 반환한다.
  - actor 사용자 행을 `select_for_update()`로 잠가 같은 관리자의 동시 조정 요청을 직렬화한다.
  - 조정 actor는 인증됨, 활성 상태, staff, `wallets.add_walletadjustment` 권한을 모두 만족해야 한다.
- Message
  - 상품이 관리자 숨김 또는 삭제 상태가 되면 기존 Conversation은 증거 보존을 위해 조회는 허용하지만 새 Message 생성은 거부한다.
- Product Image
  - 정규화된 이미지 파일을 먼저 storage에 저장하고 저장명을 즉시 추적한 뒤 DB 행을 만든다.
  - 이후 DB 저장 또는 감사 로그가 실패하면 추적된 storage 파일을 삭제한다.
- User Session
  - 인증 세션에 `session_version`이 없거나 DB 값과 다르면 fail-closed로 로그아웃한다.
- User Screens
  - 내 상품, 신고 내역, 송금 내역, 관리자 포인트 지급·차감 내역을 로그인 사용자 전용 화면으로 제공한다.
  - 일반 사용자의 직접 사용자 차단 UI와 POST 경로는 허용하지 않고, 관리자 권한이 있는 계정만 신고 검토 후 계정 상태를 정지 또는 활성화한다.
  - 메시지 시작 화면은 상품 선택 카드 안에 판매자 프로필 정보를 함께 표시한다.
  - 목록성 화면은 본인 데이터만 query 단계에서 필터링하고 pagination을 적용한다.
