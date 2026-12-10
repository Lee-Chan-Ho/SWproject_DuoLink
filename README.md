# 듀오링크 (DuoLink)

듀오링크는 PC 웹에서 플레이하는 AI 인터랙티브 연애 시뮬레이션입니다. **우리의 마지막 학기**에서 플레이어는 한서윤과 자유롭게 대화하며 팀 프로젝트, 진로 고민, 졸업을 함께 겪습니다. Ollama로 생성한 한국어 대화와 사전에 설계한 이야기가 한 게임에서 이어집니다.

최종 스토리의 Firestore 이미지 조회와 Ollama·ComfyUI 실행 방식은 [A 파트 시나리오 이미지 인계](docs/a-story-artwork-handoff.md)에 정리했다.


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
| 프로필과 자유 채팅 | 이름을 입력하고 전공·희망 진로 등 선택 정보를 설정한 뒤 실제 Ollama와 대화 |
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
    TURN -->|일반 대화 또는 행동| AI["Story AI · Ollama"]
    AI --> RESOLVER["Action Resolver · 발화와 문맥 검증"]
    RESOLVER --> DIRECTOR["Game Director · 동의와 상태 변경 승인"]
    DIRECTOR --> SAVE["턴 저장 · 대화, 상태 버전, 요청 결과"]
    RECALL --> SAVE
    SAVE --> GAME_DB
    API --- MEDIA["미디어 및 음성 API 기반"]
    MEDIA --> MEDIA_DB["별도 미디어 SQLite"]
```

회상 질문만 처리하는 턴은 Story AI를 호출하지 않습니다. 대화 로그, 상태 버전과 요청 결과는 기록하되 관계 점수나 사건 진행은 바뀌지 않습니다. 기억 질문에 행동이 섞인 경우 행동은 일반 모델·검증 경로를 거칩니다. 두 경로 모두 턴을 SQLite 트랜잭션으로 저장하고 FastAPI가 결과를 웹에 돌려줍니다.

## 기술 스택

- **게임 서버** — Python, FastAPI, Pydantic, SQLite
- **웹** — React, TypeScript, Vite, Zod
- **Story AI** — 로컬 Ollama, 검증 모델 `qwen3.5:9b` (Q4_K_M)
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

### Firebase 시연

`frontend` 브랜치의 저장소 루트에 시연용 전체 코드가 있습니다. 두 PowerShell 창을 이 저장소 루트에서 엽니다. Firebase 서비스 계정과 OpenAI 키는 저장소 밖에 보관합니다.

백엔드 창에서는 아래 경로를 실제 파일 위치로 바꿔 실행합니다. `--signup-policy signup-ko-v2`를 지정하면 개인정보 필수 동의와 업데이트 이메일 선택 동의를 받는 회원가입을 활성화합니다.

```powershell
$env:DUOLINK_FIREBASE_PROJECT_ID = 'duolink-jun'
$env:GOOGLE_APPLICATION_CREDENTIALS = (Resolve-Path -LiteralPath '<Firebase 서비스 계정 JSON 경로>').Path
$env:DUOLINK_STORY_ARTWORK_PROJECT = $env:DUOLINK_FIREBASE_PROJECT_ID
$env:DUOLINK_STORY_ARTWORK_KEY = $env:GOOGLE_APPLICATION_CREDENTIALS
& '.\backend\.venv\Scripts\python.exe' -X utf8 '.\tools\serve_final_story.py' --runtime '.\.local\firebase-final-demo' --port 8014 --firebase-game --signup-policy signup-ko-v2 --story-artwork --local-voice --openai-key-file '<OpenAI 키 파일 경로>'
```

`--local-voice`는 설치된 Qwen3-TTS와 로컬 V1·V2 자산을 사용합니다. [독립 음성 엔진 설정](voice-engine/README.md)에서 준비 사항을 확인할 수 있습니다. `--openai-key-file`로 시작하면 실제 대사 생성에 OpenAI API가 사용됩니다.

새 runtime에서 기존 첫인사를 쓰려면 `--voice-pack '<기존 runtime>\voice\approved-heroine'`를 붙입니다. 이 폴더에는 `approved_voice.json`과 승인된 WAV가 있어야 합니다. 같은 runtime을 쓰면 `voice/approved-heroine`의 승인 음원을 자동으로 찾습니다. 게시된 Firestore 음원은 `--shared-story-voice`로 연결합니다.

한서윤 대사는 원문과 일치하는 승인 음원을 먼저 사용합니다. 일치하는 음원이 없으면 V2로 합성하고, 실시간 합성을 사용할 수 없는 경우 기본 한국어 음성으로 재생하며 화면에 표시합니다. 음성 설정은 V2 실시간 연결과 저장 음원만 연결된 상태를 구분합니다.

프런트엔드 창에서는 다음을 실행합니다.

```powershell
Set-Location '.\frontend'
$env:VITE_GAME_API_MODE = 'firebase-final'
$env:DUOLINK_API_TARGET = 'http://127.0.0.1:8014'
npm run dev -- --port 5186 --strictPort
```

[시연 로그인](http://127.0.0.1:5186/login) 또는 [회원가입](http://127.0.0.1:5186/signup)을 엽니다. 기존 시연 저장을 재사용하려면 같은 runtime을 사용합니다.

### 외부 서비스 웹 빌드

`frontend/`에서 `npm run build:service`로 Firebase 최종 게임의 웹 배포본을 `dist/`에 생성합니다. `media/backgrounds/first-meeting-classroom-v2.webp`와 `media/story-scenes/`의 통합 장면 9장이 웹 빌드에 포함됩니다. 배포할 때 `dist/` 전체를 같은 버전으로 반영합니다.

외부 서비스에서는 `/login`, `/signup`, `/game` 등의 웹 경로를 `index.html`로 연결하고, 같은 공개 주소의 `/api`는 Firebase 게임 계정과 스토리 자산을 설정한 FastAPI 서버로 전달합니다. 통합 장면은 웹에서 직접 내려받고 사건·엔딩 CG는 게임 API가 승인된 Firestore 자산을 조회해 반환합니다. Firebase 서비스 계정과 OpenAI 키는 서버 환경에서 사용합니다.

### 준비

검증에 사용한 환경은 Windows PowerShell, Python **3.13.2**, Node.js **24.15.0**입니다. 프런트엔드의 Node 지원 범위는 `>=24.15.0 <25`입니다. 아래 Ollama 실행 예시에는 별도로 실행 중인 Ollama와 이미 설치된 `qwen3.5:9b` 모델이 필요합니다. `ollama list`로 설치된 모델을 확인할 수 있습니다. RTX 3060 12GB에서 검증했으며 최소 요구 사양은 별도로 확인되지 않았습니다.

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

**S3는 GitHub의 `integration/duolink` 브랜치에 반영됐습니다.**

| 검증 | S3 결과 |
| --- | --- |
| Backend | 최종 Memory 보완에서 **961개 통과**. 기존 시험 928개를 포함하고 신규 시험 33개를 추가 |
| Frontend | 앞선 보완에서 **255개 통과**. 최종 릴리스는 Frontend 파일 동일성을 확인해 시험·TypeScript·빌드 결과 재사용 |
| 실제 Ollama와 게임 API | S3의 앞선 검증에서 정상 HTTP 턴으로 NORMAL 30턴, BAD 23턴, HAPPY 60턴 완주 |
| 실제 React와 Ollama | 브라우저 입력으로 같은 세션에서 HAPPY 73턴 완주. Memory 보완 후에는 같은 세션의 59턴 체크포인트에서 후반 22턴과 HAPPY 종료를 다시 검증 |

Image Manager와 자산 승인 기능, ComfyUI 계약, Firebase 로그인 화면, Voice API와 worker 기반이 있습니다. 최종 게임의 장면은 현재 임시 표시를 사용합니다. 승인 이미지와 실제 음성의 연결, Firebase 계정과 게임 세션 소유권 연결, 운영 서비스 검증은 후속 범위입니다. 자세한 검증과 판정 이력은 [현재 상태](docs/PROJECT_STATUS.md)와 [개발 이력](docs/DEVELOPMENT_HISTORY.md)에 기록합니다.

## 향후 개발 계획

수동 플레이에서는 유사 대사와 캐릭터 취향이 반복되고, 실제 이동 상태와 대사가 어긋날 가능성이 관찰됐습니다. 어떤 자연어 표현이 사건을 이어가는지 파악하기 어렵거나 다음 챕터로 이어지는 안내가 부족한 경우도 있었습니다. S3의 기술 검증 결과는 유지합니다. **S4는 이 사용성 문제를 다루기 위한 제안**이며 세부 설계와 구현은 아직 확정되지 않았습니다.

기존 후속 계획에는 D2/D3 이미지 생성 환경 검증, 9.5 최종 게임 이미지 연동, 9.6 인증·음성 연동, 10 최종 검증과 제출이 포함됩니다. [개발 계획](docs/DEVELOPMENT_PLAN.md)

## 팀과 역할 분담

- **김준혁 (역할 A)** — 캐릭터와 웹의 시각 디자인, 이미지 자산, Image Manager·ComfyUI, 미디어 관리자, Firebase 인증, Voice AI·TTS
- **이찬호 (역할 B)** — 시나리오와 게임 엔진, Story AI·Action Resolver·Game Director·Memory, 게임 API와 저장, 게임 화면 연동과 제품 통합

## 관련 개발 문서

- [프로젝트 개요](docs/PROJECT_OVERVIEW.md) · [현재 상태](docs/PROJECT_STATUS.md) · [개발 계획](docs/DEVELOPMENT_PLAN.md) · [개발 이력](docs/DEVELOPMENT_HISTORY.md)
- [개발 작업 규칙](AGENTS.md) · [Backend 실행과 검증](backend/README.md) · [로컬 게임 연결](docs/FRONTEND_BACKEND_LOCAL.md) · [통합 인계](docs/INTEGRATION_HANDOFF.md)
- [게임 API](docs/API_CONTRACT.md) · [장면 계약](contracts/scene.md) · [미디어 API](contracts/media-api.md) · [음성 API](contracts/voice-api.md) · [음성 엔진](voice-engine/README.md)

## 통합 웹 화면 미리보기

`feature/frontend-unified-preview`는 A 파트 로그인 화면에서 최종 스토리로 이어지는 경험을 검토하는 로컬 후보입니다. 브라우저에서는 같은 `127.0.0.1` 주소의 `/login`과 `/game`을 사용합니다. 로그인 화면에서 테스트 계정을 선택하세요. 실제 Firebase 계정과 게임 저장의 소유권 연결은 팀 통합 후속 작업입니다.

서버는 제품 소스 외부의 새 런타임 경로를 지정해 `python tools/serve_final_story.py --runtime <별도-경로> --port 8013`으로 실행합니다. `--mock-story`는 GPU 없이 화면을 확인할 때 사용합니다. 로컬 실제 모델은 `--ollama-model`로 선택할 수 있고 자산과 음성 설정은 `tools/serve_final_story.py --help`에서 확인할 수 있습니다. 프런트엔드 폴더에서 아래 환경으로 Vite를 시작하면 로그인과 게임 API를 한 주소로 사용할 수 있습니다.

```powershell
$env:VITE_GAME_API_MODE = 'unified-preview'
$env:DUOLINK_API_TARGET = 'http://127.0.0.1:8013'
npm run dev -- --host 127.0.0.1 --port 5185
```
