# 듀오링크 (DuoLink)

> **2026-12-10:** 최종 스토리의 새 장면 배경 생성은 `--comfy-models` 옵션으로 사용할 수 있습니다. 전용 이벤트 CG, 개인화 CG와 게임 저장·작업 등록 간의 원자적 전달은 후속 범위입니다.

> **2026-12-08: 역할 B 동결본과 역할 A 고정본을 바탕으로 통합 후보 준비 중입니다.** I1.7-R1에서 지정 계약·UI·Narration 보완을 정적으로 완료했고 I1.8 검토 준비 상태입니다. Commit/Push 승인은 별도이며 Git 충돌 해결과 실제 통합 검증은 별개입니다. 전체 제품 **PARTIAL**, 전체 기술 검증·최종 사용자 품질·출시 승인 **PENDING**입니다. 공용 이미지 및 확정 대사 음성 연결은 구현됐지만 통합 실환경 검증 전입니다. 신규 이미지 자동 생성 producer/outbox·최종 recipe·정식 CG binding과 개인화 CG는 미완료입니다. [현재 상태](docs/PROJECT_STATUS.md)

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
    MEDIA --> SHARED["공용 Firestore 이미지 조회"]
    MEDIA --> VOICE["확정 PLAYER/CHARACTER 음성 · 명시적 opt-in"]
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

### 외부 서비스 웹 빌드

`frontend/`에서 `npm run build:service`로 Firebase 최종 게임의 웹 배포본을 `dist/`에 생성합니다. `media/backgrounds/first-meeting-classroom-v2.webp`와 `media/story-scenes/`의 통합 장면 9장이 웹 빌드에 포함됩니다. 배포할 때 `dist/` 전체를 같은 버전으로 반영합니다.

외부 서비스에서는 `/login`, `/signup`, `/game` 등의 웹 경로를 `index.html`로 연결하고, 같은 공개 주소의 `/api`는 Firebase 게임 계정과 스토리 자산을 설정한 FastAPI 서버로 전달합니다. 통합 장면은 웹에서 직접 내려받고 사건·엔딩 CG는 게임 API가 승인된 Firestore 자산을 조회해 반환합니다. Firebase 서비스 계정과 OpenAI 키는 서버 환경에서 사용합니다.

### 준비와 검증 범위

기존 검증 환경은 Windows PowerShell, Python **3.13.2**, Node **24.15.0**입니다. Frontend 지원 범위는 `>=24.15.0 <25`이며 Backend는 `backend/uv.lock`, Frontend는 `frontend/package-lock.json`을 기준으로 합니다. 아래는 실제 소스와 정적으로 대조한 실행 예시이며 **이번 I1.6에서 설치·기동·재현하지 않았습니다.** 과거 독립 후보의 실행 결과와 통합 후보의 실행 성공을 혼동하지 마세요. 최소 사양·운영 배포 성공을 새로 보증하지 않습니다.

새 전용 환경에서 의존성을 준비하는 예시입니다. 기존 환경을 임의로 갱신하지 않습니다.

```powershell
uv sync --frozen --python 3.13.2 --project backend
Push-Location frontend
npm ci
Pop-Location
```

이후 예시는 저장소 루트에서 시작합니다. Backend Python과 Node·의존성은 기존 설치를 지정합니다. 새 통합 시험에는 모든 제품 소스와 기존 A/B·사용자 runtime 밖의 **존재하지 않는 새 전용 경로**를 선택하세요. 런처는 기존 runtime을 자동 탐색하지 않습니다. Game DB와 Media DB, assets/voice·temp·캐시는 runtime 아래에 분리됩니다. `.env.example`과 `.env`는 자동 로드되지 않습니다.

### OpenAI 일반 플레이 — 개발 Bearer 모드

기존 `start_openai_story.ps1`은 `openai_play.py`를 통해 Backend와 runtime 복사 React를 실행합니다. API 키가 환경에 없으면 PowerShell 숨김 입력으로 받으며 파일에 저장하지 않습니다. 키를 채팅·소스·명령행·로그·Frontend에 넣지 마세요.

```powershell
# 최초 실행: 새 runtime을 생성합니다. 표시된 경로를 기록하세요.
.\tools\start_openai_story.ps1 -DebugTurns

# 다른 설치 위치: 기존 실행 파일과 node_modules 경로만 지정합니다.
.\tools\start_openai_story.ps1 -PythonExe '<기존 Python 실행 파일>' -NodeExe '<기존 Node 실행 파일>' -Dependencies '<기존 frontend node_modules>' -DebugTurns
```

일반 Backend 기본 주소는 `http://127.0.0.1:8000`, 웹은 `http://127.0.0.1:5173/`이며 실제 READY 출력을 우선합니다. 설치·모델 다운로드·유료 인증 시험을 startup에 추가하지 않았습니다. 일반 대화·보완·추천과 외부 안전성 검사에는 실제 API 전송 및 비용이 발생할 수 있으므로 승인 범위에서 사용합니다. OpenAI 우선 실행이며 실패 시 Mock/Ollama로 자동 전환하지 않습니다. 추천은 현재 세션의 읽기 전용 availability 확인이 성공한 경우에만 버튼을 표시합니다. 확인 실패·미지원 때도 자유 채팅은 유지합니다. 명시적으로 요청하고 선택·수정 후 직접 전송합니다.

기존 플레이 **이어하기**는 신규 검증과 구분합니다.

```powershell
.\tools\start_openai_story.ps1 -Runtime '<이전 OpenAI 플레이 runtime>' -DebugTurns
```

이 supervisor의 게임 저장은 표시된 경로의 `runtime/game.sqlite3`, 미디어 저장은 `runtime/media.sqlite3`입니다. 기존 UI 복사본이 제품과 다르면 런처가 거절하며 DB를 덮어쓰지 않습니다. 같은 주소·브라우저 탭에서 정상 이어하기와 동일 미확정 요청 복구를 사용합니다. 일반 Bearer 모드는 Firebase 계정 저장과 별개입니다. `Ctrl+C` 또는 이 runtime의 `stop.request`는 이 런처가 시작한 소유 서버만 종료합니다. 재실행 전 기존 `stop.request`가 남았는지 확인하세요. 컴퓨터를 끄면 서버는 종료되며 저장된 DB는 유지되지만 탭 세션 정보는 브라우저 정책에 따릅니다.

`-DebugTurns`는 비공개 턴 로그를 활성화합니다. 입력·대사·상태·usage가 포함될 수 있으므로 runtime과 로그를 Git에 올리지 마세요. 기본 모델은 `gpt-6.1-terra`/low·context16384·output2048·timeout60초·history12이며 `store=False`를 유지합니다. 직접 Memory 회상은 생성 모델을 건너뛰며 혼합 행동은 정상 검증 경로를 사용합니다. 일반 턴 기본1회·필요한 대사 보완 최대1회이고 보완의 새 행동을 재적용하지 않습니다. 과거 Vite 비정상 종료와 별도 정적 proxy 시험 기록은 보존하지만 제품 런처가 production 서버로 변경된 것은 아닙니다.

### Firebase 시연

일반 Bearer supervisor와 별도로 통합 Backend·Frontend를 실행합니다. 현재 공개 Firebase web project와 실제 서버 project가 일치해야 합니다. 공개 설정을 임의로 교체하지 마세요. 서비스 계정·OpenAI 키·음성 모델은 서버에만 두며 아래 placeholder를 기존 설치 위치로 바꿉니다. 실제 서비스·GPU·음성 실행은 별도 승인 후 수행합니다.

```powershell
$env:DUOLINK_PYTHON = '<기존 Backend Python 실행 파일>'
$env:DUOLINK_RUNTIME = Join-Path $env:LOCALAPPDATA ('DuoLink/integration-' + [guid]::NewGuid())
$env:DUOLINK_FIREBASE_PROJECT_ID = '<Frontend 공개 설정과 같은 project ID>'
$env:GOOGLE_APPLICATION_CREDENTIALS = '<저장소 밖 Firebase 서비스 계정 JSON>'
$env:DUOLINK_STORY_ARTWORK_PROJECT = $env:DUOLINK_FIREBASE_PROJECT_ID
$env:DUOLINK_STORY_ARTWORK_KEY = '<저장소 밖 artwork 서비스 계정 JSON>'
$env:DUOLINK_FINAL_VOICE_PYTHON = '<기존 음성 엔진 Python>'
$env:DUOLINK_FINAL_VOICE_MODEL = '<기존 Qwen3-TTS Base 디렉터리>'
$env:DUOLINK_FINAL_VOICE_ADAPTER = '<기존 V1 adapter.safetensors>'
$env:DUOLINK_FINAL_HEROINE_PROFILE = '<기존 V2 model.json>'
& $env:DUOLINK_PYTHON -B tools/serve_final_story.py --runtime $env:DUOLINK_RUNTIME --story-provider openai --openai-key-file '<저장소 밖 OpenAI 키 파일>' --firebase-game --story-artwork --local-voice --port 8014 --debug-turns
```

키 파일 대신 Backend 환경의 `OPENAI_API_KEY`를 숨김 입력으로 설정하고 `--openai-key-file`을 생략할 수 있습니다. 파일을 명시하면 환경 키보다 우선하며 파일 오류 시 환경 키로 대체하지 않습니다. Provider 선택은 명시 CLI → 키 파일이면 OpenAI → 환경 → 호환용 Ollama 순서입니다. 모델 CLI → 환경 → B 기본값 순서이며 잘못된 조합·환경 Provider·Moderation은 설정 오류입니다.

`--signup-policy signup-ko-v2`는 `--firebase-game`과 함께 지정하는 **별도 명시적 가입 활성화 옵션**입니다. 기존 개인정보 필수 동의·업데이트 선택 동의·수신 해지 기능을 유지합니다. `--story-artwork`는 공용 이미지 조회를 켭니다. `--local-voice`는 기존 자산만 사용하고 캐시는 runtime 안에 둡니다.

새 장면 생성이 필요한 시연에서는 ComfyUI를 `127.0.0.1:8188`에 실행하고 같은 백엔드 명령에 `--comfy-models (Join-Path $env:LOCALAPPDATA 'Comfy-Desktop\ComfyUI-Shared\models')`를 추가합니다. 저장된 사건 CG를 우선합니다. 이미지가 없는 장면 전환은 기존 Z-Image 워커에 배경 생성으로 전달하며, 준비 중에는 기존 장면 이미지를 표시합니다. 자동 생성 배경은 해당 게임 소유자에게 비공개로 표시됩니다.

이미 사용 중인 Windows A 시연 환경에서 이어서 플레이할 때는 같은 저장소의 무시된 `.local/firebase-final-demo` 경로를 지정할 수 있습니다. 이 경로에서는 기존 설치 위치를 먼저 확인하며, 다른 실행 환경에서는 음성 자산 경로를 명시합니다. 새 runtime에서 기존 첫인사를 쓰려면 `--voice-pack '<기존 runtime>\voice\approved-heroine'`를 붙입니다. 이 폴더에 `approved_voice.json`과 승인된 WAV가 있어야 합니다. 게시된 Firestore 사전 음원은 `--shared-story-voice`로 연결합니다. 외부 사용자의 새 NPC 대사 실시간 합성은 `--remote-npc-voice`를 별도로 설정합니다.

Cloudflare Tunnel의 HTTPS 주소에서 플레이어 V1 미리듣기와 채팅 음성을 사용하려면 `--firebase-game --local-voice`를 사용하는 백엔드 명령에 `--remote-player-voice`를 추가합니다. 브라우저에서 Firebase 계정으로 로그인한 뒤 그 주소에서 녹음을 등록하고 채팅에 적용합니다. 로컬 주소의 녹음은 터널 주소로 동기화되지 않습니다.

한서윤 대사는 원문과 일치하는 승인 음원을 먼저 사용합니다. 일치하는 음원이 없으면 V2로 합성하고, 실시간 합성을 사용할 수 없는 경우 기본 한국어 음성으로 재생하며 화면에 표시합니다.

별도 PowerShell을 저장소 루트에서 열고, 같은 새 runtime 안에 Frontend와 상대 경로가 참조하는 contracts를 복사합니다. 기존 의존성은 junction으로 참조하고 cache/build는 runtime으로 지정합니다. 아래 경로의 web 복사본은 새 경로여야 하며 기존 사용자 복사본을 덮어쓰지 않습니다.

```powershell
$source = (Get-Location).Path
$env:DUOLINK_RUNTIME = '<Backend에서 기록한 새 runtime>'
$env:DUOLINK_NODE = '<기존 Node 실행 파일>'
$dependencies = (Resolve-Path -LiteralPath '<기존 frontend node_modules>').Path
$web = Join-Path $env:DUOLINK_RUNTIME 'web'
if (Test-Path -LiteralPath $web) { throw '기존 web 경로 대신 새 검증 경로를 사용하세요.' }
$ui = Join-Path $web 'frontend'
New-Item -ItemType Directory -Path $ui | Out-Null
Get-ChildItem -LiteralPath (Join-Path $source 'frontend') | Where-Object { $_.Name -notin @('node_modules','dist','coverage','test-results') -and -not $_.Name.StartsWith('.') } | Copy-Item -Destination $ui -Recurse
Copy-Item -LiteralPath (Join-Path $source 'contracts') -Destination (Join-Path $web 'contracts') -Recurse
New-Item -ItemType Junction -Path (Join-Path $ui 'node_modules') -Target $dependencies | Out-Null
@'
import {defineConfig} from 'vite';
import react from '@vitejs/plugin-react';
export default defineConfig({plugins:[react()],cacheDir:'../vite-cache',server:{host:'127.0.0.1',port:5186,strictPort:true,proxy:{'/api':{target:process.env.DUOLINK_API_TARGET,changeOrigin:false}}},build:{outDir:'../build'}});
'@ | Set-Content -LiteralPath (Join-Path $ui 'integration-vite.config.mjs') -Encoding utf8
Set-Location $ui
$env:VITE_GAME_API_MODE = 'firebase-final'
$env:VITE_STORY_NARRATION = '1'
$env:DUOLINK_API_TARGET = 'http://127.0.0.1:8014'
& $env:DUOLINK_NODE node_modules/vite/bin/vite.js --config integration-vite.config.mjs --configLoader native
```

`http://127.0.0.1:5186/login`에서 로그인하고 `/game`으로 진행합니다. 가입 옵션을 활성화한 경우 `/signup`을 사용합니다. 기존 Vite의 loopback·`changeOrigin:false`·strictPort를 runtime 설정에도 유지하며 제품의 vite.config.ts를 변경하지 않습니다. 위 예시를 이번 단계에 실행하지 않았습니다. Firebase 로그아웃·UID별 소유권·저장과 서버 project 일치는 통합 실환경에서 확인해야 합니다.

명시적 Firebase **이어하기**는 같은 서버 설정으로 위 명령의 runtime만 기록한 기존 플레이 runtime으로 지정하고 같은 계정으로 로그인합니다. 새 통합 시험에 그 runtime을 재사용하지 않습니다. 직접 실행한 각 서버는 해당 창에서 `Ctrl+C`로 종료하며 다른 프로그램을 종료하지 않습니다.

### Ollama 예비 실행

기존 Ollama와 설치된 `qwen3.5:9b`를 사용합니다. GPU 시작 직전 [승인 규칙](AGENTS.md)을 따르고 모델을 다운로드하지 않습니다. OpenAI 오류 시 자동으로 실행되는 경로가 아닙니다.

```powershell
$env:DUOLINK_PYTHON = '<기존 Backend Python 실행 파일>'
$env:DUOLINK_RUNTIME = Join-Path $env:LOCALAPPDATA ('DuoLink/ollama-' + [guid]::NewGuid())
& $env:DUOLINK_PYTHON -B tools/serve_final_story.py --runtime $env:DUOLINK_RUNTIME --story-provider ollama --ollama-model qwen3.5:9b --port 8000
```

Frontend는 `VITE_GAME_API_MODE=backend`, `VITE_STORY_NARRATION=1`, `DUOLINK_API_TARGET=http://127.0.0.1:8000`으로 별도 실행합니다. 기본 웹에서 최종 게임을, `/?scenario=director_demo`에서 기존 짧은 검증용 데모를 엽니다. 전체 시나리오와 데모를 혼동하지 않습니다. DB가 있는 runtime을 명시한 정상 이어하기는 같은 모드·탭에서만 수행합니다. S3의 RTX3060 12GB 측정은 역사적 환경이며 최소 요구 사양은 미확정입니다.

### Mock 미리보기

```powershell
& $env:DUOLINK_PYTHON -B tools/serve_final_story.py --runtime '<새 소스 외부 미리보기 runtime>' --mock-story --port 8013
```

Frontend는 일반 화면 확인에 `VITE_GAME_API_MODE=backend`, A 로컬 테스트 로그인 화면 확인에 `unified-preview`를 사용할 수 있으며 `VITE_STORY_NARRATION=1`, API target은 `http://127.0.0.1:8013`입니다. loopback을 사용합니다. 이는 명시적 제한 UI preview이며 실제 GPT/GPU 검증이나 `duolink_final` 전체 완주 기능이 아닙니다. Mock과 명시적 OpenAI 옵션은 함께 사용할 수 없습니다. 과거 A의 저장소 내부 데모 runtime 재사용 안내는 현재 새 통합 실행 규칙에 적용하지 않습니다.

## 추천 사용 가능 여부와 요청 시간

추천 router는 opt-in이며 GET/POST를 함께 등록합니다. `GET /api/sessions/{session_id}/suggestions`는 기존 세션 인증으로 사용 가능 여부만 읽으며 모델·추천 cache/예산·게임 상태를 변경하지 않습니다. 추천 생성은 사용자가 요청한 POST에만 발생합니다. 서버의 SuggestionService는 기본 lifespan에서도 초기화되며 route 등록과 별개입니다.

Mock/Ollama 등 미지원 모드나 확인 실패에는 추천 버튼을 표시하지 않습니다. 이전 계정/API의 늦은 확인·생성 응답은 폐기하며 새 대화 턴마다 GET을 반복하지 않습니다. available은 잔여 예산·동시 요청·생성 성공 보장이 아닙니다.

추천 POST의 client timeout은 유한350초이며 일반 GET·프로필·LOG는15초, 기존 turn timeout은 별도입니다. 서버 OpenAI 기본60초/최대300초와 출력 안전성 검사·인증 여유를 고려한 client 정책이며 전체 처리시간 보장이 아닙니다. client 중단으로 이미 시작된 서버 작업이 취소된다고 보장하지 않습니다. 재확인은 기존 request_id를 사용하고 자동 재생성을 하지 않습니다.

Narration의 후속 사건 경로 안내 변수 오류를 수정했으며 실제 이동·관계·사건 승인은 기존 서버 규칙을 유지합니다. 새 API·UI·timeout·Narration 회귀는 작성·정적 검사만 완료했고 실제 통합 실행은 아직 하지 않았습니다.

## 개발 현황과 검증 결과

| 구분 | 독립 후보의 역사적 결과·현재 제한 |
| --- | --- |
| B HOTFIX4 | Backend1,892·Frontend271·타입/빌드 PASS 기록. 현재 통합 후보에서 새로 실행한 결과 아님 |
| B 사용자 HAPPY | R6부터 HOTFIX4까지 같은 세션117턴, E01–E18·약혼·엔딩·대화·Narration 저장. 여러 후보의 연속 플레이로 최신 단일 후보의 처음부터 완주가 아님 |
| B 이전 NORMAL/BAD | cycle42 NORMAL26/BAD19 등 역사적 성공. 최신 HOTFIX4/통합 후보의 재완주는 미검증 |
| A 고정 시연본 | Frontend271·타입/빌드, 관련 Backend44와 비공개 표시1, 이전 통합30 등의 독립 기록. B 시험과 합산하지 않음 |
| I1.1–I1.6 | 충돌 해결·지정 코드/문서/시험 호환성과 정적 검사. 통합 전체 회귀·타입/빌드·브라우저·외부 서비스 NOT RUN |

**S3는 `integration/duolink`에 반영됐고 PR #1로 develop에 병합됐습니다.** 당시 Backend961개, Frontend255개와 파일 동일성에 따른 타입·빌드 재사용, Ollama API NORMAL30/BAD23/HAPPY60턴 및 React HAPPY73턴/Memory 보완59턴 체크포인트 이후22턴 검증은 역사적 기록입니다. S3 전체 PASS/대사 자연스러움 PARTIAL, 이후 R5 자유 진행 FAIL과 R6/HOTFIX 사용자 정체를 그대로 보존합니다. [현재 상태](docs/PROJECT_STATUS.md) · [개발 이력](docs/DEVELOPMENT_HISTORY.md)

Narration은 승인된 활동·이동·장면의 별도 기록이며 기존 PLAYER/CHARACTER 메시지와 분리됩니다. 동적 Narration은 TTS 대상이 아닙니다. PLAYER/CHARACTER는 사용자 설정·확정 대사 조건에 따라 각 음성을 사용하고 새 게임의 정적 오프닝 WAV는 이어하기에서 생략됩니다. 공용 이미지 조회·확정 대사 음성·Firebase UID 저장은 A 및 통합 코드에 구현됐지만 실제 통합 서비스 검증 전입니다. ‘임시 장면만 사용’과 ‘Firebase/음성 전부 미구현’은 과거 S3/B 독립 범위의 설명입니다.

미래 합의·청혼의 표현 의존성, 미래 의사의 회상 오분류, 일부 이동·일반 사건의 반복 입력과 NPC 대사/승인 불일치가 남습니다. Moderation은 과잉 차단 가능성이 있으며 공식 등급분류나 모든 공격 방어를 보증하지 않습니다. 기본/opt-in API 개수의 역사적 수치는 관리 문서에 남기고 신규 계정·이미지·음성 통합 surface는 실제 회귀에서 확인합니다.

## 향후 개발 계획

I1.7 후보 검토 → 별도 승인 I1.8 genuine merge commit/push → I2 새 격리 CPU 전체 회귀 및 별도 승인 실제 서비스 → I3 develop PR·팀원 검증 순서입니다. 신규 생성 producer/outbox·최종 recipe·CG binding은 보류 중이며 개인화 CG는 미구현입니다. 전체 I1.5 및 제품은 PARTIAL입니다. D2/D3·9.5·9.6·10, 추가 유료 실행·GPU·통합·출시를 자동 착수하지 않습니다. [개발 계획](docs/DEVELOPMENT_PLAN.md)

## 팀과 역할 분담

- **김준혁 (역할 A)** — 캐릭터와 웹의 시각 디자인, 이미지 자산, Image Manager·ComfyUI, 미디어 관리자, Firebase 인증, Voice AI·TTS
- **이찬호 (역할 B)** — 시나리오와 게임 엔진, Story AI·Action Resolver·Game Director·Memory, 게임 API와 저장, 게임 화면 연동과 제품 통합

## 관련 개발 문서

- [프로젝트 개요](docs/PROJECT_OVERVIEW.md) · [현재 상태](docs/PROJECT_STATUS.md) · [개발 계획](docs/DEVELOPMENT_PLAN.md) · [개발 이력](docs/DEVELOPMENT_HISTORY.md)
- [개발 작업 규칙](AGENTS.md) · [Backend 실행과 검증](backend/README.md) · [로컬 게임 연결](docs/FRONTEND_BACKEND_LOCAL.md) · [통합 인계](docs/INTEGRATION_HANDOFF.md)
- [게임 API](docs/API_CONTRACT.md) · [장면 계약](contracts/scene.md) · [미디어 API](contracts/media-api.md) · [음성 API](contracts/voice-api.md) · [음성 엔진](voice-engine/README.md)


### 공략 없는 플레이 기록 준비

실제 모델 호출 없이 새 비공개 기록 공간만 준비할 수 있습니다. 기존 설치 Python으로 저장소 루트에서 실행합니다.

```powershell
& $env:DUOLINK_PYTHON -B tools/validation/record_free_play.py --output .local/free-play-new-run
```

새 경로를 사용하며 기존 출력은 덮어쓰지 않습니다. 이 도구는 서버·브라우저·Mock 게임을 실행하지 않고 키도 받지 않습니다. 실제 게임 실행과 유료 전송은 별도 승인 이후 기존 OpenAI 런처로 시작합니다. 기록자에게는 일반 화면과 대화만 제공하고 내부 사건 조건이나 성공 스크립트를 주지 않습니다. `--record`는 사용자에게 보인 입력·대사를 직접 기록하는 로컬 일지 기능입니다.

A의 이미지 인계는 [시나리오 이미지 인계](docs/a-story-artwork-handoff.md), 음성 준비는 [독립 음성 엔진](voice-engine/README.md)을 참고합니다. 기존 인계서의 독립 실행 예시보다 이 README의 통합 runtime·설정 규칙을 우선합니다.
