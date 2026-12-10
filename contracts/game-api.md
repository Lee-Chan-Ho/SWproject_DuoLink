# A와 B의 게임 연동 계약

**버전** 0.2.0 제안 · **갱신일** 2026-11-24

## 공통 경계

B가 게임 세션·대사·Director 상태·LOG·확정 턴 저장을 소유한다.
A는 입력·표시·미디어 선택·렌더링을 담당한다.
아래 경로는 초기 기획서와 연결한 초안이며 B의 실제 규격과 대조해 함께 확정한다.

동일 origin의 HttpOnly 세션 쿠키를 기본안으로 두고 Vite 개발 proxy를 사용한다.
서버는 세션 소유권과 principal을 검증한다.
쿠키 기반 변경 요청에는 Origin 검증과 CSRF 보호를 적용한다.
계정·관리자 확장 principal도 서버 검증 결과를 사용한다.
오류 envelope는 code, message, retryable, request_id, details를 사용하고 민감 내부 정보는 생략한다.

## HTTP 표면

| 메서드·경로 | 입력 | 응답·책임 |
|---|---|---|
| POST /api/sessions | scenario_id, request_id | 201 session_id·state_version·확정 대사·scene·composition, 서버 credential 설정 |
| GET /api/sessions/{id} | 유효 credential | 200 확정 상태·현재 대사·저장 snapshot, 401/404 접근 실패 |
| POST /api/sessions/{id}/turns | request_id, expected_state_version, message | 200 확정 messages·scene·composition, 처리 중이면 202 |
| GET /api/sessions/{id}/requests/{request_id} | 동일 principal | 200 PENDING/SUCCEEDED/FAILED와 결과 또는 404 |
| GET /api/sessions/{id}/messages | before 선택 cursor, limit 기본 30 | 시간순 messages와 next_before, 종료 시 null |
| GET /api/sessions/{id}/presentation | expected_context_id, after_revision 선택 | B 현재 context의 composition, 204 변경 없음, 다른 현재 문맥이면 409 CONTEXT_CHANGED |

request 조회 경로와 presentation 경로는 이번 계획에서 추가한 제안이다.
B 서버가 동등한 기존 경로를 제공하면 adapter에서 매핑한다.
서버 제한은 message 최대 4000 문자, LOG limit 최대 100을 초기 계약값으로 제안한다.
시나리오 입력 정책과 실제 응답 크기를 보고 조정한다.

## 턴 요청·응답 예시

```json
{
  "request_id": "req_demo_4",
  "expected_state_version": 3,
  "message": "같이 이야기할래?"
}
```

응답은 request_id, turn_id, context_id, state_version, messages, scene, composition을 포함한다.
message는 message_id, speaker PLAYER/CHARACTER, character_id 선택, content, sequence를 가진다.
scene은 [장면 계약](scene.md)의 의미 정보이며 composition은 같은 계약의 렌더링 결과다.
기록에 없는 상태를 클라이언트가 호감도·장소 변경으로 먼저 표시하지 않는다.

## 멱등성·충돌·응답 소실

서버는 principal·session·request_id에 고유 제약을 두고 입력 hash를 저장한다.
같은 key·같은 입력의 재요청은 같은 확정 결과 또는 처리 상태를 반환한다.
같은 key·다른 입력은 409 REQUEST_ID_CONFLICT다.
expected_state_version이 달라졌으면 409 STATE_CONFLICT와 현재 조회 경로를 제공한다.
클라이언트는 재조회 후 사용자에게 재시도 방법을 안내하고 다른 request_id로 무작정 재전송하지 않는다.

요청 결과가 소실되면 동일 request_id 조회·재확인으로 확정 여부를 먼저 확인한다.
확정 성공은 최종 대사·상태·요청 결과의 B 트랜잭션 완료 후 반환한다.
LOG는 cursor 구간 순서를 안정적으로 제공하고 A는 message_id로 중복을 합친다.

## A compose와 B 확정 문맥

동일 프로세스 모듈 함수 또는 내부 인증된 서비스 호출로 다음 계약을 제공한다.
입력은 approved_scene, principal, proposed_state_version, fallback 정책이다.
출력은 candidate_id, payload_hash, 불변 구성 본문, 필요한 asset 후보·생성 요구다.
이 호출은 기존 메타데이터·fallback 선택까지만 수행한다.
GPU 실행·object 다운로드·업로드는 B DB 트랜잭션 종료 후 시작한다.

1. B는 요청과 장면을 검증하고 A compose로 비활성 candidate를 준비한다.
2. B 트랜잭션이 state_version을 재검증하고 context_id를 확정한다. 턴·candidate 본문·request 결과·outbox를 함께 기록한다.
3. outbox는 commit_event_id, context_id, session_id, state_version, scene_id/revision, candidate_id, payload_hash, owner_scope/epoch, generation_intents를 포함한다.
4. dispatcher는 인증된 내부 A commit 수신기에 전달하고 처리 확인 전까지 재시도한다.
5. A는 commit_event_id의 payload hash·scope 상태를 검증하고 receipt·해당 context의 초기 head·허용 생성 의도를 한 트랜잭션으로 기록한다.
6. 동일 ID·동일 본문은 같은 결과, 다른 본문은 409 EVENT_PAYLOAD_CONFLICT다. 과거 owner epoch 이벤트는 취소/삭제 결과로 종결하고 소유 범위를 재활성화하지 않는다.
7. A 미반영 중에도 클라이언트는 B 기본 snapshot으로 진행한다. B presentation API는 자기 DB의 현재 context_id로만 A head를 조회한다.

context_key는 session_id·state_version·scene_id·scene_revision이다.
A head는 context_id별로 독립이며 다른 턴의 활성 포인터로 재지정하지 않는다.
생성 완료는 같은 문맥의 expected_head_revision으로 CAS하고 충돌 시 최신 head의 target 요소만 재검증·병합한다.
더 최근 턴으로 바뀌면 원래 문맥에 자산을 보관하며 현재 자동 표시 대상으로 삼지 않는다.
같은 scene_revision의 연속 턴도 서로 다른 context다.
클라이언트는 context_id/key·auth_epoch 일치와 증가하는 composition_revision을 검사한다.
구성 candidate의 미참조 정리는 B의 커밋 참조/미확정 요청 확인 후 수행한다.
전달·삭제·재생 경합의 순서와 회귀 검증은 [상세 설계 D02~D03](../detailed-design.md)에 정의한다.

## 조건부 계정·음성·관리자

가입·로그인·로그아웃·계정 삭제의 실제 API 구현 담당은 팀에서 정한다.
A는 검증된 principal, account 상태, 동의와 삭제 결과를 표시하는 adapter만 소유한다.
회원가입 전에는 SESSION scope credential로 본인 세션·생성 자산을 보호한다.
계정 채택 시 USER scope를 사용하고 소유권 이전은 두 자격을 검증한 별도 요청으로 처리한다.
계정 삭제는 B 접근 차단 후 A owner fence의 영속 적용을 확인하며 실패 시 완료로 표시하지 않는다.
일반 사용자가 요청 body의 role·owner_id를 바꿔 권한을 얻을 수 없어야 한다.
mock principal 시험은 실제 B 인증·권한 검증 통과를 대체하지 않는다.

2026-11-28 A 준비: worktree의 `contracts/session-access-draft.md`에 SessionVerifier/VerifiedSession 주입 경계와 읽기 API를 기록했다. A는 현재 scope의 principal/auth_epoch/lifecycle_epoch와 만료·서버 capability를 확인한다. 실제 credential 검증기는 아직 없으며 기본 앱은 닫혀 있다. 목 로그인·세션 만료·개인 콘텐츠 상태·관리 화면은 별도 메모리 데이터로 시연한다. 계정 DB 구현 담당·인증 공급자·두 credential 이전·CSRF/실제 역할 매핑은 팀 미합의 항목이고 임의로 확정하지 않았다.
