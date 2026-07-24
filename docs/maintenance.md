# Maintenance Plan

## 정기 유지보수

- Django 5.2 LTS 최신 패치 적용
- `pip-audit`로 의존성 취약점 점검
- 관리자 계정 최소화 및 비밀번호 교체
- 신고 처리 상태 주기적 검토
- 활성 사용자 제재와 `SanctionEvidence` 근거 신고 연결 상태 주기적 검토
- 상품 숨김/공개 `ProductModerationAction` 원장과 사용자 공개 타임라인 정합성 점검
- media 파일 용량 점검
- DB에 참조되지 않는 media 파일 정리와 스토리지 삭제 실패 모니터링
- 감사 로그 보존 기간 결정

## 보안 업데이트 절차

1. 취약점 공지 확인
2. 브랜치 생성
3. 의존성 업데이트
4. 테스트와 보안 검사 실행
5. 변경 내역과 검증 결과 기록
6. 배포

## 향후 개선

- 운영용 Redis cache 기반 rate limit 연결 상태 점검
- WalletAdjustment 기반 포인트 조정 사유 정기 검토
- `python manage.py verify_wallet_ledger` 정기 실행 및 결과 보관
- private media/object storage가 상품 이미지 보호 URL을 우회하지 않는지 점검
- GitHub 제출 커밋 이후 `docs/evidence/*-v21.txt`를 재생성해 Git Commit SHA를 원본 로그에 포함
- 신고 상세 화면에서 무조치, 상품 숨김, 사용자 정지, 상품 숨김+사용자 정지를 메모 입력이 포함된 단일 admin form으로 처리하는 고급 sanction workflow
- 제한 상품 열람 사유 입력과 조사 case 연결
- `SanctionEvidence`, `UserSanction`, `ProductModerationAction` 원장의 보존 기간과 익명화 정책 수립
- 신고된 메시지 주변 일부만 우선 보여주는 최소 대화 조사 범위
- 상품 이미지 업로드 시 목록용 thumbnail 파일 생성 및 기존 이미지 삭제·대표 이미지 지정 UI
- 지갑 이벤트의 장기 검증을 위한 공통 `LedgerEntry` 또는 wallet별 sequence 도입 검토
- 메시지 목록의 마지막 메시지, 읽지 않은 메시지 수, 읽기 전용 상태 표시
- 송금 대상 사용자 검색과 송금 전 최종 확인 단계
- Docker 멀티스테이지 빌드와 개발/운영 requirements 분리
- Docker runtime smoke test를 CI에 추가해 PostgreSQL, Redis, migration, `/health/`, 로그인 페이지, 상품 목록 응답을 확인
- Lighthouse, axe, 200% 확대, 키보드 전용 탐색 기반 접근성 회귀 점검
- 이메일 인증
- 신고 처리 알림
- 상품 이미지 바이러스 스캔
- 운영 모니터링과 로그 수집
- 백업/복구 자동화
