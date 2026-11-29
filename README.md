# DuoLink

게임과 미디어 모듈을 하나의 FastAPI API 서버에서 실행하는 통합 후보입니다. 게임 SQLite와 미디어 SQLite는 분리하며, 게임 상태는 기존 Game Director가 승인합니다. 기존 게임 API 5개와 미디어 API 26개를 유지합니다.

- API 진입점: `backend/app/main.py`.
- 설치 기준: Python **3.13.2**, `backend/pyproject.toml` 및 변경하지 않은 `backend/uv.lock`.
- 프런트엔드: 기존 역할 A React 소스와 공개 개발 자산 보존. Node **>=24.15.0 <25**와 기존 npm lock 사용.
- 실제 B 게임은 명시적 backend 모드에서 연결됩니다. [로컬 실행 안내](docs/FRONTEND_BACKEND_LOCAL.md)를 따릅니다. Firebase 화면의 게임은 기존 Mock이며 B 소유권과 자동 연결하지 않습니다.
- Ollama와 ComfyUI는 독립 서비스입니다. API 시작 시 이미지 생성·업로드 worker를 자동 실행하지 않습니다.

## 설치 및 실행

새 전용 환경을 만들 때 저장소 루트에서 다음을 사용합니다. 기존 B requirements의 구버전 pins를 덧설치하지 않습니다.

```powershell
uv sync --frozen --python 3.13.2 --project backend
$env:DUOLINK_PYTHON=(Resolve-Path 'backend/.venv/Scripts/python.exe').Path
& $env:DUOLINK_PYTHON tools/serve_api.py --port 8000
```

`backend/.env.example`은 설정 안내이며 `.env`는 자동 로드하지 않습니다. 필요한 값은 실행 프로세스 환경에 명시적으로 설정합니다. 기본 story mode는 mock, Firebase/S3·미디어 생성·개발 Ollama bridge는 비활성화입니다. verifier가 없으면 브라우저 미디어 API는 안전하게 차단됩니다.

상세 설정·검증·도구는 [backend 안내](backend/README.md), 실제 게임 계약은 [API_CONTRACT](docs/API_CONTRACT.md), 기존 미디어 계약은 [media-api](contracts/media-api.md)를 확인합니다. [통합 전달 요약](docs/INTEGRATION_HANDOFF.md)은 구현된 경계와 후속 작업을 구분합니다.

## 검증

```powershell
& $env:DUOLINK_PYTHON tools/run_backend_checks.py
cd frontend
npm ci
npm test
npm run build
```

백엔드는 tests_game 340개, tests_media 191개, tests_integration 18개와 별도 tests_product 설정 시험을 실행합니다. 기록·임시 DB·합성 fixture는 무시되는 `.local` 또는 지정한 외부 출력 경로에만 생성합니다. 실제 Firebase/S3/개인 미디어를 사용하는 도구는 명시적 운영 설정과 권한이 있는 경우에만 실행합니다.
## 역할 A 후속 미디어·음성 기반

이미지 가져오기, 자산 승인 탭, 관리자 원본 접근 이력, 비공개 음성 프로필/작업/취소/삭제 및 기존 단일 TTS 큐 adapter를 통합합니다. [역할 A 체크포인트](docs/FRONTEND_CHECKPOINT.md)와 [후속 개발 기록](experiments/a-followup-code-2026-11-29.md), [Voice 개발 계약](contracts/voice-api.md), [격리 엔진 안내](voice-engine/README.md)를 확인합니다.

API는 하나의 루트 FastAPI이며 게임/미디어 DB를 분리합니다. Voice API와 엔진 설정은 기본 OFF이며 모델/worker는 자동 실행하지 않습니다. DEVELOPMENT_CONFIRMED는 B의 확정 대사/소유권 검증이 아니므로 제품 합성은 차단됩니다. 실제 B 화면에 복제 음성 hook이나 local_b_* 미디어 context를 연결하지 않습니다. 실제 이미지 생성·Firebase 게임 소유권·실제 음성 복제는 후속 승인 범위입니다.
