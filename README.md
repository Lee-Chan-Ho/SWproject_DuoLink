# SWproject_DuoLink
AI-powered interactive romance simulation with free-form dialogue

브랜치 저장 범위와 제외 기준은 [FRONTEND_CHECKPOINT](docs/FRONTEND_CHECKPOINT.md)를 따른다. 별도 Spec Kit 원본과 실행 데이터는 포함하지 않는다.

최종 스토리의 Firestore 이미지 조회와 Ollama·ComfyUI 실행 방식은 [A 파트 시나리오 이미지 인계](docs/a-story-artwork-handoff.md)에 정리했다.

## 앱·서버 개발 기반

### 현재 실제 계정 웹

현재 개발 확인 주소는 `http://127.0.0.1:5181/login`, API는 `http://127.0.0.1:8010`이다. 동일 웹에서 Firebase 로그인 후 게임/내 자산/내 계정/품질 검토/관리 조회를 현재 서버 역할에 따라 제공한다. 역할은 브라우저에서 선택하지 않는다. 게임 대사·진행은 아직 mock adapter이며 별도 Ollama 개발 모드·실제 B 게임 연동과 구분한다.

서버가 꺼져 있으면 worktree 루트에서 `./tools/start_firebase_app.ps1`을 실행한다. `.local/firebase/connection.json`의 기존 키 경로를 재사용하며 처음 연결할 때만 `-KeyPath`로 서버 키 경로를 지정한다. 사용 중인 포트는 강제 종료하지 않는다. 종료/재시작 대상은 `.local/firebase/api-process.json`의 실제 API PID 및 `processes.json`의 웹 PID와 실행 경로를 확인한다.

계정/권한은 Firebase, 이미지 정보는 로컬 SQLite, PNG는 로컬 파일이다. 인증된 승인 자산의 게임 표시 경로를 연결했다. 기존 학교/사무실 PNG 두 장은 일반 사용자 owner의 비공개 검토 대기로 등록했으며, 관리자의 품질 승인 후 해당 장소에서 사용할 수 있다. 자동 품질 승인/공유는 없다. 클라우드 이미지 저장/Firestore 자산 자동 동기화·계정 이전/삭제·관리 공유/차단 변경은 미완료다. 로그인 실행기는 GPU worker를 시작하지 않는다.

동일 계정의 권한 재조회는 게임 상태를 유지한다. 음성 설정은 UID별로 저장하며 기존 전역 설정을 자동 이전하지 않아 첫 사용 시 전체 음성을 직접 켜야 한다. Firebase API는 토큰/본문을 포함해 30초 제한을 두고 검토 쓰기의 미확정 결과는 같은 요청으로 확인한다. [점검 보고서](experiments/current-state-review-2026-11-28.md), [결함 수정 결과](experiments/defect-fixes-2026-11-28.md), [인증 자산 게임 연결](experiments/authenticated-scene-assets-2026-11-28.md)을 참조한다.

실제 인증 production 빌드는 frontend에서 `VITE_AUTH_MODE=firebase` 환경 변수를 설정한 뒤 `npm run build`로 만든다. 기본 빌드는 목 포털이며 별도 관리자 배포를 뜻하지 않는다.

### 내 음성 녹음 준비

시작 화면의 설정 또는 채팅의 음성 설정 → 내 음성 녹음·관리로 이동한다. 동의·명시적 시작 후에만 마이크를 요청하며 5~60초 샘플의 중지/미리듣기/로컬 저장/삭제를 제공한다. 샘플이 있으면 채팅의 내 음성 사용 요청 토글을 켜고 끌 수 있다. 파일과 요청은 이 브라우저에서 계정별로 보관하며 서버에 전송하지 않는다. 실제 클로닝 엔진/합성 API는 아직 없으므로 기본 TTS 설정을 따른다. [녹음 UI 기록](experiments/voice-recording-ui-2026-11-29.md)을 참조한다.

### 현재 목 웹 시작

worktree 루트에서 `./tools/start_mock_web.ps1`을 실행하고 `http://127.0.0.1:5180/login`을 연다. 로그인 화면의 계정 입력 버튼 후 로그인한다. 일반 사용자는 게임/내 자산/내 계정, 검토자는 품질 검토, 관리자는 관리 홈의 검색/공유 관리도 사용할 수 있다. 로그인은 1시간짜리 목 세션이고 데이터는 메모리 fixture다. 실제 로그인 DB/서버 권한을 부여하지 않는다. GPU/실제 Ollama/클라우드 호출은 이 실행기에서 하지 않는다.

로그아웃은 화면 상단에서, 웹 프로세스 종료는 `.local/mock-web/process.json`의 PID에 한정한다. 이미 다른 프로젝트가 포트를 사용하면 중지하지 않고 다른 `-Port`를 선택한다. API의 검증기 주입 경계는 [세션 초안](contracts/session-access-draft.md)을 따른다. 기본 앱은 실제 세션 검증기를 연결하기 전 브라우저 자산/관리 조회를 거부한다.

클라우드 준비 상태만 확인하려면 `backend/.venv/Scripts/python.exe tools/validate_storage.py`를 실행한다. 실제 시험은 명시적인 S3 설정과 `--run`이 필요하다. 이 실행은 합성 이미지 전용 고유 namespace를 만들고 자기 image/manifest version만 정리하며 tombstone을 보존한다. bucket을 생성하거나 기존 프로젝트 자산을 정리하지 않는다. 현재 실제 provider 검증은 미완료다. [최종 검증 현황](experiments/final-validation.md)은 실제 완료/대기를 구분한다.

실행 환경: Node 24.16.0 / npm 11.13.0 / Python 3.13.2 / uv 0.12.10.
의존성은 `frontend/package-lock.json`, `backend/uv.lock`으로 고정했다.
현재 새 게임·자유 대화 입력/표시·전송 상태/실패 복구 UI와 명시적 fixture adapter·A 내부 미디어 저장소를 제공한다.
이어하기·LOG, 1920×1080 논리 좌표의 배경/인물/효과 레이어와 구성 patch, 필수 전체/플레이어/NPC TTS 독립 제어·중지·설정 복원을 제공한다.
시작 화면은 기존 다크 시네마틱 UI와 공간 SVG를 유지한다. 게임 시작/이어하기로 학교에 진입한 뒤에만 밝은 아이보리/세이지 플레이 테마와 학교 실사 배경 시안을 적용한다. 처음으로 돌아오면 원래 UI로 복귀한다. 사무실 실사 배경도 후속 장소용으로 준비했다. 두 이미지는 최종 팀 선정과 구분한 개발 시안이다.
대화·입력·LOG는 반투명 패널과 blur를 유지하며 진입 배경의 테마에 맞춰 밝기를 바꾼다. [학교/사무실 UI 검증](experiments/school-office-ui-validation-2026-11-26.md)을 참조한다.
장면 이미지는 적합성/접근 scope를 확인해 지정→로컬→클라우드 후보 순으로 선택하며 파일 누락 시 기본 장면·재시도를 제공한다. 개발용 원본 투명 인물 실루엣도 사용한다. 실제 계정용 로컬 catalog/원본은 게임에 연결했고 cloud catalog/실제 B 장면 전체 통합은 남아 있다.
음성 설정은 우측 스피커 버튼에서 연다. 기본 전체 OFF/플레이어·NPC ON이며 전체를 켜면 새 확정 대사부터 읽는다. 설치된 로컬 한국어 음성이 없거나 재생이 차단되면 안내하고 텍스트 진행을 유지한다. 한국어 미리듣기의 실제 Edge start/end와 사용자 청취 성공은 확인했다. T031의 전체 수동 조합/지연 기록은 남아 있다.
고정 recipe 5종과 영속 생성 worker·서버 자산 검색/구성·별도 품질 검토 capability를 구현했다. 실제 ComfyUI worker 생성·취소·삭제 사례는 기록돼 있고, Firebase 품질 검토 UI도 연결했다. B 게임 API/브라우저 자동 생성·새 context 재생성·cloud는 후속 경계다. [내부 생성/검토 계약](contracts/media-generation-internal.md), [생성 통합 기록](experiments/generation-integration.md)을 참조한다.
[레이어·TTS·워크플로 검증](experiments/layers-tts-workflow-validation-2026-11-26.md)에 최신 구현·테스트·실제 음성 이벤트와 남은 조건을 기록했다.
[장면 이미지 검증](experiments/scene-selection-validation-2026-11-25.md)에 구현 범위·60개 기능/14개 브라우저 시험을 기록했다.
아래는 별도로 선택해서 실행하는 Ollama 개발 모드 예시다. 현재 실제 계정 웹 5181의 게임은 목 모드이며, 5173이 DUOLINK에서 사용 중이라고 가정하거나 다른 프로젝트를 종료하지 않는다.

서버 터미널에서 worktree 루트를 기준으로 실행한다.

```powershell
Set-Location backend
uv sync --frozen --cache-dir ../.local/uv-cache
$env:DUOLINK_DEV_OLLAMA='1'
$env:DUOLINK_OLLAMA_MODEL='gemma4:26b'
.venv/Scripts/python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

다른 터미널에서 worktree 루트를 기준으로 화면을 시작한다.

```powershell
Set-Location frontend
npm ci --ignore-scripts
$env:VITE_GAME_API_MODE='ollama'
npm run dev
```

화면: `http://127.0.0.1:5173`, 서버 liveness: `http://127.0.0.1:8000/health`.
이 예시의 서버가 현재 실행 중이라는 뜻은 아니다. 별도 개발 실행의 로그·PID·실행 DB는 `.local/app-dev/`에 둔다.
직접 시작한 터미널에서는 Ctrl+C로 종료한다. 백엔드 소스를 변경하면 서버를 재시작한다.

`VITE_GAME_API_MODE=mock`은 고정 테스트 대사를 쓰는 명시적 설정이다.
`ollama`는 실제 로컬 LLM 텍스트와 개발용 진행을 연결한다. 마지막 확정 대화/구성을 같은 브라우저에 저장해 이어하기로 복원한다.
Ollama가 localhost:11434에서 실행 중이고 모델이 설치되어 있어야 한다.
기본값/`http`는 B의 실제 `/api/sessions` 계약을 사용하며 HTTP 장애 시 mock으로 자동 전환하지 않는다.
B 인증/CSRF bootstrap과 실제 endpoint 대조는 대기 상태다.

내부 `/api/internal/media`는 서버 환경 변수 `DUOLINK_INTERNAL_TOKEN`이 설정된 경우에만 활성화한다.
키는 B 서버와 A 서버 사이에서만 관리하고 `VITE_` 변수나 브라우저에 전달하지 않는다.
브라우저 Origin을 포함한 내부 호출은 거부한다. `.env.example`은 설정 예시이고 자동으로 읽지 않는다.
실제 B 세션 credential verifier를 연결하기 전에는 공개 미디어 조회/변경 API를 제공하지 않는다.

기본 SQLite journal은 DELETE다. WAL 설정은 수정 버전 검사를 통과해야 사용할 수 있다.
DB·실험 이미지·서버 로그·키는 Git에서 제외한다.

```powershell
# backend/ 에서
.venv/Scripts/python.exe -m pytest -q
# frontend/ 에서
npm test
npm run build
npm run test:e2e
# 현재 실행 중인 Ollama 서버/화면에서 실제 GPU 대화 시험을 명시적으로 실행
npm run test:ollama
```

[공통 기반 검증 결과](experiments/foundation-validation-2026-11-25.md)에 실제 검증 범위와 남은 의존성을 기록했다.
[자유 대화 UI 검증](experiments/chat-ui-validation-2026-11-25.md)에 현재 화면·복구 흐름과 26개 기능/4개 브라우저 시험을 기록했다.
test:e2e는 설치된 Edge와 5174의 독립 mock 서버를 사용한다. test:ollama는 5173의 실제 모델을 호출한다.
[Ollama 연결 검증](experiments/ollama-integration-2026-11-25.md)에 실제 응답·지연·제한과 재시작 설정을 기록했다.
[이어하기·LOG 검증](experiments/resume-log-validation-2026-11-25.md)에 현재 저장/복원 범위와 실패·기록창 시험을 기록했다.
같은 브라우저와 같은 주소에서만 개발 저장을 사용하며, 미전송 초안과 여러 기기 복원은 제공하지 않는다.
[시네마틱 UI 재구성 검증](experiments/cinematic-ui-validation-2026-11-25.md)에 참고 조사와 새 화면의 범위를 기록했다.

## A 파트 이미지 생성 예비 실험

작업 브랜치: `feature/a-style-experiments`. 계획 문서는 상위 작업공간의
`speckit-a/specs/001-game-client-media/`에서 별도 관리한다.

Comfy Desktop 설치본의 ComfyUI API를 `http://127.0.0.1:8188`로 실행한 뒤 사용한다.
Python 3.12 이상과 Pillow가 필요하다. 현재 검증 환경은 Desktop의 기존 Python 3.13.12 환경이다.
모델은 `experiments/style_preflight.json`에 명시한 기존 Z-Image-Turbo 가중치를 사용한다.

```powershell
python tools/comfy_benchmark.py inventory
python tools/comfy_benchmark.py run --case smoke_photoreal_character
python tools/comfy_benchmark.py run  # 설정의 7개 케이스를 순차 실행
python tools/report_benchmark.py
python -m unittest discover -s tools -p 'test_*.py' -v
```

`python`은 Pillow가 설치된 인터프리터 경로로 바꿀 수 있다.
기존 ComfyUI 작업이 있으면 제출하지 않는다. 응답 유실·타임아웃은 자동 재제출하지 않으며
`prompt_id`로 `/history/{prompt_id}`와 `/queue`를 확인한 후 운영자가 후속 실행을 결정한다.
종료된 클라이언트가 서버 GPU 작업을 자동 중단하지는 않는다.

실행 결과는 `.local/benchmark/<run_id>/`에 입력 workflow·history·이미지·해시·시간·GPU 샘플로 저장한다.
`report.html`은 결과 열람용이며 승인 기능을 제공하지 않는다. 생성 결과의 상태는 `REVIEW_PENDING`이다.
실험 파일은 Git에서 제외하며 일반 게임 자산과 분리한다.

측정 범위와 실제 결과는 [예비 실험 보고서](experiments/preflight-results-2026-11-25.md)를 참조한다.
현재 실험은 단일 모델의 스타일 프롬프트 탐색이며 최종 모델·스타일·해상도 결정은 팀 비교 이후다.

## 실사풍 후속 검증

김준혁 A 파트 우선 개발 방향을 실사풍으로 두고 전신·배경 제거·참조 변형·레이어 합성을 시험했다.
[후속 결과](experiments/photoreal-followup-results-2026-11-25.md),
[모델 조건](experiments/style-model-matrix.md), [모델 해시](experiments/model-lock.json),
[API workflow](workflows/comfyui/README.md)를 함께 참조한다.

Comfy Desktop 공유 모델의 `background_removal/birefnet.safetensors`가 필요하다.
정확한 배포 출처·revision·SHA256은 후속 결과와 model-lock.json에 있다.

```powershell
python tools/comfy_benchmark.py run --config experiments/photoreal_followup.json --output .local/photoreal-followup
python tools/prepare_variants.py --source-run .local/photoreal-followup/<기준-run_id> --output .local/variants.json
python tools/comfy_benchmark.py run --config .local/variants.json --output .local/photoreal-variants
python tools/report_benchmark.py --input .local/photoreal-followup
python tools/report_benchmark.py --input .local/photoreal-variants
```

기준 run은 전신 구도가 검토된 기본 인물 결과를 지정한다. 실행 결과의 REVIEW_PENDING은 품질 승인과 구분한다.
표정 변경은 denoise 0.5, 큰 포즈/의상 변경은 0.85를 이번 시험의 시작값으로 사용한다.
모델·대사·외형 조건이 달라지면 다시 검증한다.


### 2026-11-30 현재 체크포인트

실사 생성물 가져오기와 비공개 서버 음성 지원/기존 단일 TTS 큐 adapter를 추가했다. 관리자도 사용자 화면에서 시작하고 계정은 우측 아이콘, 관리 기능은 내부 탭으로 접근한다. 자산은 기본 미승인/승인됨 탭으로 구분한다. 현재 로컬 웹/API는 새 frontend 소스를 실행하며 기존 런타임 DB·이미지·인증 설정·Python을 명시 경로로 재사용한다. 음성 API는 기본 비활성인 opt-in이며 현재 로컬에서는 활성화했다. 실제 클로닝 모델은 설치/실행하지 않았다. [현재 구현·잔여 작업·저장 범위](docs/FRONTEND_CHECKPOINT.md)를 확인한다. [변경·시험·잔여 게이트](experiments/a-followup-code-2026-11-29.md), [음성 API 계약](contracts/voice-api.md), [격리 엔진 후보](voice-engine/README.md)를 따른다.
