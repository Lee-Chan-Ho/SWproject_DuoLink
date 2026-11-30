# 듀오링크 (DuoLink)

PC 웹 기반 AI 인터랙티브 연애 시뮬레이션입니다. 최종 시나리오 **우리의 마지막 학기**는 사전 설계된 사건과 AI의 일상 대화를 결합하며 자연어 자유 채팅으로 진행합니다. 실제 게임 상태는 Action Resolver와 Game Director의 검증을 거쳐 저장합니다.

현재 GitHub 제품과 S1~S3 독립 후보의 반영 여부·검증 결과는 [PROJECT_STATUS](docs/PROJECT_STATUS.md)를 확인합니다. 후보의 성공을 이미 배포된 제품의 성공으로 간주하지 않습니다.

## 개발 문서

- [AGENTS.md](AGENTS.md): Codex 공통 지침과 작업 전후 절차
- [PROJECT_OVERVIEW](docs/PROJECT_OVERVIEW.md): 게임·역할·구조·구현과 계획 구분
- [PROJECT_STATUS](docs/PROJECT_STATUS.md): 현재 제품 기준·후보·시험·제한·다음 시작점
- [DEVELOPMENT_PLAN](docs/DEVELOPMENT_PLAN.md): S1~S3와 후속 D2/D3·9.5·9.6·10
- [DEVELOPMENT_HISTORY](docs/DEVELOPMENT_HISTORY.md): 주요 결정·실패·보존 교훈

기존 [Backend 안내](backend/README.md), [게임 계약](docs/API_CONTRACT.md), [로컬 게임 연결](docs/FRONTEND_BACKEND_LOCAL.md), [미디어 계약](contracts/media-api.md), [통합 전달 요약](docs/INTEGRATION_HANDOFF.md)도 보존합니다. 역사적 문서의 시험 개수·기능 현황보다 PROJECT_STATUS의 최신 구분을 우선 확인합니다.

## 기술 및 기능

- Python 3.13.2, FastAPI/Pydantic/SQLite. 단일 API 진입점은 `backend/app/main.py`이며 게임/미디어 DB는 별도입니다.
- React/TypeScript/Vite/Zod. Node `>=24.15.0 <25`, 검증에 사용한 Node는 24.15.0입니다.
- Story AI는 Ollama `qwen3.5:9b` Q4_K_M을 사용합니다. 검증 GPU는 RTX3060 12GB이며 최소 사양을 보장하는 의미는 아닙니다.
- 최종 시나리오 엔진, 관계/점수·동의/이동·사건/세 엔딩, 프로필, Memory, LOG·새 게임·이어하기가 독립 후보에 구현되어 있습니다.
- 기존 `director_demo` 등 시나리오와 기존 API를 유지합니다. 최종 API는 명시적 opt-in입니다.
- Image Manager·자산 승인·ComfyUI 계약·Firebase 화면·Voice API/worker 기반은 존재합니다. 최종 게임의 실제 승인 이미지·생성·음성·Firebase UID 연결은 후속 통합 대상입니다.

## 기존 환경에서 최종 게임 실행

아래 최종 서버 런처는 S3에서 실제 CLI 기동·health·API surface·세션/프로필/final 조회로 확인했습니다. 실제 게임 턴은 Ollama GPU 연산을 사용하므로 **시작 직전 사용자 GPU 승인이 필요합니다**. 기존 게임/프로그램을 종료하지 않습니다. 모델 다운로드·교체와 패키지 설치/갱신은 이 실행 절차에 포함하지 않습니다.

저장소 루트의 PowerShell에서 기존 설치 Python 경로를 지정하고 새 외부 runtime을 사용합니다.

```powershell
# 기존 설치 환경의 Python 전체 경로를 직접 지정한다.
$env:DUOLINK_PYTHON = '<기존 Python 환경의 python.exe 전체 경로>'
$env:DUOLINK_RUNTIME = Join-Path $env:TEMP ('duolink-final-' + [guid]::NewGuid())
& $env:DUOLINK_PYTHON -B tools/serve_final_story.py --runtime $env:DUOLINK_RUNTIME --port 8000
```

`DUOLINK_RUNTIME`은 제품 소스·기존 사용자 데이터·기존 시험 증거와 겹치지 않아야 합니다. 이어하기는 **동일한 이 게임 runtime**으로 재기동할 때 유지됩니다. 새 runtime은 새 저장소입니다. 런처는 Game/Media DB, assets/voice, TEMP/TMP를 분리하고 SQLite audit guard를 적용합니다. 기존 사용자 DB 경로를 넣지 않습니다.

런처는 `DUOLINK_FINAL_API=1`, `DUOLINK_STORY_MODE=director`, 모델 `qwen3.5:9b`, context4096, timeout60초를 명시합니다. 현재 provider는 num_predict256·temperature0.2·seed42·think=false를 사용합니다. 실제 Ollama가 별도로 실행 중이고 해당 모델이 이미 설치되어 있어야 하며 implicit Mock fallback은 없습니다. 서버를 기동하는 것만으로 모델 로딩/추론을 실행하지는 않습니다. 운영 Firebase/S3·ComfyUI·Voice/TTS는 비활성화합니다.

별도 PowerShell에서 frontend로 이동합니다. 아래 Node 경로 역시 **기존 설치 환경**으로 지정합니다. 이 Vite 실행 방식은 실제 웹 시험에서 사용했습니다.

```powershell
Set-Location frontend
$env:DUOLINK_NODE = '<기존 Node 환경의 node.exe 전체 경로>'
$env:VITE_GAME_API_MODE = 'backend'
$env:DUOLINK_API_TARGET = 'http://127.0.0.1:8000'
Remove-Item Env:VITE_AUTH_MODE -ErrorAction SilentlyContinue
& $env:DUOLINK_NODE node_modules/vite/bin/vite.js --host 127.0.0.1 --port 5173 --strictPort
```

http://127.0.0.1:5173 에서 이름(필수), 나이23/4학년/2학기(기본), 선택 정보로 최종 게임을 만듭니다. `?scenario=director_demo`로 기존 데모도 유지합니다. 자유 채팅과 LOG·새로고침/이 탭 이어하기를 지원합니다. sessionStorage는 탭별 저장이며 브라우저 종료 후 계정 영구 저장과 다릅니다. 정확한 점수·미래 조건은 일반 화면에 숨기고 프런트엔드가 진행을 결정하지 않습니다.

## 기본 앱과 설정

최종 게임을 활성화하지 않은 기본 factory는 기존 API surface를 유지합니다. 최종 opt-in은 `/final`, `/profile` 두 operation을 추가합니다. 실제 operation 수와 검증 결과는 PROJECT_STATUS에 기록합니다. 다음 기본 서버 명령은 기존 문서의 실행 예시이며 S3에서 별도 CLI로 재실행하지 않았습니다. 최종 게임은 위에서 확인한 전용 런처를 사용합니다.

```powershell
& $env:DUOLINK_PYTHON tools/serve_api.py --port 8000
```

`backend/.env.example`은 설정 안내이며 `.env`를 자동 로드하지 않습니다. 환경 변수는 실행 프로세스에 명시합니다. 기본 story mode는 mock이고 Firebase/S3·미디어 생성·개발 Ollama bridge는 비활성화됩니다. verifier가 없으면 브라우저 미디어 API는 차단됩니다. Firebase 화면의 기존 Mock 게임을 B 세션 소유권과 자동 연결하지 않습니다.

## 설치·시험 안내

이번 S1~S3 검증은 기존 설치 의존성을 재사용했고 새 설치/갱신을 실행하지 않았습니다. 아래는 **새 전용 환경을 준비할 때의 예시**이며 이번 검증에서 새 설치로 재현한 명령은 아닙니다. 기존 환경에 임의 덧설치하지 말고 설치 권한과 lock 파일을 먼저 확인합니다.

```powershell
uv sync --frozen --python 3.13.2 --project backend
# frontend의 새 전용 환경에서만:
# npm ci
```

회귀 실행 도구는 저장소 루트에서 사용합니다. 출력은 기존 자료와 겹치지 않는 새 경로로 지정합니다. 실제 검증은 같은 도구와 별도 runtime/basetemp로 수행했습니다.

```powershell
$env:DUOLINK_CHECK_OUTPUT = Join-Path $env:TEMP ('duolink-check-' + [guid]::NewGuid())
& $env:DUOLINK_PYTHON -B tools/run_backend_checks.py --output $env:DUOLINK_CHECK_OUTPUT
```

Frontend의 `npm test`, `npm run typecheck`, `npm run build`는 각각 Vitest·TypeScript·Vite 빌드 스크립트입니다. 검증에서는 기존 Node로 해당 도구를 호출하고 cache/build 출력을 격리했습니다. 평상시 명령 실행도 기존 결과를 덮어쓰지 않도록 새 검증 경로를 사용합니다. GPU/외부 서비스를 사용하는 Playwright 설정은 일반 CPU 회귀와 구분하고 별도 승인 없이 실행하지 않습니다.

## 역할 A 후속 기능과 공개 범위

이미지 가져오기·자산 승인·관리자 원본 접근 이력 및 비공개 Voice 프로필/작업/취소/삭제 기반을 보존합니다. [A 체크포인트](docs/FRONTEND_CHECKPOINT.md), [후속 개발 기록](experiments/a-followup-code-2026-11-29.md), [Voice 계약](contracts/voice-api.md), [격리 엔진 안내](voice-engine/README.md)을 확인합니다.

API 시작 시 이미지·음성 worker를 자동 실행하지 않습니다. DEVELOPMENT_CONFIRMED는 B 확정 대사/소유권 증명이 아니므로 제품 합성은 차단됩니다. 최종 장면은 승인 자산 연결 전 placeholder이며 generation_allowed=False를 유지합니다. 실제 Media scene/context 소유권 검증을 약화하지 않습니다.

자격 증명·실제 사용자 대화/DB·개인 미디어·비공개 실행 로그/보고서·전체 증거 inventory·모델 바이너리는 저장소에 등록하지 않습니다. 실제 integration 반영·commit/push는 코드·문서 후보 검토 후 별도 승인합니다.
