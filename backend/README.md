# DuoLink 통합 API 서버

단일 루트 FastAPI 앱이 Game/Media 라우터를 포함합니다. ASGI mount나 두 API 서버를 사용하지 않습니다. 기존 역할별 팩토리는 `app.game_bootstrap`, `app.media_bootstrap`에 유지하며 `app.auth_bootstrap`은 verifier 설정을 연결합니다. 미디어 및 공통 lifespan은 AsyncExitStack으로 부분 실패와 역순 종료를 관리합니다.

## Python 의존성

Python **3.13.2**를 사용합니다. 권위 있는 설치 기준은 기존 A의 `pyproject.toml`과 **재생성하지 않은 uv.lock**입니다. pip로 B 구버전 requirements를 추가 설치하지 않습니다. `requirements.game-legacy.txt`는 기존 B 3.12 pins를 그대로 보존한 참고 파일이며 통합 설치 대상이 아닙니다.

저장소 루트에서 새 전용 환경을 준비하고 실행합니다.

```powershell
uv sync --frozen --python 3.13.2 --project backend
$env:DUOLINK_PYTHON=(Resolve-Path 'backend/.venv/Scripts/python.exe').Path
& $env:DUOLINK_PYTHON tools/serve_api.py --port 8000
# backend cwd에서의 같은 제품 진입점
cd backend
& ./.venv/Scripts/python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 1
```

기존 검증 환경을 재사용할 때는 해당 Python 경로를 명시합니다. 환경을 이동·복사하거나 원본 B 환경을 업그레이드하지 않습니다. lock resolution 수와 설치 distribution 수는 platform/virtual project 항목 때문에 다를 수 있습니다.

## 환경과 DB

앱은 `.env`를 자동 로드하지 않습니다. `backend/.env.example`을 참고해 process environment에 설정합니다. 실제 키나 토큰을 예제 또는 Git에 저장하지 않습니다.

| 설정 | 의미와 기본값 |
|---|---|
| DUOLINK_DB_PATH | Game DB. 기본 backend/data/duolink.sqlite3 |
| DUOLINK_DATABASE_PATH | Media DB. 기본 backend/storage/media.sqlite |
| DUOLINK_SCENARIO_PATH | 기존 versioned 시나리오. 기본 game_data/scenarios |
| DUOLINK_STORY_MODE | mock / ollama / director. 기본 mock |
| DUOLINK_OLLAMA_MODEL | 게임 모델. 기본 qwen3.5:9b |
| DUOLINK_OLLAMA_CONTEXT / TIMEOUT | 기존 게임 context / timeout |
| DUOLINK_DEV_OLLAMA | 기존 A 개발 bridge opt-in. 기본 0 |
| DUOLINK_MEDIA_OLLAMA_MODEL | bridge용 별도 모델. 기본 gemma4:26b |
| DUOLINK_GENERATION | generation 서비스 초기화 opt-in. 기본 0 |
| DUOLINK_ASSET_DIRECTORY | 기본 Media DB 옆 assets |
| DUOLINK_SQLITE_JOURNAL | 기본 DELETE. 기존 WAL 수정 버전 가드 유지 |
| DUOLINK_INTERNAL_TOKEN | 내부 서비스 전용 자격. 없으면 내부 API 차단 |
| DUOLINK_REVIEW_TOKEN / REVIEWER_ID | 별도 내부 검수 자격/식별자 |
| DUOLINK_FIREBASE_AUTH / PROJECT_ID | 기존 Firebase verifier opt-in. 기본 비활성화 |
| GOOGLE_APPLICATION_CREDENTIALS | Git 외부의 기존 서버 서비스 계정 경로 |
| DUOLINK_STORAGE | s3일 때만 storage 설정. generation=1도 필요 |
| DUOLINK_S3_BUCKET / REGION / ENDPOINT / PREFIX | 기존 private/versioned S3 transport 설정 |
| DUOLINK_CORS_ORIGINS | 기존 게임 CORS origin. 미디어로 전역 확대하지 않음 |

동일 경로·hardlink 등 같은 파일을 두 DB로 사용하면 구성을 거부합니다. 기존 실제 DB를 자동 이전하거나 가져오지 않습니다. 명시한 상대 경로는 process cwd 기준이므로 일관된 cwd 또는 절대 경로를 사용합니다.

Firebase 설정 시 기존 FirebaseGateway가 verifier를 만들고 정상/실패 종료 때 정리합니다. 미설정 시 브라우저 인증은 차단됩니다. 제품 기본값에 fake verifier나 자동 관리자 권한은 없습니다. Game Bearer, Firebase ID token, 내부 미디어 및 reviewer 토큰은 별개이며 Firebase UID와 게임 세션 소유권을 자동 연결하지 않습니다.

## API와 도구

기본 31개 operation과 단일 `/docs`·`/openapi.json`을 유지합니다. Game 오류는 detail.code, Media 오류는 기존 최상위 code 형식입니다. session 응답은 no-store, Media browser 응답은 private/no-store와 Vary 정책을 유지합니다. 개발 bridge를 켜면 기존 개발 전용 경로가 추가되며 기본 31개와 구분합니다.

- `tools/serve_api.py`: 기본 제품 API 실행기.
- `tools/serve_firebase.py`: 같은 제품 API 실행기의 호환 별칭. 자격을 자동 만들지 않음.
- `tools/serve_review.py`: 같은 제품 API의 review endpoints. 기본 인증 차단 유지.
- `tools/serve_review.py --standalone`: 기존 one-use 로컬 operator console을 보존한 명시적 개발 모드. 제품과 구분하고 별도 DB/자산을 지정.
- `tools/start_firebase_app.ps1`: 기존 Firebase 개발 UI와 통합 API. `-PythonExe`, `-NodeExe` 지원. 실제 계정 설정 필요.
- `tools/start_review_console.ps1`: 기본 제품 review API. 예전 콘솔은 `-Standalone`으로만 실행. `-Open`은 이 모드 전용.
- `tools/start_mock_web.ps1`: 기존 mock UI. Node 버전 확인 및 `-NodeExe`/DUOLINK_NODE 지원.
- 기존 ComfyUI 실행기는 독립 설치를 참조하며 변경하지 않았습니다. 자동 실행하지 않습니다.

기존 frontend UI·HTTP adapter는 보존했습니다. A의 `contracts/game-api.md` 등 제안 계약과 B의 실제 `docs/API_CONTRACT.md`에는 차이가 있습니다. 후속 adapter 작업 전에는 실제 게임 API 연결 완료로 가정하지 않습니다.

## Worker

API startup은 GPU/upload worker를 실행하지 않습니다. 승인된 환경에서 기존 generation CLI를 별도 실행하는 형태:

```powershell
# backend cwd; 기존 모델 경로와 권한을 확인한 후 사용
python -m app.workers.generation --database '<media DB>' --assets '<asset directory>' --models '<existing model directory>' --base-url http://127.0.0.1:8188
```

WorkflowRegistry/ModelVerifier, GPU lease, 취소·epoch fence를 유지합니다. Ollama/ComfyUI와 모델을 API 환경에 섞어 재설치하지 않습니다.

## 테스트

저장소 루트에서 `python tools/run_backend_checks.py`를 사용하면 fixture scope를 분리한 네 pytest 호출과 시나리오 로더를 실행합니다. backend cwd 직접 명령:

```powershell
python -m app.services.scenario_loader
python -m pytest -q -p no:cacheprovider tests_game
python -m pytest -q -p no:cacheprovider tests_media
python -m pytest -q -p no:cacheprovider tests_integration
python -m pytest -q -p no:cacheprovider tests_product
```

pytest 기본 testpaths에도 네 디렉터리가 포함됩니다. 기존 549개와 제품 설정 시험을 별도 집계합니다. tests_support의 fake는 검증 도구에서만 사용하며 제품 app은 import하지 않습니다.

```powershell
# 저장소 루트; 새 label을 사용하며 기존 runtime을 덮어쓰지 않음
python tools/validation/validate_http.py --label review_run
python tools/validation/validate_ollama.py --label optional_real_model
```

HTTP 도구는 기존 94건 의미와 실제 기본 제품 launcher smoke 11건을 확인합니다. 신규 임시 DB·기존 합성 PNG fixture만 사용하고 시작한 서버만 종료합니다. 실제 Firebase/S3·개인 미디어에 접속하지 않습니다. 선택 실모델 도구는 GPU 유휴와 기존 모델 설치 조건 미충족 시 대화를 보내지 않고 미수행으로 기록합니다.
## Role A voice and image update foundation

The root keeps the existing 31 operations and adds eight /api/voice operations. Voice profiles use the separate media DB; game schema/scenarios are unchanged. DUOLINK_VOICE=0 and DUOLINK_VOICE_ENGINE_CONFIGURED=0 are safe defaults; DUOLINK_VOICE_DIRECTORY selects private local storage. The API never imports torch/qwen_tts or starts a GPU worker. Product DEVELOPMENT_CONFIRMED synthesis remains closed pending B ownership/message confirmation, even with the engine flag set. Synthetic validation explicitly opts in via the app factory only.

New operator tools require an existing media DB and reject game DB paths read-only before opening for writes. import_generated_images.py is dry-run by default and does not grant quality/public approval. Actual imports/Firebase credentials/model workers require separate operational authorization. tools/start_firebase_app.ps1 preserves the unified server and frozen Python/Node resolvers, supports RuntimeDirectory and PythonPath as an alias for PythonExe, and keeps the voice engine off. tools/serve_firebase.py accepts an explicit runtime directory or DUOLINK_RUNTIME_DIRECTORY without changing existing configured paths.

New synthetic real HTTP/component UI validation: python tools/validation/validate_role_a_updates.py --artifacts-dir <private-output> --label <new-label> --node <portable-node.exe> --browser. The fixture Vite config and e2e-fixtures HTML are validation-only; the product entry does not import the synthetic identity adapter. No real Firebase/model/personal audio is used.


## Preserving regression output

`python tools/run_backend_checks.py --output <new-private-run-directory>` requires a
new output path. Existing result directories, empty directories, files and path
collisions are rejected before any child suite starts. The default
`.local/backend-checks` works once; repeat runs must select a new `--output` path.
Do not delete or reuse prior evidence to make a run succeed.

The successful output layout is unchanged: `scenarios.txt`, suite `.txt`/`.xml`,
`summary.json`, and independent runtime children. Existing readers of those files
can keep using the explicitly selected run directory. Direct pytest runs also
protect missing default Game/Media DBs; no seed DB is required for a clean checkout.
