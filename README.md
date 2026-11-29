# DuoLink

게임과 미디어 모듈을 하나의 FastAPI API 서버에서 실행하는 통합 후보입니다. 게임 SQLite와 미디어 SQLite는 분리하며, 게임 상태는 기존 Game Director가 승인합니다. 기존 게임 API 5개와 미디어 API 26개를 유지합니다.

- API 진입점: `backend/app/main.py`.
- 설치 기준: Python **3.13.2**, `backend/pyproject.toml` 및 변경하지 않은 `backend/uv.lock`.
- 프런트엔드: 기존 역할 A React 소스와 공개 개발 자산 보존. Node **>=24.15.0 <25**와 기존 npm lock 사용.
- 실제 B 게임 API용 React HTTP adapter는 후속 작업입니다. 기존 mock/Ollama/Firebase 개발 화면과 제안 game 계약을 제품의 실제 연결 완료로 해석하지 않습니다.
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