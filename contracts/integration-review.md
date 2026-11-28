# B 연동 대조표 v0.1.0

작성: 2026-11-25 · 상태: WAITING_B · 기준: game-api/media-api/scene v0.2.0 초안

이번 구현은 A 모듈의 공통 기반과 명시적 fixture 검증이다.
B 담당자에게 메시지를 보내거나 실제 규격 합의를 완료하지 않았다.
로컬 main/develop에 확보된 소스만으로 실제 B 응답·인증·저장 트랜잭션을 대조할 수 없다.

| 확인 항목 | A 구현/제안 | B 확인이 필요한 내용 |
|---|---|---|
| 기본 세션 credential | frontend는 same-origin cookie, 변경 시 X-CSRF-Token. A에 VerifiedPrincipal/SessionVerifier 경계 마련 | 쿠키 이름/수명/폐기·CSRF 발급/초기 bootstrap·Origin allowlist·auth_epoch 갱신 방식 |
| HTTP 경로·body | game-api 초안을 HttpGameApi와 runtime schema에 반영 | 실제 sessions/turns/request status/LOG/presentation 경로·status·필드 대조 |
| 요청 결과 소실 | 같은 request_id 재확인, 자동 POST 재전송 없음, HTTP timeout 초기 30초 | B 멱등 범위/보관 기간·PENDING/FAILED 형식·polling/timeout |
| 확정 턴 | context key 불변·context별 head·중복/역순 receipt·CAS 병합 구현 | B 턴/snapshot/request 결과/outbox 원자 저장과 dispatcher 복구 |
| B → A 호출 | /api/internal/media 아래 server-only Bearer, 미설정 시 503, Origin 포함 브라우저 요청 거부 | 동일 프로세스 호출 또는 내부 HTTP 배치 선택·토큰 공급/교체·재시도 정책 |
| scope 등록 | internal scopes 등록 후에만 prepare/commit 가능, commit은 scope 생성/재활성화 불가 | B가 세션/계정 소유권 확인 후 등록하는 시점·scope/principal/session 매핑 |
| 삭제 | A 저장소의 epoch 증가·논리 취소·head 조회 차단 구현 | B 접근 선차단→A fence 영속 확인→외부 물리 삭제 종결 절차 |
| 렌더링 타입 | public intent_hash는 선택 사항. 내부 생성 target에는 intent hash 필수 | 공개 projection·fallback asset ID·FULL_CG EVENT target full_cg 규칙 대조 |
| 검증 | 공유 JSON fixture와 내부 API 시험만 완료 | 실제 B 서버의 샘플/장애 응답·네트워크·인증/권한 시나리오 |

## 선행 작업 상태

T012는 이 대조표를 준비했지만 실제 담당자 대조·합의 전이므로 미완료다.
T014의 DB/scope/CAS·내부 서비스 인증은 구현했지만 실제 세션 credential verifier 연결은 T012 입력을 기다린다.
브라우저의 role/owner 주장으로 VerifiedPrincipal을 만들지 않는다. 현재 공개 세션 API는 A 서버에 구현하지 않았다.
독립 UI mock 검증은 계속할 수 있고 실제 B 통합 완료는 위 항목의 합의/증거 이후 판정한다.
