# 듀오링크 (DuoLink)

> `backend`의 역할 B 개발은 **R6-HOTFIX4에서 종료·동결 승인**됐습니다. 기술 검증과 실제 사용자117턴 HAPPY 도달·저장은 PASS지만 자유 플레이·전체 제품은 PARTIAL, 최종 사용자 품질·출시 승인은 PENDING입니다. A/B 통합 준비 단계이며 최종 출시와 구분합니다. [현재 상태](docs/PROJECT_STATUS.md)를 확인하세요.

듀오링크는 PC 웹에서 플레이하는 AI 인터랙티브 연애 시뮬레이션입니다. **우리의 마지막 학기**에서 플레이어는 한서윤과 자유롭게 대화하며 팀 프로젝트, 진로 고민, 졸업을 함께 겪습니다. OpenAI API 우선 경로와 별도로 보존한 Ollama 경로에서 생성하는 한국어 대화가 사전에 설계한 이야기와 이어집니다. 두 Provider 사이의 자동 전환은 없습니다.

## 프로젝트 기본 정보

| 항목 | 내용 |
| --- | --- |
| 프로젝트명 | 듀오링크(DuoLink) |
| 개발 기간 | 2026.11.06 ~ 2026.12.11 |
| 소속 | 선문대학교 AI소프트웨어학과 |
| 개발 인원 | 2명 |
| 플랫폼 | PC Web |
| 프로젝트 유형 | SW프로젝트 응용 |

## 개발 목적과 차별점

정해진 선택지 대신 자기 말로 이야기를 진행하는 게임을 만드는 것이 목표입니다. 주요 사건과 엔딩은 사전에 설계하고, 일상 대화와 반응은 Story AI가 제안합니다. 실제 발화와 서로의 동의, 현재 장소, 사건 조건을 서버가 확인한 뒤 게임 상태를 갱신합니다. 장면에 어울리는 대사와 일관된 진행을 함께 구현하기 위한 구조입니다.

## 우리의 마지막 학기

현대 한국 대학교의 4학년 마지막 학기. 교양 수업에서 처음 만난 두 사람이 같은 팀이 되면서 이야기가 시작됩니다. 프로젝트를 준비하고 각자의 진로와 졸업 이후를 고민하는 동안 관계가 달라집니다. 전체 시나리오는 **6개 챕터, 메인 사건 18개, 서브 사건 12개, 주요 장소 8곳**으로 구성되며 NORMAL, BAD, HAPPY 세 엔딩을 지원합니다.

**한서윤**은 시각디자인학과 4학년인 23세 대학생입니다. 책임감 있고 신중하며 브랜드와 콘텐츠 디자인 분야의 진로를 고민합니다. 첫 만남에는 존댓말을 사용하고 관계가 달라지면서 말투도 변합니다. 플레이어는 자신의 이름과 선택 프로필을 설정하고 한국어 자유 채팅으로 행동과 의사를 표현합니다. 캐릭터는 게임 안에서 실제로 알게 된 프로필 정보와 확정된 경험을 기억합니다.

## 주요 기능

| 기능 | 현재 제공 범위 |
| --- | --- |
| 프로필과 자유 채팅 | 이름을 입력하고 전공·희망 진로 등 선택 정보를 설정한 뒤 명시적으로 선택한 OpenAI 또는 Ollama와 대화 |
| 스토리 진행 | 챕터와 사건, 관계의 변화, 상호 동의에 따른 장소 이동, 세 엔딩 |
| Memory | 세션에서 공개된 정보와 확정된 사건·약속의 회상 |
| 저장과 복구 | 새 게임, 대화 LOG, 같은 탭에서 새로고침 후 이어하기, 연결 오류 시 요청 재시도 |
| 개발용 데모 | 기존 `director_demo`를 보존. 최종 스토리와 별개로 게임 API와 엔진 연동을 확인하는 짧은 검증용 시나리오 |

## 시스템 아키텍처

```mermaid
flowchart LR
    WEB["React · 프로필, 자유 채팅, LOG"] <-->|게임 API| API["FastAPI · 세션 및 턴 처리"]
    API --> TURN["FinalTurnProcessor"]
    GAME_DB["게임 SQLite · 상태, 대화, 요청 결과"] -->|세션 상태와 기억| API
    TURN -->|회상 질문만 있는 경우| RECALL["Memory · 확정 기록으로 직접 응답"]
    TURN -->|일반 대화 또는 행동| AI["Story AI · OpenAI / Ollama"]
    AI --> RESOLVER["Action Resolver · 발화와 문맥 검증"]
    RESOLVER --> DIRECTOR["Game Director · 동의와 상태 변경 승인"]
    DIRECTOR --> SAVE["턴 저장 · 대화, 상태 버전, 요청 결과"]
    DIRECTOR --> NARRATION["Narration · 승인된 사실의 상황 묘사"]
    NARRATION --> SAVE
    RECALL --> SAVE
    SAVE --> GAME_DB
    API --- MEDIA["미디어 및 음성 API 기반"]
    MEDIA --> MEDIA_DB["별도 미디어 SQLite"]
```

회상 질문만 처리하는 턴은 Story AI를 호출하지 않습니다. 대화 로그, 상태 버전과 요청 결과는 기록하되 관계 점수나 사건 진행은 바뀌지 않습니다. 기억 질문에 행동이 섞인 경우 행동은 일반 모델·검증 경로를 거칩니다. 두 경로 모두 턴을 SQLite 트랜잭션으로 저장하고 FastAPI가 결과를 웹에 돌려줍니다.

## 기술 스택

- **게임 서버** — Python, FastAPI, Pydantic, SQLite
- **웹** — React, TypeScript, Vite, Zod
- **Story AI** — OpenAI Responses API (`gpt-6.1-terra` / `low`) 우선 경로, 별도 로컬 Ollama (`qwen3.5:9b`, Q4_K_M) 보존. 자동 전환 없음
- **미디어·인증·음성 기반** — Image Manager, ComfyUI 워크플로, Firebase, Voice API와 worker
- **검증** — pytest, Vitest, Playwright

## 디렉터리 구조

```text
backend/          FastAPI 앱, 게임 엔진 및 API 시험
frontend/         React 게임과 미디어·관리 화면
game_data/        최종 시나리오와 기존 데모 데이터
contracts/        게임·장면·미디어·음성 계약
tools/            로컬 실행과 격리 검증 도구
workflows/        ComfyUI 워크플로
infrastructure/   인프라 설정
voice-engine/     별도 음성 실행 환경
docs/             프로젝트 문서와 개발 안내
experiments/      개발 체크포인트
```

## 설치 환경과 실행 방법

### 준비

검증에 사용한 환경은 Windows PowerShell, Python **3.13.2**, Node.js **24.15.0**입니다. 프런트엔드의 Node 지원 범위는 `>=24.15.0 <25`입니다. 아래 S3 로컬 모델 실행에는 별도로 실행 중인 Ollama와 이미 설치된 `qwen3.5:9b` 모델이 필요합니다. 현재 역할 B 동결본은 아래 OpenAI 실행 절을 우선 사용합니다. `ollama list`로 설치된 모델을 확인할 수 있습니다. 로컬 모델은 RTX 3060 12GB에서 검증했으며 최소 요구 사양은 별도로 확인되지 않았습니다.

S3는 기존에 설치된 의존성을 사용했습니다. 아래 명령은 새 전용 환경에서 lock 파일로 의존성을 준비하는 예시이며, S3에서 신규 설치로 재현하지는 않았습니다.

```powershell
uv sync --frozen --python 3.13.2 --project backend
Push-Location frontend
npm ci
Pop-Location
```

### 1. Backend 실행

저장소 루트에서 실행합니다. `DUOLINK_PYTHON`에는 Backend 의존성이 설치된 Python 실행 파일을 지정합니다. 아래 런처는 격리된 저장 경로를 사용하며 최종 게임 API와 실제 Ollama 모드를 활성화합니다.

#### 처음 실행할 때 — 새 runtime 만들기

```powershell
$env:DUOLINK_PYTHON = '<설치된 Backend Python 실행 파일 경로>'
$env:DUOLINK_RUNTIME = Join-Path $env:LOCALAPPDATA ('DuoLink/play-' + [guid]::NewGuid())
Write-Output $env:DUOLINK_RUNTIME
& $env:DUOLINK_PYTHON -B tools/serve_final_story.py --runtime $env:DUOLINK_RUNTIME --port 8000
```

기존 설치 환경과 별도 runtime을 사용한 런처 기동은 S3에서 검증했습니다. 런처가 저장소 밖의 runtime 디렉터리를 준비합니다. 저장이 시작되면 게임 DB(`game.sqlite3`)와 미디어 DB(`media.sqlite3`)가 그 아래에 분리됩니다. 나중에 이어하기 위해 출력된 경로를 기록하세요.

#### 이어서 실행할 때 — 기존 runtime 사용하기

```powershell
$env:DUOLINK_PYTHON = '<설치된 Backend Python 실행 파일 경로>'
$env:DUOLINK_RUNTIME = '<처음 실행 시 기록한 플레이용 runtime 디렉터리>'
if (-not (Test-Path -LiteralPath (Join-Path $env:DUOLINK_RUNTIME 'game.sqlite3') -PathType Leaf)) {
    throw '이 경로에 기존 게임 저장 파일이 없습니다.'
}
& $env:DUOLINK_PYTHON -B tools/serve_final_story.py --runtime $env:DUOLINK_RUNTIME --port 8000
```

`--runtime`에는 이전 플레이의 디렉터리를 넣습니다. 기존 사용자 DB 파일을 직접 지정하지 마세요. Backend를 다시 실행한 뒤 Frontend도 같은 주소에서 열고, 게임 세션 정보가 남아 있는 브라우저 탭에서 이어합니다. 일반 대화와 행동 턴은 실제 Ollama를 사용하며 호출 실패 시 모의 응답으로 전환하지 않습니다. 팀 검증의 GPU 사용 절차는 [AGENTS.md](AGENTS.md)를 따릅니다.

### 2. Frontend 실행

별도 PowerShell을 저장소 루트에서 열고 실행합니다. S3 브라우저 시험에서 사용한 로컬 Vite 실행 방식입니다.

```powershell
Set-Location frontend
$env:DUOLINK_NODE = '<설치된 Node.js 실행 파일 경로>'
$env:VITE_GAME_API_MODE = 'backend'
$env:DUOLINK_API_TARGET = 'http://127.0.0.1:8000'
Remove-Item Env:VITE_AUTH_MODE -ErrorAction SilentlyContinue
& $env:DUOLINK_NODE node_modules/vite/bin/vite.js --host 127.0.0.1 --port 5173 --strictPort
```

[최종 게임 열기](http://127.0.0.1:5173/)에서 이름을 입력하고 게임을 시작하세요. [개발용 데모 열기](http://127.0.0.1:5173/?scenario=director_demo)로 기존 데모도 실행할 수 있습니다. 이어하기는 같은 runtime과 세션 정보가 남아 있는 브라우저 탭을 사용합니다. 새 탭에서 세션을 자동으로 가져오거나 계정에 영구 저장하는 기능은 후속 범위입니다. 서버는 각각 실행한 PowerShell에서 `Ctrl+C`로 종료합니다.

## 개발 현황과 검증 결과

### 역할 B 동결본 — OpenAI 실행

역할 B 단독 개발은 R6-HOTFIX4에서 종료됐고 사용자가 backend 보존·Commit/Push를 승인했습니다. **Backend1,892개, Frontend271개·타입 검사·빌드 PASS**를 제품 소스 동일성 확인 후 재사용합니다. 실제 사용자는 최초 R6부터 HOTFIX4까지 같은 세션을 이어117턴 HAPPY에 도달했고 E01–E18·약혼·엔딩·대화·Narration 저장을 확인했습니다. HOTFIX4 단일 후보로 처음부터 완주한 시험은 아닙니다. 이전 cycle42의 NORMAL26/BAD19는 역사적 성공이며 최신 후보의 새 완주로 계산하지 않습니다. 현재 엔딩 화면 재접속·종료 후 차단의 새 브라우저 검증도 수행하지 않았습니다. 자유 플레이·전체 제품은 **PARTIAL**, 최종 사용자 품질·출시 승인은 **PENDING**입니다. 정확한 결과는 [현재 상태](docs/PROJECT_STATUS.md)를 확인하세요.

기존 Backend Python·Node·Frontend 의존성이 설치된 환경에서 저장소 루트의 PowerShell로 실행합니다. 런처는 기존 설치를 참조하며 설치·모델 다운로드를 하지 않습니다. 다른 환경에서는 `-PythonExe`, `-NodeExe`, `-Dependencies`에 기존 설치 경로를 지정합니다.

```powershell
# 최초 실행: 새 수동 플레이 runtime 생성, API 키는 숨김 입력
.\tools\start_openai_story.ps1 -DebugTurns

# 이어하기: 이전 실행에서 표시된 runtime과 같은 브라우저 탭 사용
.\tools\start_openai_story.ps1 -Runtime '<이전 OpenAI 플레이 runtime>' -DebugTurns
```

기본 Backend는 `http://127.0.0.1:8000`, React는 `http://127.0.0.1:5173/`입니다. 실제 READY 출력을 우선하세요. 일반 대화와 추천 요청에는 실제 API 비용이 발생합니다. 키는 Backend 프로세스에만 전달하고 채팅·소스·Git·Frontend·로그에 넣지 않습니다. 서버 시작 자체로 유료 인증 시험이나 모델 호출을 하지 않으며 Mock 또는 Ollama로 자동 전환하지 않습니다.

최근 이력은 기본 12턴이고 확정된 역할·주제·공개 정보·약속은 별도 문맥으로 유지합니다. OpenAI 기본 context16384/output2048/timeout60초를 사용합니다. 명확한 직접 회상은 GPT를 호출하지 않으며, 일반 턴은 기본1회·필요한 대사 보완을 포함해 최대2회입니다. 모델 보완의 새 action은 상태에 적용하지 않습니다. `store=false`를 사용하고 세션 토큰·DB 전체·환경변수는 모델에 전달하지 않습니다.

진단을 켜면 runtime의 턴 로그에 합성/사용자 입력·대사·상태·usage가 기록될 수 있으므로 비공개로 보관하세요. 기존 사용자 runtime을 새 자동 검증에 재사용하지 않습니다. 새로고침 후 같은 탭의 이어하기를 사용하고, 미확정 요청은 동일 요청 복구로 확인합니다. Firebase 계정 기반 영구 저장은 후속 범위입니다. `Ctrl+C`는 이 런처가 시작한 서버만 정상 종료합니다.

이번 R6 검증에서는 Vite 개발 프로세스의 비정상 종료를 보존한 뒤, 같은 React 소스를 production build와 격리 정적 proxy로 시험했습니다. 제품 런처가 정적 실행으로 바뀐 것은 아닙니다. 동일한 개발 서버 오류가 사용자 환경에서도 발생하면 로그를 보존해 추가 진단해야 합니다. 설치·의존성·사용자 프로그램을 임의로 변경하지 않습니다.

**S3는 `integration/duolink`에 반영됐으며 PR #1로 develop에 병합됐습니다.** 아래는 S3 당시 결과이며 현재 역할 B 동결본의 검증과 구분합니다.

| 검증 | S3 결과 |
| --- | --- |
| Backend | 최종 Memory 보완에서 **961개 통과**. 기존 시험 928개를 포함하고 신규 시험 33개를 추가 |
| Frontend | 앞선 보완에서 **255개 통과**. 최종 릴리스는 Frontend 파일 동일성을 확인해 시험·TypeScript·빌드 결과 재사용 |
| 실제 Ollama와 게임 API | S3의 앞선 검증에서 정상 HTTP 턴으로 NORMAL 30턴, BAD 23턴, HAPPY 60턴 완주 |
| 실제 React와 Ollama | 브라우저 입력으로 같은 세션에서 HAPPY 73턴 완주. Memory 보완 후에는 같은 세션의 59턴 체크포인트에서 후반 22턴과 HAPPY 종료를 다시 검증 |

Image Manager와 자산 승인 기능, ComfyUI 계약, Firebase 로그인 화면, Voice API와 worker 기반이 있습니다. 최종 게임의 장면은 현재 임시 표시를 사용합니다. 승인 이미지와 실제 음성의 연결, Firebase 계정과 게임 세션 소유권 연결, 운영 서비스 검증은 후속 범위입니다. 자세한 검증과 판정 이력은 [현재 상태](docs/PROJECT_STATUS.md)와 [개발 이력](docs/DEVELOPMENT_HISTORY.md)에 기록합니다.

## 향후 개발 계획

S4 이후 역할·주제·일정·활동·Memory·Narration·이동 및 사건 검증을 보완하고 HOTFIX4에서 역할 B 개발을 동결했습니다. 실제 HAPPY 도달에도 미래 합의·청혼의 특정 표현 의존성, 미래 의사의 회상 오분류, 일부 이동·일반 사건의 반복 입력, NPC 수락 대사와 실제 승인 상태의 불일치가 남습니다. S3 기술 검증과 과거 실패 이력을 보존하며 최신 NORMAL/BAD·단일 후보 전체 자유 플레이 및 최종 사용자 품질 승인은 미완료입니다.

다음은 별도 승인된 A/B 통합입니다. 향후 `integration/final`에서 역할 A 최종 frontend와 Narration·LOG·CHARACTER TTS·Firebase 소유권·이미지/CG 계약 및 실제 실행을 확인할 예정입니다. 이번 backend 동결에서 통합·PR·병합이나 HOTFIX5를 자동 시작하지 않습니다.

기존 후속 계획에는 D2/D3 이미지 생성 환경 검증, 9.5 최종 게임 이미지 연동, 9.6 인증·음성 연동, 10 최종 검증과 제출이 포함됩니다. [개발 계획](docs/DEVELOPMENT_PLAN.md)

### 역할 B 동결본의 추천·Narration·안전성

입력창 왼쪽 `+`로 추천 대사 3개를 요청하고 새로고침·선택·수정한 뒤 직접 보냅니다. 추천 생성이나 선택만으로 LOG·Memory·점수·state_version은 변하지 않습니다. 캐시·동시 요청·오래된 응답 폐기 및 생성 한도를 유지합니다. 이 한도는 API 계정의 청구 한도가 아닙니다.

현재 후보는 캐릭터 대사와 별도로 승인된 활동·이동·주요 장면의 상황 묘사를 표시합니다. LOG와 이어하기는 서버 순서를 보존하고 캐릭터 TTS에는 CHARACTER 대사만 전달합니다. 실제 Narration 음성이나 이미지·CG 통합을 완료한 것은 아닙니다.

기본 API39개, final opt-in41개, 추천 opt-in42개를 유지하고 `DUOLINK_NARRATION=1`이면 인증된 timeline 조회가 추가됩니다. 웹은 `VITE_STORY_NARRATION=1`로 이를 사용하며 OpenAI 런처가 두 설정을 전달합니다. 이전 PLAYER/CHARACTER 메시지 계약은 유지합니다. 실제 사용자 DB migration은 이번 개발에서 수행하지 않았습니다.

Moderation 장애 시 미검증 출력과 연결 상태를 저장하지 않습니다. 로컬 필터·실제 Moderation은 별도 경로이며 정상 대화 과잉 차단 가능성이 남아 있습니다. 공식 등급분류나 모든 공격 방어를 보장하지 않습니다. 역할 A 이미지·음성·Firebase의 독립 생성/인증 경계는 후속 통합 검증 대상입니다.

## 팀과 역할 분담

- **김준혁 (역할 A)** — 캐릭터와 웹의 시각 디자인, 이미지 자산, Image Manager·ComfyUI, 미디어 관리자, Firebase 인증, Voice AI·TTS
- **이찬호 (역할 B)** — 시나리오와 게임 엔진, Story AI·Action Resolver·Game Director·Memory, 게임 API와 저장, 게임 화면 연동과 제품 통합

## 관련 개발 문서

- [프로젝트 개요](docs/PROJECT_OVERVIEW.md) · [현재 상태](docs/PROJECT_STATUS.md) · [개발 계획](docs/DEVELOPMENT_PLAN.md) · [개발 이력](docs/DEVELOPMENT_HISTORY.md)
- [개발 작업 규칙](AGENTS.md) · [Backend 실행과 검증](backend/README.md) · [로컬 게임 연결](docs/FRONTEND_BACKEND_LOCAL.md) · [통합 인계](docs/INTEGRATION_HANDOFF.md)
- [게임 API](docs/API_CONTRACT.md) · [장면 계약](contracts/scene.md) · [미디어 API](contracts/media-api.md) · [음성 API](contracts/voice-api.md) · [음성 엔진](voice-engine/README.md)

### 최신 개발 후보 확인

R4의 실제 세 엔딩 성공과 R5의 자유 진행 실패를 역사적 기록으로 보존합니다. R6의 최종 판정은 새 후보 자체의 실제 검증 결과로 구분하며 사용자 직접 플레이 승인은 별도입니다. 현재 시험 결과, 대화 품질 제한과 후속 범위는 [PROJECT_STATUS](docs/PROJECT_STATUS.md)의 최신 후보 항목을 확인하세요. 과거 단계의 미실행 표기는 해당 시점의 기록입니다.

### 공략 없는 플레이 기록 준비

실제 모델 호출 없이 새 비공개 기록 공간만 준비할 수 있습니다. 기존 설치 Python으로 저장소 루트에서 실행합니다.

```powershell
& $env:DUOLINK_PYTHON -B tools/validation/record_free_play.py --output .local/free-play-new-run
```

새 경로를 사용하며 기존 출력은 덮어쓰지 않습니다. 이 도구는 서버·브라우저·Mock 게임을 실행하지 않고 키도 받지 않습니다. 실제 게임 실행과 유료 전송은 별도 승인 이후 기존 OpenAI 런처로 시작합니다. 기록자에게는 일반 화면과 대화만 제공하고 내부 사건 조건이나 성공 스크립트를 주지 않습니다. `--record`는 사용자에게 보인 입력·대사를 직접 기록하는 로컬 일지 기능입니다.
