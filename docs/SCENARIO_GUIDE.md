# DuoLink 시나리오 설정 가이드 (5단계)

실제 스토리는 아직 확정되지 않았다. `test_world`는 설정 로더 및 후속 개발을 위한 시험 데이터이다. 역할 A의 이미지 및 음성 파일은 제공하지 않으며 리소스 ID는 임시 참조값이다.

## 폴더 규칙

```
game_data/scenarios/
  test_world/
    1/
      world.json
      characters.json
      locations.json
      events.json
      endings.json
```

여러 시나리오 ID와 양의 정수 버전을 등록할 수 있다. ID는 소문자로 시작하고 소문자 영문, 숫자, 밑줄을 사용한다(최대 64자). 경로의 시나리오 ID 및 버전은 world.json과 일치해야 한다. JSON은 UTF-8로 저장한다. 기존 빈 `game_data/worlds`, `characters`, `events` 폴더는 이전 단계의 자리표시자로 유지하며 로더는 `scenarios`만 읽는다.

| 파일 | 내용 |
|---|---|
| world.json | schema_version(현재 1), scenario_id, scenario_version, 제목, 설명, 세계관 규칙, 초기 장소/인물/사건 |
| characters.json | 캐릭터 배열: 이름, 성인 나이(18~120), 직업, 외형, 배경, 성격, 취향, 행동 제한, 6개 관계 단계별 말투·예시, 이미지/음성 ID, 초기 호감도/신뢰도 |
| locations.json | 장소 배열: 설명, 배경 ID, 이동 가능한 이웃 장소 ID, 등장 가능한 캐릭터 ID. 이동 연결은 방향성이 있으며 초기 장소에서 모든 장소에 도달할 수 있어야 함 |
| events.json | 사건 배열: 선행 사건, 발생·완료 조건, 장소/인물, 결과 목록 및 결과별 조건. v1은 비반복 핵심 사건만 지원 |
| endings.json | NORMAL(교제 실패), BAD(이별), HAPPY(약혼) 3종의 대상 캐릭터와 조건 |

## 조건 표현

조건은 임의 Python 코드나 자연어 명령으로 평가하지 않는다. 현재 규격은 `completed_events`, `event_outcomes`, `relationships`로 구성된다. 모든 조건은 AND, 하나의 관계 조건 안의 `statuses`는 OR이다. 범위는 양 끝을 포함한다. 상태 목록이 비어 있으면 상태 제약이 없는 것으로 해석할 예정이며, 엔딩 조건의 대상 캐릭터에는 반드시 적절한 상태 목록이 있어야 한다. 예:

```json
{
  "completed_events": ["event_01"],
  "event_outcomes": [{"event_id":"event_02", "outcome_id":"closer"}],
  "relationships": [{"character_id":"character_01", "min_affection":60, "min_trust":50, "statuses":["FRIENDS", "DATING"]}]
}
```

`event_outcomes`는 지정 사건 완료 및 결과 일치를 요구하는 조건이다. 분기는 사건 결과별 후속 사건의 trigger_conditions로 표현한다. 예시의 event_03은 event_02 결과 closer일 때만 후보가 된다. `event_04`는 두 분기 모두 접근 가능한 후속 사건 예시다. 5단계는 이 데이터를 로딩하고 참조·기본 순환 의존성을 검사할 뿐 실제 조건 평가/우선순위/발생/완료/결과 판정은 아직 구현하지 않았다. 전체 조건 만족 가능성이나 모든 엔딩의 실제 도달 가능성을 증명하는 검사도 아직 없다. 관계 전이 규칙과 동의 절차는 7단계에서 구현할 예정이다.

## 스토리 수정 방법

1. 서버를 종료하고 `test_world/1` 전체를 `test_world/2`로 복사한다.
2. `2/world.json`의 `scenario_version`을 2로 설정한다. `schema_version`은 데이터 규격이 바뀌지 않는 한 1로 유지한다.
3. v2의 캐릭터, 장소, 사건, 엔딩 파일을 수정한다. 참조 ID와 연결 조건도 함께 정리한다.
4. 프로젝트 루트에서 `cd backend`, `python -m app.services.scenario_loader`를 실행한다. 검증 오류가 있으면 경로와 오류를 보고 수정한다.
5. `python -m pytest -q`로 코드 회귀 테스트를 하고 서버를 재시작한다. 기본 제공 test_world 데이터에 의존하는 테스트는 공식 데이터 교체 시 테스트용 fixture와 분리해야 한다. 개발용 데이터는 그대로 유지하는 것을 권장한다.

새 게임은 해당 시나리오의 숫자상 가장 높은 버전을 사용한다. 기존 API 호환을 위해 요청/상태의 `world_id`가 시나리오 ID 역할을 한다. 기존 세션은 저장된 `scenario_version`으로 버전을 선택하며 새 세션은 `scenario_digest`(정규화한 설정의 SHA-256)도 함께 저장한다. 이미 발급된 버전의 의미 있는 변경 또는 삭제는 기존 세션의 상태 조회/새 채팅에서 409 SCENARIO_UNAVAILABLE로 차단한다. 이미 저장된 턴의 재시도 및 LOG 조회는 과거 기록을 반환할 수 있다. JSON 들여쓰기나 키 순서만 바뀐 것은 같은 내용으로 간주한다.

버전이 도입되기 전 1~3단계 세션은 `scenario_version=1`, `scenario_digest=null`로 읽으며 기존 상태와 LOG를 보존한다. 이러한 구형 저장 데이터에는 원래 설정 해시가 없으므로 같은 버전 파일의 변경을 검출하지 못한다. v1의 원본을 보존해야 한다. 실제 새 스토리는 기존 `test_world`를 덮어쓰지 않고 다른 시나리오 ID로 등록하는 것을 권장한다. 자동 저장 데이터 마이그레이션은 제공하지 않는다.

설정은 서버 시작 시 전체 검증 후 메모리로 읽으며 실시간 파일 변경은 반영하지 않는다. 잘못된 등록 설정이 하나라도 있으면 시작을 중단한다. `DUOLINK_SCENARIO_PATH` 환경변수로 시나리오 루트 경로를 별도 지정할 수 있다. 외부 입력으로 직접 파일 경로를 열지 않는다. 아직 편집 GUI, 반복 이벤트, 여러 캐릭터 동시 대화, 실제 자산 존재 검사, 실제 AI 연동은 제공하지 않는다.

## 7.1단계: 결과별 자동 완료 정책

`events.json`의 각 outcome에 선택 항목 `auto_complete_on`을 추가할 수 있다. 허용 값: BOND, HURT, MOVE, CONFESS, BREAKUP, PROPOSE, FINISH. 예: `{"outcome_id":"met","description":"서로 인사를 나눔","auto_complete_on":["BOND"]}`. 결과 자체의 조건과 사건의 완료 조건, 장소 및 캐릭터 조건을 모두 충족해야 하며 해당 행동이 승인되어야 한다. 자동 후보가 둘 이상이면 임의 분기하지 않는다. 필드 미지정 결과는 기존 AI 결과 제안 정책을 유지한다. 기존 파일을 수정하지 말고 새 버전을 만들어 정책을 등록한다. 새 필드가 없는 기존 파일의 해시는 기존 방식과 동일하다. 기존 v1 세션의 사건 판정 정책은 변경되지 않는다. `director_demo/2`의 임시 분기는 첫 만남 BOND, 친분 형성 BOND(closer) 또는 FINISH/HURT(distant), 데이트 BOND, 관계 결정 FINISH/BREAKUP/PROPOSE를 사용한다. 실제 정식 스토리의 조건은 별도로 설계해야 한다.
