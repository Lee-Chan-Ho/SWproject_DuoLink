# DuoLink API 규격 v0.3 — 8단계 구현 기준

이 문서는 실제 FastAPI 코드 및 자동 테스트 기준이다. 프론트엔드와 공동 확인 전까지 개발 규격으로 사용한다. 개발용 LLM 및 Director는 구현되어 있다. 정식 시나리오, 이미지 및 음성 API는 역할 A와 연동 전이다.

기본 주소: `http://127.0.0.1:8000`, Swagger: `/docs`, OpenAPI: `/openapi.json`.

| 메서드 | 경로 | 성공 코드 | 인증 |
|---|---|---|---|
| GET | /api/health | 200 | 없음 |
| POST | /api/sessions | 201 | 없음 |
| GET | /api/sessions/{session_id} | 200 | Bearer 세션 토큰 |
| POST | /api/sessions/{session_id}/turns | 200 | Bearer 세션 토큰 |
| GET | /api/sessions/{session_id}/messages | 200 | Bearer 세션 토큰 |

## 새 게임 생성

`POST /api/sessions`에 JSON `{}` 또는 `{"world_id":"test_world"}`를 전송한다. 기본 제공 시나리오는 `test_world`이며, 등록된 다른 시나리오 ID도 사용할 수 있다. 새 게임은 등록된 최신 숫자 버전을 사용한다. 클라이언트가 임의 상태나 세션 ID를 입력할 수 없다.

응답의 `state.session_id`와 `session_token`을 저장한다. `session_token`은 새 게임 생성 시 발급되며 DB에는 해시만 보관한다. 토큰 분실 시 현재 버전에서는 복구할 수 없다. 토큰을 콘솔, 공유 로그 또는 Git에 기록하지 않는다. 아래의 ID, 날짜, 토큰은 예시다.

```json
{
  "state": {
    "session_id": "example_session_id",
    "state_version": 0,
    "world_id": "test_world",
    "scenario_version": 1,
    "scenario_digest": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
    "scene": {"location_id":"location_01","character_id":"character_01","emotion":"neutral","revision":0},
    "story": {"active_event_id":"event_01","event_status":{"event_01":"ACTIVE","event_02":"LOCKED","event_03":"LOCKED","event_04":"LOCKED"},"event_results":{},"ending_id":null},
    "relationships": {"character_01":{"affection":50,"trust":50,"status":"NEW"}},
    "pending_actions": []
  },
  "session_token": "example_token"
}
```

## 이어하기

`GET /api/sessions/{session_id}`. `Authorization: Bearer <session_token>` 헤더 필수. 새 게임 응답의 `state`와 동일한 구조의 최신 상태가 반환된다. 재시작 시 같은 DB 파일과 기존 시나리오 버전을 보존해야 한다. `scenario_digest`는 정규화한 설정 SHA-256의 예시이며, 구형 세션에서는 null일 수 있다. 기존 버전의 설정을 삭제하거나 수정하면 신규 턴 및 상태 조회에서 409가 발생할 수 있다. 기존 요청 재시도 및 LOG 조회는 이미 저장된 기록을 반환할 수 있다. 로컬 시연용이며 외부 배포 전에는 HTTPS, 접근 통제, 토큰 생명주기를 추가로 검토한다.

## 채팅 턴

`POST /api/sessions/{session_id}/turns`, 인증 필수. 입력:

```json
{"request_id":"turn_0001","expected_state_version":0,"message":"안녕?"}
```

`request_id`는 턴마다 고유한 문자열(1~128자)을 만든다. `message`는 앞뒤 공백을 제거하고 1~4000자, `expected_state_version`은 0 이상의 정수이다. 동일 요청을 재시도할 때는 ID, 버전, 메시지를 그대로 사용한다. 다른 내용을 같은 ID로 전송하면 409이다.

응답 예시 (시각 및 메시지 ID는 실제 DB에 따라 달라진다):

```json
{
  "turn_id":"turn_0001",
  "state_version":1,
  "messages":[
    {"speaker":"PLAYER","character_id":null,"content":"안녕?","message_id":1,"turn_id":"turn_0001","created_at":"2026-11-25T00:00:00+00:00"},
    {"speaker":"CHARACTER","character_id":"character_01","content":"안녕! 반가워. 오늘은 어떤 이야기를 해 볼까?","message_id":2,"turn_id":"turn_0001","created_at":"2026-11-25T00:00:00+00:00"}
  ],
  "scene":{"location_id":"location_01","character_id":"character_01","emotion":"neutral","revision":0},
  "story":{"active_event_id":"event_01","event_status":{"event_01":"ACTIVE","event_02":"LOCKED","event_03":"LOCKED","event_04":"LOCKED"},"event_results":{},"ending_id":null}
}
```

Mock 처리기는 상태 버전만 1 증가시키고 대화 두 건을 저장한다. 플레이어가 입력한 명령으로 장소, 감정, 사건, 관계를 변경하지 않는다. Mock 모드에서 실제 AI나 Director가 실행되는 것은 아니다. 응답의 장면 데이터만 렌더링한다. 관계 및 전체 상태가 필요하면 이어하기 API를 호출한다. `assets`와 `event_notice`는 초기 계획서의 예시 필드로, 현재 응답에는 포함하지 않았다. 역할 A와 협의 후 추가한다.

## LOG 조회

`GET /api/sessions/{session_id}/messages?limit=30` (인증 필수).

- `limit`: 1~100, 기본 30. 최근 메시지를 읽고 페이지 내부는 오래된 순서로 반환한다.
- `before_id`: 이전 페이지 커서. 이전 응답의 `next_before_id`를 전달한다.
- 응답: `{"messages":[...],"next_before_id":null}`. 더 오래된 기록이 존재할 경우 `next_before_id`가 정수이다. 메시지 단위 조회이므로 페이지 경계에서 턴이 나뉠 수 있다.
- 조회는 게임 상태를 변경하지 않는다.

## 오류 처리

공통 오류 본문: `{"detail":{"code":"STATE_CONFLICT","message":"게임 상태가 변경되었습니다. 최신 상태를 조회해 주세요."}}`. 입력 오류는 `issues` 배열에 필드 위치와 오류 종류를 포함한다. 원래 입력값은 오류 응답에 다시 포함하지 않는다.

| HTTP | code | 처리 |
|---|---|---|
| 401 | AUTH_REQUIRED | 토큰 확인 |
| 404 | SESSION_NOT_FOUND | 세션 ID/토큰 확인 (잘못된 토큰도 동일 응답) |
| 404 | WORLD_NOT_FOUND | 등록된 세계관 사용 |
| 409 | STATE_CONFLICT | 최신 상태 조회 후 새 요청 여부 판단 |
| 409 | REQUEST_CONFLICT | ID 재사용 금지 |
| 409 | SESSION_ENDED | 종료된 세션 읽기만 가능 |
| 409 | SCENARIO_UNAVAILABLE | 저장 당시 시나리오 버전 및 내용 복원 |
| 422 | VALIDATION_ERROR | 요청 필드 수정 |
| 503 | DATABASE_ERROR | 저장 실패; 동일 요청으로 재시도 |

HTTP 요청 중 오류가 발생해도 승인 상태, 대화, 요청 결과는 함께 저장되거나 모두 롤백된다. 네트워크 중단 시 동일 요청 ID를 재사용해 중복 반영을 방지한다. 응답 순서가 바뀌더라도 UI에서 오래된 버전으로 최신 상태를 덮어쓰지 않는다.

## 미구현

정식 시나리오 / CG 및 음성 API / 자연어 전체의 의미적 행동·대사 검증. Story AI, 장기 기억 및 Director MVP는 아래 단계별 규격 참조. 이미지 생성과 TTS는 역할 A 담당이며, 추후 승인된 장면 정보와 연동한다.

## 6단계: Story AI 연동

기존 HTTP 요청·응답 필드 유지. 서버 환경변수 `DUOLINK_STORY_MODE=ollama`로 실제 모델 사용, 기본값은 `mock`이다. Ollama 연결 실패 시 조용히 Mock으로 전환하지 않는다.

내부 AI 출력(공개 API 아님): `player_intent`, `character_reaction`, `emotion`, `reply`. Strict Pydantic/JSON Schema로 검증한다. 7단계 전까지 상태 버전 이외의 상태 변경을 금지한다. 대사와 일부 명시적 기억 원문은 같은 트랜잭션에서 저장된다. AI 호출은 DB 쓰기 트랜잭션 밖에서 실행한다. 중복 요청 결과는 재사용한다.

추가 오류:

| HTTP | 코드 | 조치 |
|---|---|---|
| 503 | STORY_AI_UNAVAILABLE | 모델 구동 상태 확인 후 같은 요청 ID로 재시도 |
| 502 | STORY_AI_INVALID_RESPONSE | 같은 요청 ID로 재시도 |
| 422 | STORY_CONTEXT_TOO_LARGE | 입력 축소 또는 문맥 설정 확인; 변경된 입력은 새 요청 ID 권장 |

세 오류 모두 신규 턴 저장/상태 버전 증가 없음. 이미 저장된 요청 재전송은 기존 결과를 반환한다. 생성된 대사는 형식 검증을 통과했더라도 의미 오류가 있을 수 있다. 7단계에서 제안 검증과 대사 조정 처리 예정.

## 7단계: Game Director

공개 HTTP 경로와 요청/응답 필드는 유지한다. `DUOLINK_STORY_MODE=director`일 때만 상태 변경 기능이 활성화된다. `mock`과 `ollama`는 비교/회귀 검증용 기존 모드다. 테스트용 새 시나리오 ID는 `director_demo`이다.

내부 제안 형식 예시(외부 요청 본문에 추가하지 않음):

```json
{"player_intent":"INVITE","character_reaction":"ACCEPT","emotion":"happy","reply":"좋아요!","action":{"type":"INVITE","target_id":"location_02"},"event_outcome":null}
```

Director는 대상 ID, 실제 입력의 명시적 행동, 동의, 이동 가능 경로, 관계 조건, 사건 결과 조건을 검증한다. 수락된 이동 제안은 `pending_actions`에 `ACCEPTED`로 보관하고 실제 이동 시 소비한다. 캐릭터의 제안은 `PROPOSED`, 플레이어의 명시적 수락 시 `ACCEPTED`로 전환한다. 제안/수락 자체는 장소를 변경하지 않는다. 대기 행동과 관계 수치는 GET 세션 API에서 조회한다. `scene.revision`은 장면 표시 정보(장소/감정/활성 사건/엔딩)가 달라질 때 증가한다. `state_version`은 정상 저장된 턴마다 증가한다. 차단된 행동에도 대화가 정상 저장되면 HTTP 200으로 반환된다. AI 응답 오류나 DB 오류는 기존 오류 코드와 원자적 롤백을 유지한다.

활성 사건의 결과는 승인된 지원 행동 후 설정의 조건을 만족할 때만 반영한다. 여러 후속 사건이 가능하면 JSON 등록 순서가 우선이다. 엔딩은 지정 사건과 관계 조건을 만족해야 하며 노말 엔딩에는 명시적 최종 의사도 필요하다. 엔딩 후 신규 턴은 409, 기존 턴 재전송은 원래 결과를 반환한다. 상태 변경 관련 대사는 고정 승인/거절 문구 또는 제한적 표현 검사로 조정한다. 의미적 대사 일관성을 완전히 보장하는 기능은 아니다.

DB 기억 원문과 출처를 유지하며 Director 프롬프트에 subject/type/value로 정규화한다. 지원하는 이름/음식/시험 시간 회상 질문은 저장 데이터로 직접 답한다. 기존 6단계 모드와 DB 스키마는 유지한다.

## 7.1단계 보완

공개 API 필드 및 DB 스키마 변경 없음. `director_demo/2`에 선언된 `auto_complete_on` 정책은 승인 행동과 상태 조건으로 결과를 판정한다. 이전 시나리오 버전은 기존 결과 제안 방식 유지. 일반 대화에서 거절된 일부 잘못된 사회 행동 제안은 검증된 대사를 유지하되 점수를 변경하지 않는다. 최근 6턴의 동일 긍정 표현은 점수를 추가하지 않는다. 대사 문자 검사 실패 시 최대 한 번 추가 생성하며 재생성의 행동 제안은 사용하지 않는다. 개발용 시험의 내부 제안 및 판단 기록은 공개 API에 포함하지 않는다. `director_smoke --progress` 결과의 `integration_passed`와 `progress_passed`는 별도 평가 지표이다.

## 7.2단계: 행동 제안 보정

공개 API 및 저장 형식 변경 없음. `director` 모드에서 Action Resolver가 명확한 지원 발화와 AI의 제안, 등록 장소, 대기 중인 합의를 대조한다. `BOND/ACCEPT`의 의도 모순, `INVITE/MOVE`의 행동 모순, 일부 명시적 이동의 행동 누락을 보정한다. 반응 값(수락/거절/보류)은 그대로 보존한다. 질문이나 애매한 이동 제안을 출발로 실행하지 않는다. 최종 판단은 Game Director가 수행한다. 개발용 `director_trace`에는 원래 분류, 보정 후 분류 및 사유가 포함된다. `--progress`에서 최초 긍정 행동 점수 부여와 반복 제한이 각각 검증되어야 진행 시험이 성공한다.

## 8단계: 품질 및 연동 검증

공개 API와 DB 스키마는 그대로 유지한다. 관계별 시나리오 말투와 일부 고정 대사 변환, 긴 동일 대사 재생성, 명확한 관계 행동 보정을 director 모드에 추가했다. 재생성 결과의 행동 및 감정은 적용하지 않는다. 모든 자연어 의미 판단을 보장하지 않는다. 실제 연동 절차는 `FRONTEND_HANDOFF.md`, 실제 엔딩 시험은 `python -m app.services.ending_smoke --ending all`을 참조한다. 역할 A와 합의 전에는 에셋/음성 응답 필드를 임의로 추가하지 않는다.
