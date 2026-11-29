# DuoLink Backend — 1~5단계

FastAPI 기반 개발 서버, SQLite 게임 상태 저장 및 Mock 채팅 API를 구현했다. 5단계의 버전별 JSON 시나리오 로더를 연결했다. 실제 LLM·Game Director·정식 시나리오는 미구현이다.

## 실행 (Windows PowerShell, 프로젝트 루트 기준)

기존 `.venv`를 보존한다. 가상환경이 없는 경우에만 `cd backend` 후 `py -3 -m venv .venv`로 생성한다. Python 3.11 이상을 권장하며 본 코드의 검증 환경은 Python 3.13.5이다.

```powershell
cd backend
.\.venv\Scripts\python.exe -m pip --version
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m app.services.scenario_loader
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload
```

- Health: http://127.0.0.1:8000/api/health
- Swagger: http://127.0.0.1:8000/docs
- DB 기본 위치: `backend/data/duolink.sqlite3` (서버 시작 시 자동 생성).
- `DUOLINK_DB_PATH` 환경변수로 DB 경로 변경 가능. 기존 DB 삭제 금지.
- `DUOLINK_CORS_ORIGINS` 기본값: `http://localhost:5173,http://127.0.0.1:5173`. `.env.example`은 설정 참고용으로 자동 로드되지 않는다. PowerShell `$env:DUOLINK_CORS_ORIGINS = 'http://localhost:5173'`처럼 설정 후 실행한다. 외부 공개 배포용 보안 구성은 아직 완료되지 않았다.

## Swagger 사용 순서

1. `POST /api/sessions` → Try it out → `{}` → Execute.
2. 생성된 `state.session_id`와 `session_token` 확인. Swagger 상단 Authorize에 토큰 원문만 입력한다(Bearer 접두사는 Swagger가 붙임).
3. `POST /api/sessions/{session_id}/turns`에 ID 및 `{"request_id":"turn_0001","expected_state_version":0,"message":"안녕?"}` 입력.
4. 응답의 버전이 1이고 메시지 두 건이 반환되는지 확인한다.
5. `GET /api/sessions/{session_id}`와 `GET /api/sessions/{session_id}/messages`로 상태 및 LOG를 조회한다.
6. 새 턴은 고유 요청 ID와 최신 버전을 사용한다. 기존 턴의 재시도는 원래 요청을 그대로 사용한다.

상세 계약은 `../docs/API_CONTRACT.md`, 설정 편집 방법은 `../docs/SCENARIO_GUIDE.md` 참조.

## 파일 구성

- `app/main.py`: 앱 팩토리, 수명주기, CORS, API 등록.
- `app/config.py`: DB 경로 및 CORS 설정.
- `app/database/store.py`: 세션 접근 검사, SQLite, 원자적 저장, 중복·충돌 검사.
- `app/database/initial.py`: 구형 2/3단계 테스트용 초기 상태.
- `app/schemas/`: Pydantic 검증 모델.
- `app/api/sessions.py`: 게임 세션, 채팅, LOG API.
- `app/api/errors.py`: 공통 오류 형식 및 DB 예외 처리.
- `app/services/mock_turn.py`: 임시 응답과 상태 버전 증가. 장소·사건·관계 변경 없음.
- `tests/test_stage1.py`, `test_stage2.py`, `test_stage3.py`: 기존 자동 테스트 40개.
- `tests/test_stage5.py`: 시나리오 설정 및 버전 호환 시험 26개.
- `app/services/scenario_loader.py`, `app/schemas/scenario.py`: 설정 로딩 및 검증.
- `../game_data/scenarios/`: 버전별 시나리오 데이터.

## 개발 상태

1~3단계 코드 및 자동 테스트 완료(제공 환경 기준). Windows 및 역할 A 실연동 확인 필요. 4단계에서 Qwen3.5 9B 초기 모델을 선정했고, 5단계 설정 관리 구현을 완료했다. 이후 6단계에 Provider·기억, 7단계에 Director MVP를 추가했다. 아래 단계별 실행 지침을 참고한다. 모델 파일, DB, 가상환경 및 API 키를 Git에 올리지 않는다.

## 6단계: 실제 Story AI 실행 (Ollama)

일반 실행/pytest 기본값은 Mock 모드다. Ollama가 Windows에서 실행 중이고 `ollama list`에 `qwen3.5:9b`가 있으면 다음과 같이 실제 모델을 시험한다. 프로젝트 루트가 아니라 `backend`에서 실행한다.

```powershell
python -m pytest -q
python -m app.services.story_smoke --quick
python -m app.services.story_smoke
```

시험은 임시 SQLite 파일에서 새 게임을 생성하고 실제 Ollama API에 연결한다. 기존 저장 게임은 변경하지 않는다. `data/story_smoke_result.json`에 응답, 시간, 저장 기억과 API 검증 결과를 기록한다. `--quick`은 4턴, 전체는 14턴이며 한국어 품질/기억의 정확성은 별도 검토한다.

실제 서버 실행:

```powershell
$env:DUOLINK_STORY_MODE = "ollama"
$env:DUOLINK_OLLAMA_MODEL = "qwen3.5:9b"
python -m uvicorn app.main:app --reload
```

Swagger (`http://127.0.0.1:8000/docs`)에서 POST `/api/sessions`를 실행하고 응답의 `session_token`을 Authorize에 입력(접두어 Bearer 없이 토큰만)한다. 이후 `/api/sessions/{session_id}/turns`에 `request_id`, `expected_state_version`, `message`를 보낸다. 게임 상태·LOG API는 이전과 동일하다. 테스트 서버는 로컬에서만 실행한다.

Mock으로 돌아가려면 서버를 종료한 뒤 `$env:DUOLINK_STORY_MODE = "mock"`을 설정하고 재실행한다. Ollama의 실패를 Mock 응답으로 자동 대체하지 않는다. `DUOLINK_OLLAMA_CONTEXT` 기본 4096, `DUOLINK_OLLAMA_TIMEOUT` 기본 60초. 단일 프로세스에서 동시 AI 요청은 하나만 처리하고 다른 요청은 503을 반환한다. `.env.example`은 예시이며 자동 로드되지 않는다.

6단계에서는 의도/반응/감정은 내부에서 검증하지만 게임의 장면·호감도·관계·사건·엔딩에는 반영하지 않는다. 상태 버전만 증가한다. 명시적인 이름·취향·시험 시간 등 일부 문장 패턴만 기억으로 추출한다. 기억은 현재 세션/캐릭터에 한정하고 원문과 출처 메시지 ID를 저장한다. 긴 문맥은 제한되며, 핵심 설정과 새 입력이 보수적 문맥 예산을 초과할 경우 422로 거절한다. 설정을 줄이거나 문맥 길이를 조정할 수 있다(실제 VRAM 측정 필요). 실제 모델의 답변 품질 및 프롬프트 준수 여부는 규격 검사만으로 보장하지 않는다.

## 7단계: Game Director + 기억 보완

기존 `mock` 및 `ollama` 모드는 1~6단계와 동일하게 유지한다. 실제 상태 변경을 시험하려면 `director` 모드를 명시적으로 선택한다. 기존 `test_world/1` 파일과 DB 저장 형식은 변경하지 않았다. 검증용 시나리오 `director_demo`(7.1부터 최신 v2)를 사용하면 친분·데이트·관계 결정의 추가 조건을 시험할 수 있다.

```powershell
python -m app.services.scenario_loader
python -m pytest -q
python -m app.services.director_smoke
```

실제 Ollama를 사용하는 14턴 시험이다. 임시 DB만 사용하며 `data/director_smoke_result.json`에 저장한다. `integration_passed`는 API/버전/중복/기억/금지 이동 검사 결과이며, `movement_exercised`는 모델이 실제로 합의와 이동을 제안해 승인되었는지를 나타낸다. 모델이 제안을 거절하면 이동 시험이 성립하지 않을 수 있다. 실제 모델 결과는 개발 PC에서 확인해야 한다.

```powershell
$env:DUOLINK_STORY_MODE = "director"
python -m uvicorn app.main:app --reload
```

Swagger에서 새 세션 요청: `{"world_id":"director_demo"}`. Bearer 인증과 기존 턴 요청 필드는 그대로 사용한다. 새 턴마다 최신 `state_version`과 고유 `request_id`를 사용한다. 호감도/신뢰도와 대기 행동은 GET 세션 API에서 확인한다. 이전 `ollama` 모드로 되돌릴 때는 별도 테스트 세션 사용을 권장한다(진행 중 동일 세션의 실행 모드를 바꾸면 규칙이 달라질 수 있음).

지원 행동의 예시는 `../docs/STAGE7_REPORT.md` 참조. 자유 대화는 그대로 가능하나 상태 변경은 모델 제안, 명시적 발화, 등록 규칙이 모두 충족되는 범위에서만 승인한다. 실제 자연어 전반의 의미 판단, 날짜별 약속 관리, 반복 가능한 부가 사건, 여러 캐릭터 동시 상호작용은 미완성이다.

## 7.1단계: Director 진행 및 대사 보완

서버 종료 후 누적 ZIP을 기존 프로젝트에 덮어쓴다. `director_demo/1`, `test_world/1`, DB, 가상환경은 보존한다. 새 게임은 `director_demo/2`를 사용한다. 기존 v1 세션은 v1의 사건 판정 정책을 계속 사용하므로 이번 진행 시험은 새 세션에서 수행한다.

```powershell
python -m app.services.scenario_loader
python -m pytest -q
python -m app.services.director_smoke --progress --output data/director_smoke_v71_result.json
```

`--progress`는 19턴 시험이며 원래 14턴 시험도 지원한다. 임시 DB만 사용한다. `integration_passed`와 `progress_passed`는 별개다. 실제 AI가 제안을 거절하면 이동/진행이 미검증으로 남을 수 있으며 수락을 강제하지 않는다. `director_trace`는 AI의 구조화된 제안(대사 제외), Director 판정 이유, 언어 재시도 여부를 기록한다. 서버 실행 중 내부 판단을 콘솔에 보려면 `--log-level debug` 대신 Python 애플리케이션 로거 `app.services.game_director`, `app.services.director_turn`의 DEBUG 레벨을 별도 설정해야 한다. 일반 실행에서 원문 제안이나 인증 토큰을 추가 공개하지 않는다.

최근 대화 6턴 이내의 같은 인사/감사 또는 같은 긍정 표현에 점수 추가를 제한한다. 전체 게임의 점수 악용을 완전히 방지하지는 않는다. 중국어/일본어 문자 혼입 또는 한글 없는 대사는 1회 재생성하고 다시 실패하면 안전한 대사로 대체한다. 이 검사는 한국어 자연스러움이나 의미 전체를 보장하지 않는다. 자세한 내용은 `../docs/STAGE71_REPORT.md`.

## 7.2단계: Action Resolver 및 실제 진행 재검증

7.1 Windows 인코딩 패치를 포함한다. 기존 시나리오 JSON과 DB 스키마, 공개 API는 변경하지 않는다. `director` 모드에서만 적용된다.

```powershell
python -m pytest -q
python -m app.services.director_smoke --progress --output data/director_smoke_v72_result.json
```

189개 자동 테스트는 개발 환경에서 통과했다. Windows 및 실제 Ollama 검증은 별도이다. `director_trace`에 `raw_action`, `raw_player_intent`, 보정 결과 및 `resolution`이 기록된다. 명확한 지원 표현만 보정하며 모순되는 대상 ID나 안전 규칙은 우회하지 않는다. 캐릭터의 거절·보류를 수락으로 변경하지 않는다. 이동에는 기존의 대상·경로·동의 검증이 필요하다. 진행 시험의 `initial_bond_awarded`와 `repeat_guard_exercised`는 최초 점수 반영과 실제 반복 차단을 구분한다. `progress_passed`는 19턴 시험에서 사건 01~03 완료, 실제 이동, 반복 제한 검증을 모두 요구한다. 자연어 전반의 의미 이해 또는 실제 모델의 성공을 보장하지 않는다. 자세한 내용은 `../docs/STAGE72_REPORT.md`.

## 8단계: 백엔드 통합 및 대화 품질 보완

기존 7.2 시나리오 및 API, SQLite 스키마를 그대로 사용한다. `director` 모드에서 관계 단계의 `speech_style`을 프롬프트와 기억 조회에 적용한다. 친근한 반말 설정에서는 제한된 어미와 고정 결과 대사도 보정한다. 일반 생성 대사의 최근 3개 캐릭터 발화와 긴 완전 중복이 발견되면 최대 1회 재생성한다(한글 문자 검사 재시도와 합쳐 추가 호출은 최대 1회). 재생성의 행동/동의/감정 제안은 폐기한다. 실패하면 이미 검증된 기존 대사를 유지한다. 모든 반말/존댓말 또는 의미적 반복을 자동 판정하지는 못한다.

```powershell
python -m pytest -q
python -m app.services.director_smoke --progress --output data/director_smoke_v8_result.json
python -m app.services.ending_smoke --ending all --output data/ending_smoke_v8_result.json
```

실제 Ollama 시험은 임시 DB로만 진행한다. 두 번째 명령은 기존 19턴 진행 시험, 세 번째는 엔딩별 새 게임을 만들어 NORMAL(12턴), BAD(15턴), HAPPY(20턴) 경로를 시험한다. 경로가 중단되면 더 짧을 수 있다. 이동 약속 이후 같은 DB로 앱을 재생성하고 상태/LOG/기억/중복 재전송을 확인한다. 고백과 프로포즈에는 기존 점수 조건과 모델의 ACCEPT가 필요하며 거절을 강제로 수락으로 변경하지 않는다. 종료 후 신규 턴은 409, 마지막 요청 재전송은 기존 결과를 반환해야 한다. 엔딩 보고서 `status`: `passed`=실제 해당 엔딩 도달 및 불변조건 통과, `not_exercised`=조건 또는 수락 부족으로 미도달, `error`=HTTP/검증 오류. 종료 코드 0=선택 경로 성공, 2=미도달, 1=오류. `--ending NORMAL`, `--ending BAD`, `--ending HAPPY`로 개별 경로만 재시험 가능하며 각각 다른 출력 파일명을 사용한다. `all_endings_passed`는 세 경로를 함께 실행하고 모두 성공한 경우만 true이다. 보고서에는 토큰을 저장하지 않는다.

모의 HTTP 응답으로 213개 자동 테스트 통과. 실제 Qwen 응답과 Windows는 별도 검증 필요. `../docs/STAGE8_REPORT.md`, `../docs/FRONTEND_HANDOFF.md` 참조. 역할 A의 코드, CG/TTS 계약, 원격 GitHub는 수정하지 않는다.

## 8.1단계 — 실제 실패 회귀 및 대사 품질

8단계 실제 로그에서 발견한 장소 ID 누락 및 관계 결정 오분류를 보완했다. 기존 API/DB/시나리오를 유지한다. `docs/STAGE81_REPORT.md`에 변경 사항, 자동 시험 및 Windows 실제 모델 검증 절차를 기록했다.

```powershell
python -m app.services.scenario_loader
python -m pytest -q
python -m app.services.director_smoke --progress --output data/director_smoke_v81_result.json
python -m app.services.ending_smoke --ending all --output data/ending_smoke_v81_result.json
```

`director_smoke`의 종료 코드 0은 기존과 같이 통합 시험 통과를 의미하므로 `progress_passed`도 반드시 확인한다. `ending_smoke`는 기존 종료 코드 0/1/2 및 CLI 옵션을 유지한다. 8.1 보고서에는 `raw_target_id`, `dialogue_quality`, `dialogue_quality_summary`, 미도달 시 `reason_code` 등이 추가된다. 품질 검사는 제한적인 휴리스틱이며 실제 대사를 직접 검토해야 한다. 실제 Qwen 시험은 별도이며 수락을 강제하지 않는다.
