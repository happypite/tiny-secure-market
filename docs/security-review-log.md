# Security Review Log

## Issue 1: 송금을 실제 금융 송금으로 해석할 위험

- 위험도: High
- 원인: 요구사항의 "송금"을 실제 결제/계좌 이체로 구현하면 금융정보와 외부 결제 연동이 필요함
- 수정: 내부 가상 포인트 송금으로 범위 제한
- 재검증: README와 requirements 문서에 명시
- 남은 한계: 실제 결제 서비스로 확장하려면 별도 인증, 정산, 환불, 규제 검토 필요

## Issue 2: 관리자에게 송금 원장 수정 권한을 줄 위험

- 위험도: High
- 원인: "관리자가 모든 요소 관리"를 원장 수정으로 해석할 수 있음
- 수정: Wallet과 Transfer admin을 읽기 전용으로 구성하고 add/change/delete 권한을 차단
- 재검증: admin 클래스의 add/change/delete 권한 제한 테스트
- 남은 한계: 운영 DB 직접 접근 권한은 별도 통제가 필요

## Issue 3: 이미지 Content-Type 신뢰 위험

- 위험도: High
- 원인: 업로드 요청의 Content-Type은 사용자가 조작 가능
- 수정: Pillow로 실제 이미지 파싱, 위험 확장자 거부, 총 픽셀 수 제한, 재인코딩
- 재검증: 가짜 JPEG, SVG, 과도한 픽셀 수 이미지 업로드 거부 테스트
- 남은 한계: 운영 환경에서는 프록시 단의 요청 크기 제한과 바이러스 스캔을 추가하는 것이 좋음

## Issue 4: 상품 정렬값 SQL 조작 가능성

- 위험도: Medium
- 원인: 사용자가 전달한 정렬 파라미터를 그대로 ORM order_by에 넣을 경우 예외 또는 조작 위험
- 수정: `SORTS` 화이트리스트 매핑 사용
- 재검증: 악성 정렬값 테스트
- 남은 한계: 검색 기능이 커질 경우 전문 검색 엔진 설정 검토 필요

## Issue 5: 새로고침 중복 송금

- 위험도: High
- 원인: 동일 POST가 반복되거나 동시에 들어올 경우 잔액이 중복 차감될 수 있음
- 수정: 송금자·수신자 지갑을 잠근 뒤 idempotency key를 재확인하고, 같은 key의 수신자/금액이 다르면 거부
- 재검증: 같은 key 순차 재전송, 같은 key 다른 수신자, 같은 key 다른 금액, PostgreSQL 전용 동시 요청 테스트 추가
- 남은 한계: 분산 환경에서는 키 만료 정책과 요청 추적 저장소 개선 필요

## Issue 6: 운영 SECRET_KEY 검증 경고

- 위험도: Medium
- 원인: 운영 설정 점검 시 실제 `DJANGO_SECRET_KEY`가 없으면 Django deploy check가 약한 키 경고를 표시함
- 수정: 운영 실행에는 `DJANGO_SECRET_KEY` 환경변수를 강제하고, 로컬 개발 기본값은 매 실행 임시 생성으로 변경
- 재검증: `python manage.py check --deploy --settings=config.settings.production` 경고 0건 확인
- 남은 한계: 실제 배포 시 키 회전 절차와 비밀정보 저장소가 필요

## Issue 7: README의 .env 복사 안내와 실제 설정 불일치

- 위험도: Low
- 원인: `.env` 파일을 복사하라고 안내했지만 설정에서 직접 읽지 않으면 사용자가 환경값이 적용되지 않았다고 오해할 수 있음
- 수정: 의존성 없는 `.env` 로더를 추가하고 로컬 기본 DB를 SQLite로 명시
- 재검증: 테스트, deploy check, Bandit 통과
- 남은 한계: 운영에서는 파일 기반 `.env`보다 배포 환경의 secret manager 사용 권장

## Issue 8: 판매자가 관리자 숨김 상태를 되돌릴 위험

- 위험도: High
- 원인: 상품 수정 폼에 상태 필드가 열려 있으면 판매자가 `hidden` 상품을 다시 `active`로 바꿀 수 있음
- 수정: 판매자 상품 수정 폼에서 상태 필드를 제외하고, 상태 변경은 관리자 admin 기능으로 제한
- 재검증: 숨김 상품 수정 POST에 `status=active`를 넣어도 상태가 `hidden`으로 유지되는 테스트 추가
- 남은 한계: 관리자 action 수행 시 감사 로그를 더 촘촘히 남기는 개선 가능

## Issue 9: 신규 계정을 통한 포인트 무제한 발행

- 위험도: High
- 원인: 회원가입과 지갑 재생성 경로에서 기본 잔액 10,000P가 부여됨
- 수정: 일반 사용자 지갑 기본 잔액을 0P로 변경하고 시연용 포인트는 `seed_demo` 명령으로 분리
- 재검증: 사용자 생성 시 지갑 잔액 0P 테스트, 기존 송금 테스트 잔액 기준 수정
- 남은 한계: 실제 서비스에서는 이메일 인증과 이상 거래 탐지가 필요

## Issue 10: 정지 계정의 로그인 유지 위험

- 위험도: High
- 원인: 커스텀 `status`와 Django 인증의 `is_active`가 분리되어 정지 상태가 인증 차단으로 이어지지 않을 수 있음
- 수정: 사용자 저장 시 `SUSPENDED`는 `is_active=False`, `ACTIVE`는 `is_active=True`로 동기화하고 관리자 정지/복구 액션 추가
- 재검증: 정지 사용자의 로그인 거부 테스트
- 남은 한계: 이미 열린 세션의 즉시 강제 로그아웃은 운영 정책에 따라 별도 세션 무효화가 필요

## Issue 11: GET 요청으로 대화가 생성되는 문제

- 위험도: High
- 원인: 상품 상세의 대화 시작 링크가 GET 요청만으로 Conversation을 만들 수 있음
- 수정: 대화 시작을 POST 전용으로 변경하고 템플릿에 CSRF 토큰을 포함한 form 사용
- 재검증: GET 대화 생성 405, CSRF 없는 POST 403 테스트
- 재검증 보강: 메시지 전송에는 Django cache 기반 rate limit 적용

## Issue 12: 외부 next URL을 통한 Open Redirect

- 위험도: Medium
- 원인: 차단/차단 해제 후 이동 경로로 사용자가 보낸 `next` 값을 그대로 redirect할 수 있음
- 수정: `url_has_allowed_host_and_scheme`으로 현재 host의 내부 URL만 허용
- 재검증: 외부 `next=https://evil.example` 요청이 상품 목록으로 이동하는 테스트
- 남은 한계: 다른 기능에 `next` 파라미터가 추가될 때 동일 정책 적용 필요

## Issue 13: 관리자·staff 권한 과다

- 위험도: High
- 원인: staff가 타인의 대화를 조회할 수 있을 뿐 아니라 메시지까지 보낼 수 있고, 일부 원장성 데이터를 삭제할 수 있음
- 수정: staff는 신고 조사 목적의 조회만 가능하고 메시지 전송은 구매자/판매자만 가능하도록 분리, Wallet/Transfer/AuditLog/Message/Conversation 삭제 차단
- 재검증: staff 메시지 전송 거부, admin delete permission 거부 테스트
- 남은 한계: 관리자 상세 화면에서 필드별 변경 권한을 더 세분화할 수 있음

## Issue 14: 중복 신고 View에서 HTTP 500이 발생할 위험

- 위험도: High
- 원인: `ReportForm`이 `ModelForm`이라 URL에서 대상 객체가 붙기 전에 모델 `clean()`이 실행되고, 중복 신고 제약 위반도 View에서 안전하게 처리되지 않을 수 있음
- 수정: 신고 폼을 사유와 상세만 검증하는 일반 Form으로 변경하고, View에서 target을 붙인 뒤 `full_clean()`과 `save()`를 하나의 atomic 블록에서 처리
- 재검증: 같은 상품을 View로 두 번 신고해도 500이 아니라 폼 오류가 표시되고 Report가 1건만 남는 테스트 추가
- 재검증 보강: 신고 POST에는 Django cache 기반 rate limit 적용

## Issue 15: 상품 수정 중 이미지 오류가 나도 본문만 저장되는 부분 저장 문제

- 위험도: High
- 원인: 상품 수정 View가 `form.save()`로 제목·가격을 먼저 저장한 뒤 이미지 검증과 추가를 수행함
- 수정: `update_product_with_images()` 서비스에서 이미지 검증과 상품 본문 저장, 이미지 추가를 하나의 트랜잭션으로 처리
- 재검증: 제목 변경과 이미지 6장 업로드를 함께 요청하면 응답은 오류가 되고 기존 제목·이미지·감사 로그가 유지되는 테스트 추가
- 추가 보완: 이후 서비스에서 저장된 파일명을 추적해 예외 발생 시 orphan 파일을 삭제하도록 개선

## Issue 16: 신고 증거가 원본 삭제와 함께 사라질 위험

- 위험도: High
- 원인: Report 대상 FK가 `CASCADE`라 원본 사용자·상품·메시지가 물리 삭제되면 신고 기록과 스냅샷도 삭제될 수 있음
- 수정: Report의 reporter/target FK를 `PROTECT`로 변경하고 Report admin delete 권한을 차단
- 재검증: 신고된 상품의 물리 삭제 시 `ProtectedError`가 발생하고 Report가 유지되는 테스트 추가
- 남은 한계: 운영에서는 소프트 삭제와 보존 기간 정책을 더 명확히 해야 함

## Issue 17: 관리자 상품 직접 변경으로 소유권과 상태 무결성이 깨질 위험

- 위험도: High
- 원인: Product admin에서 `seller`와 `status`를 직접 변경할 수 있고, bulk `queryset.update()`는 감사 로그와 `updated_at`을 우회함
- 수정: `seller`와 `status`를 읽기 전용으로 바꾸고, 상품 숨김/공개는 감사 로그가 남는 admin action으로 제한. 공개 action은 HIDDEN 상품만 ACTIVE로 되돌림
- 재검증: Product/ProductImage admin delete 권한 차단 테스트 추가
- 남은 한계: 관리자 action 사유 입력은 별도 Form 개선 가능

## Issue 18: User `status`와 `is_active` 동기화가 `update_fields`에서 깨질 위험

- 위험도: High
- 원인: `save(update_fields=["status"])`처럼 저장하면 Python 객체의 `is_active`는 바뀌어도 DB 업데이트 대상에서 빠질 수 있음
- 수정: User.save에서 `is_active`를 항상 status 기준으로 계산하고, `update_fields`에 자동 포함. DB CheckConstraint로 status/is_active 조합도 강제
- 재검증: `save(update_fields=["status"])` 후 DB의 `is_active=False` 확인 테스트
- 남은 한계: 기존 로그인 세션 즉시 폐기는 별도 세션 무효화 정책 필요

## Issue 19: 이미지 순서값 충돌

- 위험도: Medium
- 원인: 새 이미지 순서를 `images.count()` 기준으로 계산하면 중간 이미지 삭제 후 기존 order와 충돌할 수 있음
- 수정: 기존 이미지의 `Max("order") + 1`을 사용해 다음 순서를 계산하고 ProductImage 관리자 삭제도 차단
- 재검증: order=4만 있는 상태에서 새 이미지를 추가하면 order=5로 저장되는 테스트 추가
- 남은 한계: 사용자용 이미지 개별 삭제 UI를 만들 경우 순서 재정렬 정책 필요

## Issue 20: 서로 다른 멱등 키를 사용한 동시 초과 송금 검증 부족

- 위험도: High
- 원인: 같은 idempotency key 동시 요청만 검증하면 서로 다른 key로 동시에 잔액을 초과하는 이중 지출 방어를 증명하지 못함
- 수정: PostgreSQL 전용 TransactionTestCase에 7,000P 송금 2건 동시 요청 테스트 추가
- 재검증: 한 건만 성공, 한 건은 잔액 부족, 총 Transfer 1건, 송금자 3,000P, 수신자 7,000P 확인
- 남은 한계: 로컬 SQLite에서는 행 잠금 검증이 불가능하므로 CI PostgreSQL 결과를 보고서에 첨부해야 함

## Issue 21: `seed_demo` 운영 오용 위험

- 위험도: Medium
- 원인: 데모 명령을 운영 DB에서 실행하면 demo 계정과 잔액이 만들어질 수 있고, 재실행 시 출력 비밀번호와 실제 계정 비밀번호가 다를 수 있음
- 수정: `settings.DEBUG`가 아닐 때 실행을 거부하고, 기존 데모 계정 재설정은 `--reset` 옵션이 있을 때만 수행
- 재검증: Bandit 고정 비밀번호 경고 0건, 명령 동작 정책 README 반영
- 남은 한계: 실제 운영 배포에서는 management command 실행 권한 통제가 필요

## Issue 22: 차단 정책이 상품 탐색에 양방향으로 적용되지 않음

- 위험도: Medium
- 원인: 송금과 신규 메시지는 양방향 차단 관계를 확인했지만, 상품 목록은 현재 사용자가 차단한 판매자만 제외했고 상품 상세 직접 접근은 차단 상태를 확인하지 않았음
- 수정: `blocked_user_ids_for()` 공통 헬퍼를 추가하고 상품 목록 필터링에 적용. 상품 상세는 어느 한쪽이 차단한 관계이면 404로 응답하도록 변경
- 재검증: 내가 차단한 판매자, 나를 차단한 판매자, 직접 상품 상세 접근을 모두 테스트
- 한계: 기존 대화 조회는 증거 보존과 분쟁 확인을 위해 유지하되, 새 메시지 전송은 계속 차단

## Issue 23: 인증 후 민감 응답이 브라우저 캐시에 남을 위험

- 위험도: Medium
- 원인: 지갑, 프로필, 대화 등 로그인 후 응답에 명시적인 `no-store` 캐시 정책이 없으면 공유 기기나 프록시 캐시에 민감 정보가 남을 수 있음
- 수정: 인증된 사용자 응답에 `Cache-Control: private, no-cache, no-store, must-revalidate`, `Pragma: no-cache`, `Expires: 0`을 적용하는 공통 미들웨어 추가
- 재검증: 로그인 후 프로필 페이지 응답 헤더에 `no-store`, `private`, `Pragma`, `Expires`가 포함되는지 테스트
- 한계: 정적 파일은 캐시 효율을 위해 제외하며, 운영 환경에서는 프록시/CDN 캐시 정책도 별도로 확인해야 함

## Issue 24: `is_staff`만으로 모든 대화를 열람할 수 있는 과다 권한

- 위험도: High
- 원인: `is_staff=True`이면 별도 모델 권한 없이 모든 사용자 대화 목록과 상세를 볼 수 있었음
- 수정: 대화 조사 권한을 `messaging.view_conversation`으로 분리하고, 참여자가 아닌 staff는 해당 권한이 있을 때만 조회 가능하게 변경. 조사 열람 시 `admin.conversation_view` 감사 로그 기록
- 재검증: 권한 없는 staff의 대화 상세 404, 권한 있는 staff의 조회 성공 및 감사 로그 생성 테스트 추가
- 한계: 운영에서는 조사 사유 입력, 권한 그룹 분리, 주기적 권한 검토가 필요

## Issue 25: 정지 판매자의 활성 상품이 계속 공개되는 상태 불일치

- 위험도: High
- 원인: 상품 목록과 상세가 상품 `status=ACTIVE`만 확인하고 판매자 계정의 `status/is_active`를 확인하지 않았음
- 수정: 공개 목록은 정상 판매자의 ACTIVE 상품만 노출하고, 상세도 정지 판매자 상품을 숨김. `products.view_product` 권한이 있는 조사자는 조회 가능
- 재검증: 정지 판매자 상품이 목록과 상세에서 숨겨지고, 권한 있는 staff만 조회할 수 있는 테스트 추가
- 추가 보완: 이후 정지 action에서 활성 상품을 `moderation_status=HIDDEN`으로 자동 전환하도록 개선

## Issue 26: 판매자 차단 직후 차단된 상품 상세로 돌아가 404가 되는 흐름

- 위험도: Medium
- 원인: 상품 상세의 차단 폼이 `next`로 현재 상세 URL을 보내고, 차단 직후 상세 접근 정책이 404를 반환함
- 수정: 차단 완료 후 항상 상품 목록으로 이동하도록 변경
- 재검증: 차단 요청에 상품 상세 `next`가 포함되어도 상품 목록으로 redirect되는 테스트 추가
- 한계: 별도 차단 목록 UI는 추후 개선 가능

## Issue 27: 상품 생성과 이미지 생성이 하나의 트랜잭션으로 묶이지 않음

- 위험도: High
- 원인: 상품 생성 View가 Product 저장 후 ProductImage를 순차 생성해 중간 DB 오류 시 부분 저장이 남을 수 있었음
- 수정: `create_product_with_images()` 서비스로 이동하고 Product와 ProductImage 생성을 하나의 `transaction.atomic()`으로 처리
- 재검증: 두 번째 이미지 저장 실패 시 상품과 첫 이미지가 모두 롤백되는 테스트 추가
- 추가 보완: 이후 파일 저장명 추적과 예외 시 삭제로 orphan 파일을 정리하도록 개선

## Issue 28: 로그인·상태 변경 요청 남용 방어 부족

- 위험도: High
- 원인: 로그인, 회원가입, 상품 등록, 메시지, 대화 시작, 차단, 신고, 송금에 요청 빈도 제한이 없었음
- 수정: Django cache 기반 rate limit 유틸을 추가하고 주요 POST 기능에 제한 적용. 로그인은 IP+사용자명 조합으로 제한
- 재검증: 로그인 실패 6회째 429 응답 테스트 추가
- 한계: 운영 다중 서버 환경에서는 Redis 같은 공유 cache를 사용해야 함

## Issue 29: 송금 전 재인증 부재

- 위험도: High
- 원인: 로그인 세션만 있으면 현재 비밀번호 확인 없이 송금할 수 있었음
- 수정: TransferForm에 현재 비밀번호 필드를 추가하고, 송금 서비스 호출 전에 `check_password()`로 재확인
- 재검증: 현재 비밀번호 불일치 시 송금이 생성되지 않고 잔액이 유지되는 테스트와 비밀번호 일치 시 송금 성공 테스트 추가
- 한계: 더 강한 방식으로는 확인 화면을 둔 2단계 송금 흐름을 적용할 수 있음

## Issue 30: 운영 보안 기본값과 문서 정합성 보강

- 위험도: Medium
- 원인: `.env.*` 파일 제외 누락, 일반 화면 CSP 부재, 세션 유지 시간 미명시, 관리자 감사 로그 IP 해시 누락, 사용하지 않는 송금 취소 상태값 등 작은 불일치가 남아 있었음
- 수정: `.env.*` 제외, 일반 사용자 화면 CSP 적용, 세션 만료 정책 명시, `admin_audit()`를 공통 감사 로그 함수로 통합, 사용하지 않는 `Transfer.Status.CANCELED` 제거, Pillow 이미지 객체 명시적 close 적용
- 재검증: 전체 테스트, Bandit, deploy check, pip-audit로 확인
- 한계: 운영 배포에서는 CSP 리포팅, 프록시 요청 제한, 비밀정보 저장소, media 별도 출처 제공을 추가로 검토해야 함

## Issue 31: 메시지 신고 URL을 통한 staff 대화 권한 우회

- 위험도: High
- 원인: 대화 상세는 `messaging.view_conversation` 권한을 요구하지만, 메시지 신고 View는 단순 `is_staff`를 허용해 같은 메시지에 우회 접근할 수 있었음
- 수정: `report_message()`가 `can_view_conversation()` 공통 권한 함수를 사용하도록 변경하고, 권한이 없으면 404 반환
- 재검증: 일반 staff의 타인 메시지 신고 URL 접근 404, 조사 권한 staff의 신고 화면 접근 200 테스트 추가
- 한계: 신고 조사자 권한 부여와 회수는 운영 권한 관리 절차로 별도 관리 필요

## Issue 32: UserAdmin을 통한 권한 상승 위험

- 위험도: Critical
- 원인: 비슈퍼유저 staff가 UserAdmin 변경 권한을 가지면 `is_superuser`, `groups`, `user_permissions` 등을 조작해 권한 상승할 수 있음
- 수정: UserAdmin 추가/변경은 슈퍼유저만 가능하게 제한하고, 관리자 정지/활성화 액션은 현재 관리자 본인과 슈퍼유저를 대상에서 제외
- 재검증: `change_user` 권한이 있는 일반 staff도 UserAdmin 변경 불가, 정지 액션이 본인과 슈퍼유저를 건너뛰는 테스트 추가
- 한계: 실제 운영에서는 관리자 역할 그룹과 권한 검토 절차가 필요

## Issue 33: 이미지 개수 초과를 디코딩 후에야 거부하는 자원 고갈 위험

- 위험도: High
- 원인: 5장 초과 업로드도 먼저 Pillow 디코딩/리사이즈/재인코딩을 수행한 뒤 DB 저장 단계에서 거부될 수 있었음
- 수정: 서비스 진입 직후 업로드 파일 수를 검사해 5장 초과를 디코딩 전에 거부하고, `DATA_UPLOAD_MAX_NUMBER_FILES=5`를 설정
- 재검증: 6장 업로드 시 `normalize_product_image()`가 호출되지 않는 테스트와 View 400 응답 테스트 추가
- 한계: 운영 웹 서버와 프록시에서도 요청 크기와 파일 개수 제한을 함께 적용해야 함

## Issue 34: SOLD와 관리자 HIDDEN 상태 충돌

- 위험도: High
- 원인: 하나의 `status` 필드가 거래 상태와 관리자 숨김 상태를 함께 표현해 SOLD 상품을 숨겼다가 공개하면 ACTIVE로 복원될 수 있었음
- 수정: 판매자가 ACTIVE 상품을 SOLD로 전환하는 POST 전용 `product_mark_sold` 기능을 추가하고, 이후 거래 상태와 관리자 공개 상태를 `status`/`moderation_status`로 분리
- 재검증: 관리자 숨김 action이 SOLD 판매 상태를 보존하고 노출 상태만 HIDDEN으로 바꾸며, 판매 완료 POST 성공, GET 405, SOLD 상품 수정 거부 테스트 추가
- 한계: 사용자용 내 상품 목록에서 상태별 관리 UI를 더 보강할 수 있음

## Issue 35: 개발·운영 설정과 Rate Limit 식별자 불일치

- 위험도: Medium
- 원인: `local.py`가 `DJANGO_DEBUG` 환경변수를 무시하고, production 설정은 예시 placeholder secret key를 거부하지 않았으며, rate limit 식별자에 User-Agent가 포함되어 우회 가능성이 있었음
- 수정: local 설정이 `DJANGO_DEBUG`를 존중하도록 변경, production에서 placeholder secret key 거부, 비인증 rate limit은 IP 기준으로 단순화, 로그인 성공은 실패 카운터에 포함하지 않도록 변경, Docker 포트는 `127.0.0.1`에만 바인딩
- 재검증: production placeholder key 실패와 정상 key deploy check, 로그인 성공 반복과 User-Agent 변경 회원가입 반복 테스트, 전체 테스트로 확인
- 한계: 다중 서버 운영에서는 Redis 기반 공유 cache와 프록시의 정확한 클라이언트 IP 전달 정책이 필요

## Issue 36: 관리자 로그인 Rate Limit 우회

- 위험도: Critical
- 원인: 일반 로그인은 `LimitedLoginView`를 사용하지만 `/admin/login/`은 Django Admin 기본 로그인으로 처리되어 실패 제한을 우회할 수 있었음
- 수정: `/admin/login/` URL을 rate limit 래퍼로 감싸고, IP+사용자명 기준 실패 5회 후 429를 반환. 정상 로그인 성공 시 현재 실패 카운터 삭제
- 재검증: 관리자 로그인 6회째 429, User-Agent 변경 우회 실패, 정상 관리자 로그인 후 실패 카운터 초기화 테스트 추가
- 한계: 운영 다중 서버에서는 Redis 같은 공유 cache와 리버스 프록시 단의 추가 제한이 필요

## Issue 37: SQLite 실행에서 송금 행 잠금이 무효화되는 위험

- 위험도: Critical
- 원인: `select_for_update()`는 SQLite에서 실질적인 행 잠금을 제공하지 않아 동시 송금 안전성이 실행 DB에 따라 달라질 수 있었음
- 수정: 송금과 관리자 포인트 조정 서비스가 `connection.features.has_select_for_update`를 확인하고, 행 잠금이 없으면 명시적으로 실패하도록 변경. `.env.example`과 README의 대표 실행 경로를 PostgreSQL로 수정
- 재검증: SQLite fail-closed 테스트 추가, PostgreSQL 전용 성공/동시성 테스트는 CI에서 실행
- 한계: 로컬 SQLite에서는 송금 기능 시연이 불가능하며 Docker PostgreSQL 또는 로컬 PostgreSQL을 사용해야 함

## Issue 38: 일반 사용자의 포인트 획득 경로 부재

- 위험도: High
- 원인: 신규 지갑 기본 잔액을 0P로 낮춘 뒤 플랫폼 내부에서 안전하게 포인트를 지급/차감할 방법이 없었음
- 수정: `WalletAdjustment` 불변 원장을 추가하고 관리자 add 화면에서 지급/차감 시 지갑 행 잠금, 잔액 검증, 조정 원장, 감사 로그를 하나의 트랜잭션으로 저장
- 재검증: 관리자 지급/차감 후 잔액, 원장, 감사 로그 일치 테스트 추가
- 한계: 실제 서비스의 충전/정산/환불 정책은 과제 범위 밖이며 별도 결제 보안 설계가 필요

## Issue 39: 상품 신고 URL 접근 정책 불일치

- 위험도: High
- 원인: 상품 상세는 가시성·차단 관계를 검사하지만 상품 신고 URL은 UUID만 알면 숨김/차단 상품도 신고 폼에 접근할 수 있었음
- 수정: `can_report_product()` 공통 정책을 추가해 차단 관계와 상품 가시성을 검사하고, 과거 대화 참여자만 숨김 상품 증거 신고를 허용
- 재검증: 차단 관계 신고 URL 404, 무관한 사용자의 숨김 상품 신고 404, 과거 대화 참여자의 숨김 상품 신고 200 테스트 추가
- 한계: 신고 사유별 증거 첨부와 이미지 해시 보존은 향후 개선 가능

## Issue 40: 정지 전 세션 재사용 가능성

- 위험도: High
- 원인: Django 기본 세션 인증 해시는 비밀번호 중심이라 `status/is_active` 변경만으로 정지 전 세션을 영구 폐기한다는 보장이 약했음
- 수정: User에 `session_version`을 추가하고 로그인 시 세션에 저장. 정지 전환 시 버전을 증가시키며 미들웨어가 세션 값과 DB 값을 비교해 불일치 시 로그아웃
- 재검증: 정지 후 재활성화해도 정지 전 세션으로 프로필 접근 시 로그인 화면으로 이동하는 테스트 추가
- 한계: 여러 기기 세션 목록과 관리자 강제 로그아웃 UI는 향후 개선 가능

## Issue 41: 감사 로그와 상태 변경의 비원자성

- 위험도: High
- 원인: 상품 생성/수정/삭제, 차단, 신고, 관리자 상태 변경이 DB 변경 후 별도로 감사 로그를 저장해 로그 실패 시 상태만 남을 수 있었음
- 수정: 주요 상태 변경 서비스와 admin action에서 상태 변경과 `AuditLog` 생성을 같은 `transaction.atomic()` 안에 배치
- 재검증: 상품 삭제 중 감사 로그 실패 시 ACTIVE 유지, 차단 중 감사 로그 실패 시 UserBlock 미생성, 신고 중 감사 로그 실패 시 Report 미생성 테스트 추가
- 한계: 외부 로그 시스템으로 확장할 때는 트랜잭션 outbox 패턴을 검토해야 함

## Issue 42: 상품 판매 상태와 관리자 노출 상태 충돌

- 위험도: High
- 원인: 하나의 `status` 필드가 판매 중/판매 완료/삭제/관리자 숨김을 모두 표현해 관리자 숨김과 판매 완료가 서로 덮어쓸 수 있었음
- 수정: `status`는 판매 상태(ACTIVE/SOLD/DELETED), `moderation_status`는 관리자 노출 상태(VISIBLE/HIDDEN)로 분리하고 기존 `status=hidden` 데이터는 migration에서 새 필드로 이전
- 재검증: 관리자 숨김 action이 SOLD 판매 상태를 보존하고 `moderation_status`만 HIDDEN으로 바꾸는 테스트 추가
- 한계: 사용자용 내 상품 목록에서 숨김/판매 완료 상태를 더 쉽게 확인하는 UI는 향후 개선 가능

## Issue 43: 파일 저장 후 DB 롤백 시 고아 파일 발생

- 위험도: Medium
- 원인: DB 트랜잭션은 파일 스토리지를 자동 롤백하지 않아 이미지 저장 후 두 번째 저장이나 감사 로그가 실패하면 media 파일이 남을 수 있었음
- 수정: 상품 생성/수정 서비스에서 저장된 파일명을 추적하고 예외 발생 시 `default_storage.delete()`로 정리. 재인코딩 결과 크기도 다시 검사
- 재검증: 상품 수정 중 두 번째 이미지 저장 실패 시 본문/이미지 DB 롤백과 임시 media 디렉터리 파일 없음 테스트 추가
- 한계: 운영 스토리지 장애나 외부 object storage의 지연 삭제는 별도 정리 작업과 모니터링이 필요

## Issue 44: 기존 DB의 레거시 기본 10,000P 잔액 잔존

- 위험도: High
- 원인: 지갑 기본값을 0P로 바꾸더라도 이미 생성된 사용자 지갑의 10,000P는 그대로 남을 수 있음
- 수정: `wallets` 데이터 마이그레이션에서 송금 또는 관리자 포인트 조정 원장이 없는 10,000P 지갑만 0P로 보정
- 재검증: 새 마이그레이션, SQLite 전체 테스트, PostgreSQL 전체 테스트 통과
- 한계: 실제 운영 데이터에서는 보정 전 백업과 예외 사용자 검토가 필요

## Issue 45: 관리자 포인트 조정의 멱등성 및 상한 부재

- 위험도: Critical
- 원인: 관리자 포인트 조정이 같은 요청 재전송 또는 동시 요청에 의해 중복 반영될 수 있고, 단일 조정액과 최종 잔액 상한이 없었음
- 수정: `WalletAdjustment.idempotency_key`, actor별 unique 제약, actor 행 잠금, 요청 내용 비교, 단일 조정 한도, 지갑 잔액 상한, 권한 검증 추가
- 재검증: 같은 idempotency key 재사용, 다른 내용 재사용 거부, 권한 없는 조정 거부, 상한 초과 거부 테스트 추가
- 한계: 운영에서는 관리자 포인트 조정 승인 절차와 사유 정책을 별도 조직 정책으로 둘 필요가 있음

## Issue 46: 레거시 인증 세션의 fail-open 가능성

- 위험도: High
- 원인: 인증된 세션에 `session_version`이 없으면 현재 버전을 채워 넣어 오래된 세션이 유지될 수 있었음
- 수정: `session_version`이 누락된 인증 세션은 즉시 로그아웃 후 로그인 페이지로 이동
- 재검증: 세션에서 `session_version`을 제거한 뒤 프로필 접근 시 로그아웃되는 테스트 추가
- 한계: 여러 기기 세션 관리 UI는 과제 범위 밖으로 남김

## Issue 47: 숨김/삭제 상품의 기존 대화에서 메시지 전송 가능

- 위험도: High
- 원인: 대화 생성 시점에는 상품 상태를 검사했지만, 이후 상품이 관리자 숨김 또는 삭제로 바뀐 뒤 기존 대화의 새 메시지 전송을 막지 않았음
- 수정: `can_send_message()`와 `send_message()`에서 상품 삭제 및 관리자 숨김 상태를 검사해 기존 대화는 읽기 전용으로 전환
- 재검증: 숨김/삭제 상품 대화의 조회 허용, 폼 미노출, 직접 POST 403 테스트 추가
- 한계: 운영에서는 숨김 사유와 재공개 알림 정책을 추가할 수 있음

## Issue 48: 이미지 파일 저장 후 DB 실패 시 orphan 파일 가능성 보강

- 위험도: Medium
- 원인: 파일 저장명 추적이 `ProductImage.objects.create()` 성공 이후에만 이루어지면 DB insert 실패 시 저장된 파일을 놓칠 수 있음
- 수정: `default_storage.save()`로 저장명을 먼저 확보하고 즉시 추적한 뒤 DB 행을 생성하며, 예외 시 추적된 파일을 모두 삭제
- 재검증: 이미지 생성/수정 중 두 번째 DB 저장 실패 시 DB와 media 파일이 모두 롤백/정리되는 테스트 통과
- 한계: 외부 object storage 사용 시 삭제 실패 재시도 작업과 모니터링이 필요

## Issue 49: 검색/상품 수정 요청 남용 방어 부족

- 위험도: Medium
- 원인: 공개 검색과 상품 수정 POST에 별도 요청 빈도 제한이 없었음
- 수정: `product_search`와 `product_update` rate limit 추가
- 재검증: 검색 61번째 요청 429, 상품 수정 21번째 POST 429 테스트 추가
- 한계: 운영 다중 서버에서는 Redis 같은 공유 cache와 프록시 IP 신뢰 정책이 필요

## Issue 50: 사용자 자기관리 화면 부족

- 위험도: Low
- 원인: 내 상품, 차단 목록, 신고 내역, 포인트 조정 내역을 사용자가 직접 확인하기 어려웠음
- 수정: 내 상품, 차단 목록/해제, 신고 내역, 지갑 포인트 조정 내역 화면과 내비게이션 추가
- 재검증: 본인 상품/차단/신고만 표시되는 테스트 및 지갑 조정 내역 표시 테스트 추가
- 한계: 향후 상태별 필터와 상세 이력 검색을 추가할 수 있음

## Issue 51: 운영 점검 및 CI 검증 범위 부족

- 위험도: Medium
- 원인: 운영 DB 비밀번호 placeholder가 허용될 수 있고, SQLite 전용 fail-closed 경로와 Docker 빌드가 CI에서 충분히 검증되지 않을 수 있었음
- 수정: production 설정에서 짧거나 placeholder인 `POSTGRES_PASSWORD` 거부, GitHub Actions에 PostgreSQL 전체 테스트, SQLite 전체 테스트, Docker 빌드 job 분리
- 재검증: `check --deploy`, SQLite 전체 테스트, PostgreSQL Docker 전체 테스트, Docker build, Bandit, pip-audit 통과
- 한계: 실제 GitHub Actions 화면 캡처는 repository push 이후 확인 필요

## Issue 52: 긴 대화에서 최신 메시지 미노출

- 위험도: High
- 원인: 메시지 상세 화면이 항상 첫 페이지를 기본으로 보여 50개 이후 최신 메시지와 전송 결과가 보이지 않을 수 있었음
- 수정: 메시지 상세 기본 페이지를 마지막 페이지로 변경하고, 첫 메시지/추가 메시지 전송 후 마지막 페이지 URL로 redirect
- 재검증: 52개 메시지 대화에서 기본 상세 화면이 최신 메시지를 보여주고 POST 후 `?page=2`로 이동하는 테스트 추가
- 한계: 실시간 WebSocket 채팅은 과제 범위 밖이므로 새로고침 기반 UX만 보장

## Issue 53: 사용자명 정규화 우회 저장 가능성

- 위험도: Critical
- 원인: 폼과 인증 경로에서 정규화하더라도 모델 저장 경로를 직접 사용하면 대소문자/문자셋 정책을 우회할 수 있었음
- 수정: `User.save()`, `create_user()`, `create_superuser()`에서 NFKC 정규화, 소문자화, `a-z0-9_` 4~30자 정책을 강제
- 재검증: 모델 저장 시 대소문자 정규화와 짧은 값, 하이픈, 한글, 31자 사용자명 거부 테스트 추가
- 한계: 이미 운영 중인 외부 계정 연동 식별자는 별도 마이그레이션 정책이 필요

## Issue 54: 대화 조사 권한의 과도한 열람 범위

- 위험도: High
- 원인: `messaging.view_conversation` 권한이 있는 staff가 신고 맥락 없이 모든 대화를 볼 수 있었음
- 수정: open/reviewing 상태 메시지 신고가 연결된 대화만 staff 조사 열람 대상에 포함하고, 해결된 신고는 열람 대상에서 제외
- 재검증: 신고된 대화만 staff 열람 가능, 해결 후 열람 불가, 감사 로그 생성 테스트 추가
- 한계: 관리자 정책상 장기 보관 대화 열람이 필요하면 별도 승인 워크플로를 설계해야 함

## Issue 55: 상품 이미지 직접 media URL 노출

- 위험도: Critical
- 원인: 상품이 숨김/삭제되어도 기존 `/media/...` 이미지 URL을 알면 정적 파일 서빙 경로로 접근할 수 있었음
- 수정: `ProductImage.public_id` 보호 URL을 추가하고 템플릿은 보호 URL만 사용, DEBUG media URL 직접 서빙 제거
- 재검증: 목록/상세 템플릿이 보호 URL을 사용하고 직접 media URL은 404이며 숨김 상품 이미지는 공개 사용자에게 404인 테스트 추가
- 한계: 운영에서는 Nginx/object storage도 Django 권한 검사를 우회하지 않도록 private media 구성이 필요

## Issue 56: 관리자 지갑 자기 조정 및 재인증 부족

- 위험도: Critical
- 원인: 관리자 포인트 조정에서 actor와 대상 사용자가 같은 경우를 명시적으로 차단하지 않았고, 민감한 조정 전 현재 비밀번호 재확인이 없었음
- 수정: `adjust_wallet()` 서비스와 DB CheckConstraint에서 자기 조정을 차단하고, admin add form에 현재 비밀번호 검증 추가
- 재검증: 자기 지갑 조정 서비스 거부, DB constraint 거부, 관리자 조정 원장 테스트 추가
- 한계: 실제 운영에서는 관리자 MFA와 승인자 이중화가 추가로 권장됨

## Issue 57: 레거시 송금 잔액 스냅샷의 거짓 0 값

- 위험도: High
- 원인: 기존 송금 행에 추가된 `sender_balance_after`, `receiver_balance_after` 기본값 0이 실제 잔액 증거처럼 보일 수 있었음
- 수정: 스냅샷 필드를 nullable로 변경하고 양쪽 0 레거시 값은 `NULL`로 보정, 신규 스냅샷은 양쪽 모두 존재하거나 양쪽 모두 unknown이어야 하는 제약 추가
- 재검증: 마이그레이션 dry-run, SQLite/PostgreSQL 전체 테스트, 원장 검증 명령 테스트 통과
- 한계: 레거시 unknown 스냅샷은 사후 증거로 확정할 수 없으므로 보고서에서 마이그레이션 전 데이터 한계로 명시 필요

## Issue 58: 운영 rate limit 저장소의 로컬 메모리 의존

- 위험도: High
- 원인: 다중 서버 운영에서 로컬 메모리 cache를 사용하면 서버별로 rate limit 카운터가 분리될 수 있었음
- 수정: production 설정에서 `REDIS_URL`을 필수로 요구하고 Django Redis cache backend를 사용하도록 변경
- 재검증: `check --deploy --settings=config.settings.production`에 `REDIS_URL`을 포함해 통과, CI env와 `.env.example` 갱신
- 한계: 프록시의 실제 클라이언트 IP 전달 정책과 Redis 보안 그룹/인증은 배포 환경에서 별도 검증 필요

## Issue 59: 신고 처리 이력의 설명력 부족

- 위험도: Medium
- 원인: 신고 상태 변경은 감사 로그에 남지만 보고서별 처리 사유와 상태 전환 이력을 관리 화면에서 구조적으로 추적하기 어려웠음
- 수정: `ReportAction` 모델과 admin inline을 추가하고, 상태 전환 서비스가 권한 검증 후 from/to/note 이력을 저장
- 재검증: 권한 없는 staff의 전환 거부, 관리자 상태 전환 시 ReportAction 2건 생성 테스트 추가
- 한계: 실제 제재 조치까지 자동 연결하는 sanction ledger는 향후 개선 대상

## Issue 60: 원장 무결성 사후 검증 부재

- 위험도: Medium
- 원인: Wallet 최종 잔액과 Transfer/WalletAdjustment 원장이 장기적으로 일치하는지 확인하는 운영 명령이 없었음
- 수정: `verify_wallet_ledger` management command 추가
- 재검증: 일관된 조정 원장은 통과하고 직접 지갑 잔액 변경은 실패하는 테스트 및 로컬 명령 실행 통과
- 한계: 운영 데이터가 매우 커지면 배치 범위, 기간별 체크포인트, 읽기 전용 replica 실행 전략을 추가해야 함

## SEC-UI-013 일반 사용자 직접 차단과 거래 상대 식별 UI 개선

- 발견: 일반 사용자가 판매자를 즉시 차단할 수 있어 신고 검토 절차와 관리자 제재 정책이 분리되어 있었고, 메시지 시작 셀렉트에서는 상품과 판매자를 한눈에 구분하기 어려웠다.
- 수정: 일반 사용자 차단 endpoint를 fail-closed로 변경하고, 일반 사용자 화면에서는 사용자·상품·메시지 신고만 제공한다. v14 기준으로 전용 제재 권한을 가진 staff만 정지 사유 확인 화면을 거쳐 계정을 정지하며, 공개 상품도 함께 관리자 숨김 처리한다.
- UI 개선: 상품·판매자 카드 기반 메시지 시작 화면, 공개 판매자 프로필, 신고 상세 내역, 관리자 포인트 지급·차감 설명, 상품 검색 초기화 기능을 추가했다.
- 비밀번호: 12자 이상, 영문자·숫자·특수문자 포함, 공백 금지 정책을 커스텀 validator로 적용했다.
- 재검증: 일반 사용자 block POST 403, 관리자 block 성공 및 상품 숨김, 과거 대화 구매자의 신고 권리 유지, 변경 없는 상품 수정 저장 거부 테스트를 추가했다.

## SEC-UI-014 공개 프로필 차단 관계 노출 보정

- 발견: 공개 판매자 프로필이 추가되면서 기존 `UserBlock` 관계가 있는 사용자에게 판매자의 공개 상품 목록이 프로필 경로로 노출될 수 있었다.
- 수정: `public_profile`에서 정지 계정 조회 정책을 공통화하고, 차단 관계가 어느 방향이든 관리자 조회 권한이 없는 일반 사용자는 404로 응답하도록 변경했다.
- 재검증: 차단 관계의 공개 프로필 접근이 404인지 확인하는 테스트를 추가했고, SQLite/PostgreSQL 전체 테스트를 통과했다.

## SEC-DOC-015 운영 점검 PowerShell 예제 호환성 보정

- 발견: `RandomNumberGenerator.Fill()` 예제가 일부 Windows PowerShell 환경에서 동작하지 않아 `check --deploy` 재현 명령이 실패할 수 있었다.
- 수정: README와 테스트 계획서의 운영 점검 예제를 `Guid` 기반 긴 임시 secret 생성 방식으로 바꿨다.

## SEC-V17-016 최신 실행 증거 불일치

- 발견: v16 코드에는 정적 기준 132개 테스트가 있었지만 `docs/evidence`의 원본 로그는 v15 기준 130개 테스트 결과라 제출 증거와 코드 상태가 어긋날 수 있었다.
- 수정: v17 기준으로 SQLite 전체 테스트, PostgreSQL/Redis Docker 전체 테스트, Django check, migration dry-run, deploy check, Bandit, pip-audit, Docker build, 지갑 원장 검증 로그를 `docs/evidence/*-v17.txt`로 새로 생성했다.
- 재검증: 로컬 전체 테스트 138개 통과, PostgreSQL/Redis Docker 전체 테스트 138개 통과, Bandit/pip-audit 이슈 없음, Docker build 통과를 확인했다.
- 한계: 현재 작업 디렉터리는 유효한 Git HEAD가 없어 증거 파일에 `NO_GIT_HEAD_UNCOMMITTED_WORKSPACE`를 기록했다. GitHub 제출 커밋 이후 같은 명령을 다시 실행하면 커밋 SHA를 포함한 증거로 갱신할 수 있다.

## SEC-V17-017 신고 제재 근거 선택 오류 위험

- 발견: 관리자 계정 정지 화면에서 신고 번호·사유·일자만 보이면 같은 사용자에 대한 여러 신고 중 어떤 사건을 제재 근거로 삼는지 오인할 수 있었다.
- 수정: 근거 신고 선택 UI를 카드형으로 바꿔 신고 유형, 대상, 신고자, 상세 일부, 상태, 접수 시각, 신고 상세 링크를 함께 보여준다.
- 재검증: `test_moderator_block_page_shows_source_report_context`로 화면에 신고 맥락이 표시되는지 확인했고, 선택된 신고만 처리 완료되는 기존 테스트도 유지한다.
- 한계: 신고 상세 화면에서 상품 숨김/사용자 정지/무조치까지 한 번에 선택하는 통합 sanction form은 큰 화면 재설계가 필요하므로 향후 개선으로 남긴다.

## SEC-V17-018 빈약한 신고 상세로 인한 처리 품질 저하

- 발견: 사기 의심, 욕설·괴롭힘, 기타 신고가 상세 없이 접수되면 관리자가 사실관계를 판단하기 어렵고 부정확한 제재 근거가 될 수 있었다.
- 수정: 해당 사유는 상세 내용 20자 이상을 요구하고, 신고 접수 후 신고 내역으로 이동해 사용자가 처리 상태를 확인하도록 변경했다.
- 재검증: `test_context_required_report_reasons_need_detail`과 관련 신고 생성 테스트로 폼 오류와 정상 접수를 검증했다.
- 한계: 증거 이미지 첨부, 신고 처리 타임라인 공개, 신고 사유별 안내 문구는 사용자 경험 보강 항목으로 남아 있다.

## SEC-V17-019 메시지 시작 화면의 대량 상품 렌더링

- 발견: 메시지 시작 화면이 대화 가능한 상품을 모두 Python list로 변환하고 모든 카드를 렌더링해 상품이 많아질수록 메모리와 HTML 응답이 커질 수 있었다.
- 수정: 상품 검색어와 12개 단위 pagination을 적용하고, 상품별 기존 대화 존재 여부는 `Subquery` annotation으로 표시해 전체 목록 생성을 피했다.
- 재검증: `test_conversation_composer_paginates_and_filters_available_products`로 페이지네이션과 검색 결과 제한을 확인했다.
- 한계: 장기적으로는 상품 상세에서 대화 시작을 기본 진입점으로 유지하고, 메시지 화면에는 최근 상품·최근 대화 중심의 UI를 더 강화할 수 있다.

## SEC-V17-020 관리자 제한 상품 열람 우회

- 발견: `view_product` 권한이 있는 비슈퍼유저 staff가 Django Product Admin에서 관리자 숨김 상품, 정지 판매자 상품, 삭제 상품을 감사 조사 경로 없이 열람할 수 있었다.
- 수정: 비슈퍼유저 Product Admin queryset을 공개·판매중·활성 판매자 상품으로 제한하고, 제한 객체에 대한 `has_view_permission()`을 거부하도록 했다.
- 재검증: `test_non_superuser_product_admin_cannot_view_restricted_products`로 제한 상품이 admin queryset과 객체 권한에서 제외되는지 확인했다.
- 한계: 슈퍼유저 열람 감사, 제한 상품 조사 사유 입력, 신고 상세 기반 상품 조치 form은 운영 수준의 추가 개선으로 남는다.

## SEC-V17-021 관리자 포인트 조정 오류 복구성

- 발견: 관리자 포인트 조정 저장 직전 서비스 오류를 redirect로 처리하면 입력값이 사라지고 새로운 멱등 키가 만들어질 수 있었다.
- 수정: admin form validation 단계에서 `adjust_wallet()`을 실행하고 서비스 오류를 non-field error로 붙여 같은 입력 화면을 다시 렌더링한다. 성공 결과는 `save_model()`에서 재사용한다.
- 재검증: `test_wallet_adjustment_admin_service_error_returns_message_instead_of_500`로 500이 아닌 form 오류와 금액 입력값 유지 여부를 확인했다.
- 한계: 더 큰 운영 환경에서는 전용 관리자 조정 화면, 승인 단계, 관리자 MFA를 추가하는 편이 좋다.

## SEC-V17-022 평문 오류 응답과 상태 변경 확인 부족

- 발견: rate limit과 일부 오류가 평문 응답으로 노출되고, 판매 완료처럼 되돌리기 어려운 상태 변경이 즉시 처리되어 사용자 실수가 발생하기 쉬웠다.
- 수정: 400/403/404/429/500 오류 템플릿을 추가하고 429는 HTML 화면과 `Retry-After` header를 함께 반환한다. 판매 완료는 확인 화면을 거쳐 POST로만 적용한다.
- 재검증: 기존 rate limit 테스트와 판매 완료 테스트를 갱신해 확인 화면, POST 처리, GET 직접 처리 거부를 검증했다.
- 한계: 브라우저 기반 접근성 캡처, Lighthouse/axe 결과, 모바일 메뉴 재설계는 보고서의 향후 개선 항목으로 남긴다.
- 재검증: 수정된 방식으로 `python manage.py check --deploy --settings=config.settings.production`을 실행해 통과했다.

## SEC-V14-016 레거시 사용자 직접 차단 모델 제거

- 위험도: High
- 발견: 일반 사용자 직접 차단 UI는 제거됐지만 `UserBlock` 모델과 일부 런타임 차단 로직이 남아 있으면 과거 데이터가 상품, 메시지, 송금, 프로필 접근을 예측하기 어렵게 제한할 수 있었다.
- 수정: `UserBlock` 모델과 서비스 헬퍼를 제거하고, legacy 차단 URL은 404로 fail-closed 처리했다. 악성 사용자 차단 요구는 신고 기반 관리자 정지로 일원화했다.
- 재검증: legacy block POST/list 404, 정지 판매자 공개 프로필 404, 정지 판매자 상품 숨김, 정지 참여자 메시지 차단 테스트를 갱신했다.
- 한계: 기존 운영 DB에 `moderation_userblock` 데이터가 있으면 마이그레이션에서 테이블이 삭제되므로, 제출 보고서에는 v14 마이그레이션 적용 전 백업 필요성을 명시한다.

## SEC-V14-017 신고 근거 없는 관리자 제재 우회

- 위험도: High
- 발견: 관리자 제재 화면과 Django UserAdmin action이 분리되어 있으면 신고 없이 임의 계정 정지가 가능해지고, broad `change_user` 권한 중심 설계는 권한 상승 위험을 키울 수 있었다.
- 수정: 사용자 정지는 `accounts.suspend_user`와 `products.moderate_product` 권한을 모두 요구하고, 진행 중 신고가 있는 대상에게만 허용했다. 사용자 활성화는 `accounts.activate_user` 권한으로 분리했다. UserAdmin action도 같은 서비스 계층을 사용한다.
- 재검증: 진행 중 신고 없는 제재 403, 신고 있는 판매자 정지와 상품 숨김 성공, 감사 로그 실패 시 정지 롤백, 슈퍼유저/본인 정지 제외 테스트를 통과했다.
- 한계: 슈퍼유저는 Django의 최상위 운영 권한이므로 계정 수 최소화와 접근 로그 보관이 필요하다.

## SEC-V14-018 staff 계정 제재와 admin 우회 열람 제한

- 위험도: High
- 발견: 일반 staff가 다른 staff 계정을 정지/활성화하거나, Conversation/Message/ProductImage admin에서 권한 검사를 우회해 민감 데이터를 볼 가능성이 있었다.
- 수정: non-superuser staff는 staff 계정을 정지/활성화할 수 없도록 서비스 계층에서 차단했다. Conversation, Message, ProductImage admin은 슈퍼유저 조회 전용으로 제한했다.
- 재검증: 권한 있는 non-superuser staff도 staff 대상 정지 실패, 대화 조사 권한 없는 staff의 타인 대화 404, 대화 조사 권한은 open/reviewing 메시지 신고에 한정되는 테스트를 통과했다.
- 한계: 실제 운영에서는 staff 권한 부여 절차와 주기적 권한 리뷰가 추가로 필요하다.

## SEC-V14-019 신고 처리 결과와 송금 수신자 무결성 보강

- 위험도: Medium
- 발견: 신고 종료 시 사용자에게 보이는 처리 결과가 구조화되어 있지 않았고, 송금 form은 UUID로 수신자를 고르지만 서비스 계층에서 username으로 다시 조회하는 불일치가 있었다.
- 수정: 신고 종료에는 내부 메모 또는 사용자 표시 결과를 요구하고 `resolution_summary`, `ReportAction.user_visible_result`를 저장한다. 송금 서비스는 수신자 PK를 기준으로 행을 잠그며, username 경로는 레거시 호출 호환용으로만 남겼다.
- 재검증: 신고 처리 결과가 신고 내역에 표시되는 테스트, 처리 메모 없는 신고 종료 거부 테스트, 수신자 username 변경 뒤에도 PK 기준으로 송금되는 테스트를 추가했다.
- 한계: 수신자 표시명 변경 내역까지 추적하려면 별도 사용자 식별 스냅샷 필드를 추가할 수 있다.

## SEC-V14-020 데모 포인트와 이미지 업로드 사전 거부 보강

- 위험도: Medium
- 발견: 데모 seed가 지갑 잔액을 직접 수정하면 원장 검증과 충돌할 수 있고, 기존 이미지가 이미 제한에 도달한 상품에서 신규 업로드 파일을 먼저 디코딩하면 불필요한 리소스를 쓸 수 있었다.
- 수정: `seed_demo`는 강한 데모 비밀번호를 설정하고 `WalletAdjustment` 원장과 감사 로그로 포인트를 지급한다. 상품 이미지 총량 초과는 신규 파일 디코딩 전에 거부한다.
- 재검증: 지갑 원장 검증 명령 테스트, 이미지 총량 초과 시 `normalize_product_image` 미호출 테스트, SQLite 전체 테스트 123개 통과, PostgreSQL Docker 전체 테스트 123개 통과를 확인했다.
- 한계: 데모 계정은 개발/시연 전용이므로 운영 환경에서는 생성하지 않아야 한다.

## SEC-V15-021 신고 조사자 개인 대화 목록 소실

- 위험도: High
- 발견: `messaging.view_conversation` 권한이 있는 staff는 메시지 목록에서 신고 조사 대화만 보게 되어, staff 본인의 일반 사용자 대화가 목록에서 사라질 수 있었다.
- 수정: 메시지 목록을 `내 대화`와 `신고 조사`로 분리하고 각 목록에 독립 pagination을 적용했다. 신고 조사 목록은 open/reviewing 메시지 신고가 연결된 대화만 포함한다.
- 재검증: 조사 권한 staff가 본인 대화와 신고 조사 대화를 동시에 확인하고, 본인 대화가 조사 큐에 섞이지 않는 테스트를 추가했다.

## SEC-V15-022 신고 근거와 계정 제재의 추적성 부족

- 위험도: High
- 발견: 사용자 정지는 진행 중 신고 존재만 확인하고 어떤 신고를 근거로 조치했는지 감사 로그에 명확히 남기지 않았으며, 제재 성공 후 신고 상태가 업무 흐름과 분리될 수 있었다.
- 수정: 진행 중 신고를 `select_for_update()`로 잠그고 `admin.user_suspend` metadata에 `source_report_ids`를 기록한다. 정지 성공 시 같은 트랜잭션에서 근거 신고를 `RESOLVED`로 닫고 `ReportAction`, `resolution_summary`, `admin.report_resolved_by_user_suspend` 감사 로그를 생성한다.
- 재검증: 관리자 정지 성공 테스트에서 사용자 정지, 상품 숨김, 신고 처리 완료, `ReportAction`, source report 감사 로그가 모두 일치하는지 확인했다.
- 한계: 당시에는 독립 `UserSanction` ledger 모델이 없었으며, 과제 범위에서는 AuditLog와 ReportAction으로 제재 근거를 추적했다. 이 한계는 v20에서 `UserSanction` 추가로 보완했다.

## SEC-V15-023 공개 프로필 제재 버튼 조건과 제한 사용자 링크 오류

- 위험도: Medium
- 발견: 활성화 권한만 가진 staff가 정지 사용자 프로필에서 활성화 버튼을 보지 못할 수 있고, non-superuser staff가 다른 staff 대상 제재 버튼을 볼 가능성이 있었다. 또한 사용자의 신고 내역에서 정지된 사용자 프로필 링크를 누르면 일반 사용자에게 404가 발생했다.
- 수정: 공개 프로필 버튼 노출을 서버 계산값 `can_activate_profile`, `can_suspend_profile`로 일원화했다. 정지 사용자 프로필 staff 열람은 감사 로그로 남기고, 신고 내역은 접근 가능한 사용자에게만 링크를 제공하며 제한된 사용자는 snapshot username을 표시한다.
- 재검증: 활성화 전용 staff 버튼 표시, non-superuser staff 대상 제재 버튼 숨김, 정지 사용자 신고 내역 링크 미노출 테스트를 추가했다.

## SEC-V15-024 공개 상품 이미지의 불필요한 권한 조회와 캐시 정책

- 위험도: Medium
- 발견: 공개 상품 이미지 요청에도 먼저 대화 참여 여부 `EXISTS` 조회가 발생해 상품 목록 이미지가 많아질수록 불필요한 DB 부하가 생기고, HTML 민감 응답용 no-store 정책이 이미지 캐시까지 막을 수 있었다.
- 수정: 공개 상품 이미지는 공개 가시성 확인 뒤 대화 참여 조회를 생략하고 `Cache-Control: private, max-age=300`을 적용한다. 숨김·삭제·증거성 이미지에는 계속 `no-store`를 적용하며, 민감 응답 middleware가 상품 이미지 뷰의 캐시 헤더를 덮어쓰지 않게 했다.
- 재검증: 공개 이미지 요청이 단일 이미지 조회만 수행하고 short cache header를 반환하는 테스트를 추가했다.

## SEC-V15-025 데모 리셋과 사용자 신뢰 표현 보강

- 위험도: Medium
- 발견: `seed_demo --reset` 설명과 실제 동작이 어긋나 기존 데모 거래 후 잔액이 50,000P로 돌아가지 않았고, UI 일부 문구가 실제 인증·에스크로 기능보다 강한 신뢰를 줄 수 있었다.
- 수정: `seed_demo --reset`은 현재 잔액과 50,000P의 차이를 보정 `WalletAdjustment`로 남기고 감사 로그를 기록한다. 상품 상세·지갑·회원가입·푸터 문구에서 “인증 사용자”, “안전한 송금”처럼 과도한 표현을 제거했다.
- 재검증: 데모 거래 후 reset이 보정 원장을 생성하고 `verify_wallet_ledger`를 통과하는 테스트를 추가했다.

## SEC-V16-026 계정 정지 근거 신고 자동 일괄 종료

- 위험도: High
- 발견: 사용자 정지 서비스가 같은 사용자와 연결된 모든 진행 중 신고를 한 번에 `RESOLVED`로 닫아, 아직 독립 검토가 끝나지 않은 신고까지 처리 완료로 오인될 수 있었다. 또한 `OPEN -> RESOLVED` 직접 전이는 신고 상태 전이 정책과 맞지 않았다.
- 수정: 관리자 정지 화면에 `정지 근거 신고` 선택 필드를 추가하고, 서비스는 선택된 신고 1건만 잠근다. 선택된 신고가 `OPEN`이면 `OPEN -> REVIEWING` 액션과 감사 로그를 먼저 남긴 뒤 `REVIEWING -> RESOLVED`로 종료한다. 다른 진행 중 신고는 그대로 남긴다.
- 재검증: 관리자 정지 성공 테스트에서 선택 신고만 종료되고 다른 신고는 `OPEN`으로 유지되는지, `ReportAction` 전이가 2단계로 남는지, `admin.user_suspend` metadata의 `source_report_id`가 일치하는지 확인했다.
- 한계: 여러 신고를 하나의 사건으로 병합하는 별도 case/incident 모델은 아직 없으며, 과제 범위에서는 신고 1건을 명시 근거로 삼고 나머지는 독립 검토 대상으로 유지한다.

## SEC-V16-027 신고 결과 문구와 상품 검색/이미지 요청 보강

- 위험도: Medium
- 발견: 일반 신고 처리 완료 기본 문구가 실제 제재 없이도 “필요한 플랫폼 조치가 반영”됐다고 표시해 사용자에게 과도한 조치가 있었던 것처럼 보일 수 있었다. 상품 검색 폼은 태블릿 폭에서 입력창과 select가 좁아질 수 있고, 상품 이미지 보호 뷰는 unsafe method 제한이 명시되어 있지 않았다.
- 수정: 일반 `RESOLVED` 기본 공개 결과를 “별도 제한 조치 없음”으로 중립화했다. 상품 검색 폼은 grid 기반 반응형 레이아웃과 개별 제거 가능한 필터 칩을 사용하고, 결과 없음 패널은 grid 전체 폭을 사용한다. 상품 이미지 뷰는 `@require_safe`로 `GET/HEAD`만 허용한다.
- 재검증: 신고 admin 상태 전이 테스트의 기본 공개 문구를 갱신했고, 상품 이미지 POST가 405로 거부되는 테스트를 추가했다.

## SEC-V16-028 관리자 포인트 조정 저장 직전 오류 처리

- 위험도: Medium
- 발견: 관리자 포인트 조정 form 검증 후 저장 직전에 지갑 상태가 바뀌거나 서비스 검증이 실패하면 `save_model` 예외가 admin 500으로 노출될 수 있었다.
- 수정: `WalletAdjustmentAdmin.changeform_view`에서 저장 단계의 `ValidationError`를 잡아 관리자 메시지로 표시하고 조정 추가 화면으로 되돌린다.
- 재검증: `adjust_wallet`이 저장 직전 `TransferError`를 반환하는 admin POST 테스트를 추가해 500 대신 200 응답과 오류 메시지가 표시되는지 확인했다.

## SEC-V18-029 사용자 제재 권한과 신고 권한 불일치

- 위험도: High
- 발견: `accounts.suspend_user`와 `products.moderate_product`만 가진 staff도 사용자 제재 화면에서 신고 상세를 읽고, 선택 신고를 `RESOLVED`로 종결할 수 있었다.
- 수정: 사용자 제재 권한을 `accounts.suspend_user`, `products.moderate_product`, `moderation.view_report`, `moderation.change_report` 조합으로 강화했다. 공개 프로필 버튼 표시와 전용 제재 view도 같은 `can_moderate_users()` 정책을 사용한다.
- 재검증: 신고 권한이 없는 staff 403, `view_report`만 있는 staff 처리 거부, `view_report + change_report`까지 가진 staff의 신고 기반 제재 성공 테스트를 추가했다.
- 한계: 신고 상세에서 상품 숨김/사용자 정지/무조치까지 한 번에 처리하는 통합 sanction form은 향후 개선으로 남긴다.

## SEC-V18-030 staff 대상 제재 화면의 신고 정보 노출

- 위험도: High
- 발견: 비슈퍼유저 staff가 다른 staff의 제재 URL을 직접 열면 POST에서는 정지가 막혀도 GET 화면에서 신고 카드와 상세 일부를 볼 수 있었다.
- 수정: `can_sanction_target()` 공통 함수를 추가하고 GET 화면, POST 서비스, 활성화 경로가 같은 대상 정책을 사용하도록 했다. 비슈퍼유저 staff가 staff 대상을 요청하면 신고 queryset을 만들기 전에 404로 차단한다.
- 재검증: 비슈퍼유저 staff가 다른 staff의 제재 URL을 GET/POST로 호출해도 404이고 대상 상태가 유지되는 테스트를 추가했다.
- 한계: 슈퍼유저 권한은 최상위 운영 권한이므로 계정 수 최소화와 감사 로그 검토가 필요하다.

## SEC-V18-031 UserAdmin 일괄 정지의 근거 신고 자동 선택 우회

- 위험도: High
- 발견: Django UserAdmin 일괄 정지 action은 source report를 명시하지 않아 서비스가 첫 번째 진행 중 신고를 자동 선택했고, v17의 “근거 신고 명시 선택” 원칙을 우회했다.
- 수정: UserAdmin의 일괄 사용자 정지 action을 제거했다. 사용자 정지는 근거 신고 1건을 명시 선택하는 전용 제재 화면에서만 수행한다. UserAdmin에는 사용자 활성화 action만 남긴다.
- 재검증: UserAdmin action 목록에 `suspend_users`가 없고, 세션 폐기 테스트는 전용 서비스 호출로 검증하도록 갱신했다.
- 한계: 여러 신고를 하나의 사건으로 묶어 처리하려면 별도 incident/case 모델과 승인 workflow가 필요하다.

## SEC-V18-032 숨김 상품 재검토 불가와 제한 열람 감사

- 위험도: Medium
- 발견: v17에서 비슈퍼유저 ProductAdmin queryset을 공개 상품으로만 제한해, 상품 관리자가 숨긴 상품을 다시 찾거나 공개 action으로 되돌릴 수 없었다.
- 수정: `products.moderate_product` 권한을 가진 비슈퍼유저는 활성 판매자의 숨김 상품을 ProductAdmin queryset에서 볼 수 있게 했다. 권한이 없는 staff는 계속 숨김 상품을 볼 수 없다. 비슈퍼유저가 숨김 상품 상세를 열람하면 `admin.product_restricted_view` 감사 로그를 남긴다.
- 재검증: 권한 없는 staff의 숨김 상품 제외, 상품 moderator의 숨김 상품 공개 성공, 숨김 상품 admin 상세 열람 감사 로그 생성 테스트를 추가했다.
- 한계: 제한 상품 열람 사유 입력과 신고 상세 기반 상품 조치 form은 운영 수준의 추가 개선으로 남는다.

## SEC-V19-033 제한 상품 조사 화면의 일반 구매 action 노출

- 위험도: High
- 발견: `products.view_product` 권한이 있는 staff가 숨김/판매완료/정지 판매자 상품을 조사 목적으로 열람할 때 상품 상세 화면에 일반 구매·대화·신고 버튼이 함께 표시될 수 있었다.
- 수정: 상품 상세 view에서 `is_restricted_review`, `can_start_conversation`, `can_report_product`, `can_report_seller`를 명시 계산하고, 제한 상품 조사 모드에서는 구매·대화·일반 신고 action을 숨긴다. 관리자 정지 버튼도 실제 서비스 권한과 같은 `can_moderate_users()`를 사용한다.
- 재검증: 제한 상품 조사 화면에 조사 배너가 표시되고 일반 구매·신고 버튼이 숨겨지는 테스트, 부분 권한 staff에게 관리자 정지 버튼이 보이지 않는 테스트를 추가했다.
- 한계: 제한 상품 열람 사유 입력과 조사 case 연결은 향후 개선으로 남긴다.

## SEC-V19-034 ProductAdmin action 권한과 실제 Admin UI 불일치

- 위험도: High
- 발견: `products.moderate_product` 전용 권한으로 숨김/공개 action을 제어하려 했지만 Django Admin action은 기본적으로 change 권한 필터와 결합될 수 있어 실제 목록 UI에서 action이 보이지 않을 가능성이 있었다.
- 수정: `hide_products`와 `show_products` action에 `permissions=["moderate"]`를 지정하고 `has_moderate_permission()`을 구현했다.
- 재검증: `products.view_product + products.moderate_product`만 가진 staff가 실제 admin changelist에서 `show_products` action을 보고 POST로 숨김 상품을 공개하며 감사 로그가 생성되는 HTTP 테스트를 추가했다.
- 한계: 당시에는 상품 조치 사유 입력과 `ProductModerationAction` 원장 모델이 향후 개선으로 남아 있었다. 원장 모델은 v20에서 추가했고, 상세 사유 입력 form은 향후 개선으로 유지한다.

## SEC-V19-035 대화 조사 권한과 신고 조회 권한 분리

- 위험도: High
- 발견: `messaging.view_conversation` 권한만 있으면 진행 중 메시지 신고가 연결된 타인 대화를 조사할 수 있어, 신고 조회 권한이 없는 staff도 사적 대화를 읽을 수 있었다.
- 수정: 타인 대화 조사 권한에 `moderation.view_report`를 함께 요구했다.
- 재검증: `messaging.view_conversation`만 가진 staff는 신고 연결 대화 404, `messaging.view_conversation + moderation.view_report` staff는 조사 열람과 감사 로그 생성 테스트를 통과한다.
- 한계: 신고된 메시지 주변 일부만 보여주는 최소 열람 범위와 추가 전체 열람 사유 입력은 향후 개선으로 남긴다.

## SEC-V19-036 WalletAdjustment form validation 부작용

- 위험도: High
- 발견: `WalletAdjustmentAdmin`의 form `clean()`에서 실제 `adjust_wallet()` 서비스를 호출해, `form.is_valid()`만으로 지갑 잔액과 원장이 변경될 수 있었다.
- 수정: form validation은 비밀번호·자기 조정·잔액 상한 같은 검증만 수행하고, 실제 지갑 변경과 `WalletAdjustment`/`AuditLog` 생성은 admin 저장 단계의 `save_model()`에서 한 번만 실행한다. 저장 단계 오류는 같은 admin form에 non-field error로 표시해 입력값을 유지한다.
- 재검증: `form.is_valid()` 호출 후 지갑 잔액과 원장이 변하지 않는 테스트, 서비스 오류가 500이 아니라 form 오류로 렌더링되는 테스트를 통과한다.
- 한계: 장기적으로는 ModelAdmin add form 대신 전용 admin view와 승인 workflow를 두는 편이 더 명확하다.

## SEC-V20-037 신고 처리와 실제 제재 이력의 구조화 부족

- 위험도: High
- 발견: v19는 신고 기반 계정 정지와 상품 숨김을 감사 로그와 `ReportAction`으로 연결했지만, 장기적으로 제재 사건 자체를 조회할 수 있는 구조화된 원장 모델은 없었다.
- 수정: `UserSanction`과 `ProductModerationAction` 모델을 추가했다. 사용자 정지/활성화와 상품 숨김/공개 서비스가 해당 원장을 생성하거나 갱신하며, 신고 기반 상품 숨김은 `source_report`와 연결된다.
- 재검증: 관리자 정지 성공 테스트에서 `UserSanction`과 관련 상품의 `ProductModerationAction` 생성을 확인하고, ReportAdmin 상품 숨김 action이 `ReportAction`, 상품 상태, 상품 제재 원장, 감사 로그를 함께 남기는 테스트를 추가했다.

## SEC-V20-038 신고 종료 필드와 상태 이력의 DB 불변조건 부족

- 위험도: High
- 발견: 서비스는 `RESOLVED/REJECTED` 신고에 처리자와 처리 시각을 저장하지만, DB 직접 수정이나 미래 코드 오류로 종료 상태와 처리 필드가 불일치할 수 있었다. 또한 `ReportAction`에 동일 상태 전이가 들어갈 가능성이 DB 레벨에서 차단되지 않았다.
- 수정: `Report`에 `report_processing_fields_consistent`, `ReportAction`에 `report_action_status_changed` CheckConstraint를 추가했다.
- 재검증: `RESOLVED` 신고가 `processed_at/processed_by` 없이 저장되면 DB가 거부하고, `OPEN -> OPEN` ReportAction도 거부하는 테스트를 추가했다.

## SEC-V20-039 일반 메시지 신고와 관리자 조사 권한 혼합

- 위험도: High
- 발견: 신고 조사 권한으로 타인 대화를 열람하는 staff가 일반 사용자 메시지 신고 경로를 통해 새 신고를 만들 수 있었다. 이는 조사 접근 권한을 새 open 신고로 연장하는 우회 흐름이 될 수 있다.
- 수정: `can_report_message()`를 추가하고 일반 메시지 신고는 대화 참여자만 가능하게 했다. 조사 권한 staff의 추가 발견은 향후 별도 에스컬레이션 경로로 분리한다.
- 재검증: 조사 권한 staff의 메시지 신고 URL은 404이고, 실제 대화 참여자는 상대 메시지 신고 화면에 접근 가능한 테스트를 추가했다.

## SEC-V20-040 사용자 신고 접근 범위 과다

- 위험도: Medium
- 발견: 활성 사용자는 정지된 사용자 UUID만 알아도 사용자 신고 form을 열 수 있었다.
- 수정: `can_report_user()`를 추가해 활성 공개 사용자 또는 과거 대화/송금 관계가 있는 대상만 신고할 수 있게 했다. 정지 후에도 피해자가 신고할 수 있도록 과거 관계는 인정한다.
- 재검증: 무관한 사용자는 정지 사용자 신고 URL이 404이고, 과거 대화 참여자는 정지 사용자를 증거로 신고할 수 있는 테스트를 추가했다.

## SEC-V20-041 검색·로그인 rate limit과 정렬 안정성 보강

- 위험도: Medium
- 발견: 메시지 화면의 상품 검색은 공개 상품 검색과 유사한 DB 부하를 만들 수 있지만 별도 rate limit이 없었다. 로그인 실패 제한은 IP+사용자명 조합 중심이라 여러 사용자명 또는 여러 IP 시나리오를 충분히 분리하지 못했다. 상품 목록은 동일 가격 내 안정 정렬 보장이 부족했다.
- 수정: `conversation_product_search` rate limit을 추가하고, 로그인 실패 제한을 `IP+사용자명`, `IP 전체`, `계정 전체` 축으로 확장했다. 상품 정렬은 `created_at/id`, `price/id` 보조 key를 사용한다.
- 재검증: 메시지 상품 검색 61번째 요청 429, 동일 IP 여러 사용자명 실패 제한, 여러 IP 동일 계정 실패 제한, 동일 가격 상품 보조 정렬 테스트를 추가했다.

## SEC-V20-042 설정 오타와 평문 오류 응답

- 위험도: Medium
- 발견: `DB_ENGINE` 오타가 SQLite 실행으로 조용히 대체될 수 있었고, 일부 권한/상태 오류가 전용 오류 템플릿 대신 평문 응답으로 반환됐다.
- 수정: `DB_ENGINE` 허용값을 명시 검증하고, 상품/신고/메시지/지갑 경로의 평문 403/500 응답을 `PermissionDenied`, 전용 500 템플릿, 또는 기존 폼 non-field error로 정리했다.
- 재검증: Django system check와 전체 테스트를 통과했고, 읽기 전용 대화 direct POST는 대화 화면에서 전송 불가 사유를 표시한다.

## SEC-V21-043 활성 사용자 제재 중복과 근거 신고 누락

- 위험도: High
- 발견: 이미 정지된 사용자에게 다른 신고가 추가되면 활성 `UserSanction`이 중복 생성되거나, 반대로 같은 사유일 때 새 신고와 제재의 연결이 남지 않을 수 있었다.
- 수정: 사용자당 활성 제재 1건만 허용하는 DB constraint를 추가하고, `SanctionEvidence`로 여러 신고를 하나의 활성 제재에 연결한다. 정지 서비스는 기존 활성 제재를 재사용하며 새 근거 신고를 원장에 추가한다.
- 재검증: 활성 제재 2건 DB 거부, 같은 신고의 중복 evidence 거부, 이미 정지된 사용자에 대한 새 신고가 기존 제재에 연결되는 테스트를 추가했다.

## SEC-V21-044 사용자 활성화 해제 절차와 진행 중 신고 충돌

- 위험도: High
- 발견: 사용자 활성화가 여러 활성 제재를 한 번에 해제할 수 있고, 해제 사유 없이 계정 상태만 활성화되는 운영 실수가 가능했다.
- 수정: 활성화 전용 화면을 추가해 활성 제재와 진행 중 신고를 보여주고, 해제 사유를 필수 입력하게 했다. 서비스는 진행 중 신고가 있거나 활성 제재 원장이 정확히 1건이 아니면 활성화를 거부한다.
- 재검증: 해제 사유 없음 거부, 진행 중 신고가 남은 사용자 활성화 거부, 활성화 후 `released_at/released_by/release_reason` 기록 테스트를 추가했다.

## SEC-V21-045 상품 조치와 신고 근거의 연결 누락

- 위험도: High
- 발견: 이미 숨김 상태인 상품을 다른 신고로 다시 처리하면 실제 상태 변경이 없다는 이유로 새 `ProductModerationAction`이 남지 않아 신고와 조치의 연결이 끊길 수 있었다.
- 수정: 상품 숨김/공개 원장에 `state_changed`와 변경 전후 상태 snapshot을 추가하고, 이미 숨김 상태인 상품도 신고 근거가 있으면 no-op 조치 원장을 남긴다.
- 재검증: 이미 숨김 상품에 대한 두 번째 신고 처리 시 `state_changed=False` 상품 조치 원장이 생성되는 테스트를 추가했다.

## SEC-V21-046 신고 상태와 상태 이력의 DB 불변조건 부족

- 위험도: High
- 발견: `OPEN + processed_by`, `REVIEWING + processed_by NULL`, 종료 상태의 빈 공개 결과 같은 조합이 DB에 들어갈 수 있었고, `ReportAction`이 신고 삭제와 함께 사라질 수 있었다.
- 수정: `Report` 상태별 처리 필드 constraint를 강화하고, `ReportAction` 허용 전이를 DB constraint로 제한했다. `ReportAction.report`는 `PROTECT`로 바꿔 신고 삭제 시 이력이 사라지지 않게 했다.
- 재검증: 상태별 잘못된 처리 필드, 허용되지 않은 상태 전이, ReportAction이 연결된 Report 삭제 시도 테스트를 추가했다.

## SEC-V21-047 메시지 신고의 과도한 상품 제재와 위험한 일괄 action

- 위험도: High
- 발견: 메시지 신고가 연결된 대화의 상품을 기본 상품 숨김 action 대상으로 해석하면, 메시지 위반만으로 정상 상품 전체가 비공개 처리될 수 있었다. 또한 강한 제재 action을 여러 신고에 일괄 적용할 수 있었다.
- 수정: ReportAdmin 상품 숨김 action은 상품 신고에만 허용하고, 사용자 정지·상품 숨김 같은 강한 action은 한 번에 한 건만 실행하도록 제한했다.
- 재검증: 메시지 신고에 상품 숨김 action을 적용해도 상품이 숨겨지지 않는 테스트와 복수 선택 제재 action 거부 테스트를 추가했다.

## SEC-V21-048 제한 상품 조사 권한과 상품 재공개 안전성

- 위험도: Medium
- 발견: 기본 `products.view_product` 권한이 숨김·판매완료·정지 판매자 상품 조사 권한까지 포함할 수 있었고, 진행 중 신고가 있는 상품도 별도 확인 없이 재공개될 수 있었다.
- 수정: 제한 상품 조사는 `products.review_restricted_product` 권한으로 분리하고, 슈퍼유저를 포함한 제한 상품 열람을 감사 로그에 남긴다. 상품 재공개는 사유를 요구하고 진행 중 상품 신고가 있으면 거부한다.
- 재검증: 전용 권한 없는 staff의 제한 상품 접근 거부, 슈퍼유저 제한 상품 열람 감사 로그, 사유 없는 공개와 진행 중 신고 상품 공개 거부 테스트를 추가했다.

## SEC-V21-049 PostgreSQL nullable join 행 잠금 오류

- 위험도: Medium
- 발견: 사용자 제재 대상 신고를 찾는 queryset에 nullable 관계 OR 조건과 `select_for_update()`가 함께 사용되면 PostgreSQL에서 nullable side outer join 잠금 오류가 발생할 수 있었다.
- 수정: 신고 후보는 ID만 조회하고, 실제 잠금은 join이 없는 `Report.objects.select_for_update()` 단일 테이블 조회로 수행한 뒤 관련 객체를 다시 불러와 대상 연관성을 검증한다.
- 재검증: Docker Compose PostgreSQL/Redis 환경 전체 테스트 167개 통과, 특히 관리자 사용자 정지와 이미 정지된 사용자 근거 신고 추가 테스트가 통과했다.

## SEC-V21-050 운영 증거와 컨테이너 쓰기 권한

- 위험도: Medium
- 발견: Docker 이미지에서 appuser가 `/app` 전체 소유자가 되면 런타임 프로세스가 코드·템플릿·설정 파일을 수정할 수 있고, 최종 증거가 이전 버전 파일과 섞이면 평가자가 검증 대상을 혼동할 수 있었다.
- 수정: Dockerfile에서 media/staticfiles만 appuser 쓰기 가능하게 하고 `/app`은 group/other 쓰기 권한을 제거했다. v20 증거는 archive로 분리하고 v21 증거 파일을 새로 생성하도록 문서화했다.
- 재검증: Docker build와 PostgreSQL 전체 테스트를 통과했고, 최종 evidence 파일에는 명령, 실행 시각, exit code, Git 상태를 기록한다.
