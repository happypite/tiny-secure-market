# Threat Model

## 우선순위 1: Broken Access Control / IDOR

위험:

- 타인의 상품 수정/삭제
- 참여하지 않은 대화 조회
- 관리자 페이지 접근
- 다른 사용자의 지갑 조작

대응:

- URL에는 UUID `public_id` 사용
- 상품 수정/삭제 시 `seller == request.user` 검사
- 대화 조회/전송 시 구매자, 판매자, 구체적인 대화 조사 권한 검사
- `messaging.view_conversation` 권한이 있는 staff도 open/reviewing 메시지 신고가 연결된 대화만 조사 조회 가능
- 메시지 신고 URL도 대화 상세과 동일한 조회 권한 함수 사용
- 상품 신고 URL도 상품 상세 가시성 정책을 공유하고, 숨김 상품이나 정지 판매자 상품은 과거 대화 참여자에게만 증거 신고를 허용
- staff도 메시지 전송은 실제 참여자일 때만 허용
- 정지 판매자의 상품은 공개 목록과 상세에서 숨기고, 정지 시 활성 상품은 관리자 숨김으로 전환. 조사 권한이 있는 staff만 제한 상품 확인 가능
- 송금 발신자는 항상 `request.user` 사용
- 일반 사용자 직접 차단 대신 신고 기반 관리자 정지를 사용하고, 정지 판매자의 상품 목록과 상세 직접 접근을 숨김
- Django admin은 staff 권한 필요
- UserAdmin 추가/변경은 슈퍼유저에게만 허용해 권한 상승 방지
- 신고, 송금, 감사 로그, 메시지, 대화, 상품 소유권과 상태는 직접 수정·삭제보다 상태 변경과 감사 로그 중심으로 관리

## 우선순위 2: File Upload Attack

위험:

- SVG/HTML 업로드 후 스크립트 실행
- 확장자를 속인 비이미지 파일
- 과도한 크기의 이미지 업로드
- 작은 파일이지만 디코딩 후 픽셀 수가 과도한 압축 폭탄 이미지

대응:

- JPEG, PNG, WEBP만 허용
- Pillow로 실제 이미지 파싱 및 `verify()`
- 서버 측 재인코딩
- 파일당 3MB, 상품당 5장 제한
- 업로드 파일 5장 초과는 이미지 디코딩 전에 거부
- Django `DATA_UPLOAD_MAX_NUMBER_FILES`로 요청 파일 개수 제한
- 총 픽셀 수 20,000,000 제한
- 위험 확장자 명시 차단

## 우선순위 3: CSRF

위험:

- 사용자가 모르는 사이 상품 삭제, 차단, 송금 요청 발생

대응:

- Django CSRF middleware 유지
- 모든 상태 변경은 POST로만 처리
- 템플릿 폼에 `{% csrf_token %}` 포함
- CSRF 테스트 작성

## 우선순위 4: 송금 무결성

위험:

- 동시 요청으로 잔액 마이너스
- 새로고침으로 중복 송금
- float 정밀도 문제

대응:

- 포인트는 정수 필드 사용
- `transaction.atomic()` 사용
- `select_for_update()`로 Wallet 행 잠금
- SQLite처럼 행 잠금이 없는 DB에서는 송금 fail-closed
- idempotency key unique 제약
- 기존 idempotency key의 동일 요청 재조회는 현재 정지 상태와 무관하게 기존 결과 반환
- 같은 key의 금액/수신자가 다르면 거부
- 송금자·수신자 사용자 행과 지갑 행을 잠근 뒤 현재 상태 재확인
- 서로 다른 key의 동시 초과 송금도 한 건만 성공해야 함
- 송금 후 송금자·수신자 잔액 스냅샷 저장
- 잔액 부족, 중복 송금, PostgreSQL 동시 요청 테스트 작성
- 송금 전 현재 비밀번호를 재확인
- 송금과 감사 로그는 같은 트랜잭션으로 처리
- 관리자 포인트 지급/차감은 WalletAdjustment 불변 원장을 통해서만 수행

## 우선순위 5: Abuse Throttling

위험:

- 로그인 무차별 대입, 계정 대량 생성, 상품·메시지·신고·송금 반복 요청

대응:

- Django cache 기반 rate limit 적용
- 일반 로그인과 관리자 로그인은 IP와 사용자명 조합으로 제한해 계정 단독 잠금 악용을 완화
- 정상 로그인 성공 시 해당 실패 카운터 삭제
- 비인증 요청 제한은 User-Agent 변경으로 우회되지 않도록 IP 기준 사용
- 회원가입, 상품 등록, 대화 시작, 메시지, 관리자 제재, 신고, 송금 POST 요청 제한
- production 설정에서는 Redis 같은 공유 cache를 필수로 요구

## 우선순위 6: Evidence Preservation

위험:

- 신고 대상 상품이나 메시지를 삭제해 신고 증거가 사라짐
- 관리자 또는 실수로 감사 로그와 신고 원장을 삭제함

대응:

- Report 대상 FK는 `PROTECT` 사용
- 신고 당시 제목, 설명, 가격, 작성자 public_id 등 스냅샷 저장
- 상품 설명과 메시지 본문은 과제 최대 길이가 작으므로 전체 본문 저장
- Report와 AuditLog admin 삭제 금지
- 상품 삭제는 물리 삭제 대신 `DELETED` 상태로 처리
- 판매 완료는 POST 전용 상태 전이로 처리하고 공개 목록에서 제외
- 판매 상태와 관리자 노출 상태를 분리해 SOLD와 HIDDEN이 서로 덮어쓰지 않도록 처리
- 주요 상태 변경과 감사 로그는 같은 DB 트랜잭션으로 저장

## 우선순위 7: Browser Security

위험:

- 공유 기기나 프록시 캐시에 프로필, 지갑, 대화 같은 로그인 후 응답이 남음

대응:

- 인증된 사용자 응답에 `Cache-Control: private, no-cache, no-store, must-revalidate` 적용
- `Pragma: no-cache`, `Expires: 0` 헤더 추가
- 일반 사용자 화면에 엄격한 Content-Security-Policy 적용
- 세션 유지 시간을 8시간으로 제한하고 브라우저 종료 시 만료
- 사용자 정지 시 `session_version`을 증가시켜 정지 전 세션을 폐기
- 정적 파일은 캐시 효율을 위해 제외하고, 운영 프록시/CDN 정책은 별도 점검

## 우선순위 8: XSS

위험:

- 상품 설명이나 메시지 본문에 스크립트 삽입

대응:

- Django template autoescape 유지
- 사용자 입력 출력에 `safe` 사용 금지
- Markdown/HTML 입력 미지원

## 우선순위 9: SQL Injection

위험:

- 검색어, 정렬값을 통한 SQL 조작

대응:

- Django ORM 사용
- 정렬값은 `SORTS` 화이트리스트로만 매핑
- 검색어 길이 제한
