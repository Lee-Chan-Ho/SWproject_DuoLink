# 자산 저장·복구 구현 기록 — 2026-11-26

실제 클라우드 왕복 시험은 미실행이다. 공급자·private bucket·credential이 지정되지 않았으며 bucket을 생성하거나 외부 저장소를 변경하지 않았다.

## 구현

- S3 adapter: private access block 네 항목과 versioning을 확인하고 SHA-256·크기·version을 확인한다. 기본 보존 기간은 자동 만료 없는 보존이며 임의 TTL을 적용하지 않는다. 업로드 요청의 SDK 자동 재시도는 끈다.
- worker: 검토 승인된 자산만 대상으로 image와 manifest 모두 확인한 후 SYNCED를 기록한다. 시도별 key·durable ledger·60초 lease·15초 heartbeat·최대 5회 재시도와 지수 지연을 적용한다.
- 삭제: 논리 삭제/epoch fence를 먼저 적용한다. 전송 결과가 불명인 요청은 부재만으로 완료 처리하지 않으며, 늦은 쓰기가 확인돼야 해당 key의 모든 version을 정리한다. REMOTE_CLEANED는 전체 로컬/공급자 삭제 완료를 의미하지 않는다.
- 조회: 내부 B credential 경계에서 소유자 정보와 공개 렌더링 DTO를 분리한다. 생성 parameters는 소유자에게만 제공하며 브라우저 session verifier는 실제 B 통합 후 연결한다.
- 복구: 현재 권한·버전·삭제 journal과 신뢰된 remote head로 누락 캐시를 복구한다. 미확인 manifest는 격리하고 SQLite backup은 별도 staging에서 자산을 차단한 상태로만 복원한다.

## 검증 범위

`tests/test_storage_races.py`: 메모리 원격 저장소/SDK Stubber로 이중 완료, manifest 응답 유실, 별도 key 재시도/재시작, 구버전 등록 차단, 유효 lease의 조정 금지, 늦은 쓰기/삭제, 캐시 복구, 격리 복원과 공개 DTO를 확인한다. GPU·외부 네트워크·실제 credential을 사용하지 않는다.

실행 결과: 새 테스트 9개와 기존 검토 경계 7개가 quiet 진행 출력에서 통과했다. 이어지는 기존 TestClient HTTP 권한 테스트(`test_internal_service_or_browser_cannot_self_assign_reviewer_role`)가 응답 없이 대기해 실행을 중단했다. 이 현상의 원인은 확정하지 않았다. 아직 실행되지 않은 나머지 기존 3개만 별도 실행해 `3 passed in 1.94s`를 확인했다. 따라서 총 19개 통과 관찰 / HTTP 1개 확인 보류이며 전체 suite 통과로 주장하지 않는다. 이미 통과한 시험의 반복 실행은 하지 않았다.

T043의 실제 공급자 왕복·권한/암호화 정책·version 삭제 증거와 T041의 실제 사용자 인증은 아직 남아 있다. T042의 현재 권한 기준 재연결·manifest head 조정·참조 없는 파일 격리 구현은 이후 완료했으며 [T042 기록](recovery-maintenance-2026-11-26.md)을 따른다. 권한 원본이 없으면 격리를 유지하는 원칙은 동일하다.
