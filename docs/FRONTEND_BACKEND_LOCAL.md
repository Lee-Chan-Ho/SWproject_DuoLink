# React ↔ B 게임 API 로컬 실행

`backend`는 실제 역할 B의 Bearer 게임 세션 API를 호출하는 브라우저 모드다. `http`는 역할 A의 기존 제안 계약이며 별도 경로로 보존한다. `mock`, `ollama` 개발 모드도 유지한다. 브라우저 모드는 서버의 Story AI 실행 모드를 결정하지 않는다.

## 실제 서버 (PowerShell 터미널 1)

통합 worktree 루트에서 실행한다. 기존 공통 Python 3.13.2와 설치된 모델을 사용하며 패키지나 모델을 설치하지 않는다. 실제 모델 실행 전 다른 GPU 작업의 유휴 여부를 확인한다.

```powershell
$taskRoot = (Get-Location).Path
. .\tools\resolve_python.ps1
$taskPythonPath = Join-Path (Split-Path $taskRoot -Parent) 'SWproject_DuoLink_compatibility\.venv\Scripts\python.exe'
$taskPython = Resolve-DuoLinkPython -PythonExe $taskPythonPath
$taskRuntime = Join-Path $taskRoot ('.local/game-preview-' + (Get-Date -Format 'yyyyMMdd-HHmmss'))
New-Item -ItemType Directory -Path $taskRuntime -ErrorAction Stop | Out-Null
# 아래 설정은 현재 터미널 프로세스에만 적용된다. .env를 자동으로 읽지 않는다.
$env:DUOLINK_DB_PATH = Join-Path $taskRuntime 'game.sqlite3'
$env:DUOLINK_DATABASE_PATH = Join-Path $taskRuntime 'media.sqlite3'
$env:DUOLINK_ASSET_DIRECTORY = Join-Path $taskRuntime 'assets'
$env:DUOLINK_STORY_MODE = 'director'
$env:DUOLINK_OLLAMA_MODEL = 'qwen3.5:9b'
$env:DUOLINK_OLLAMA_TIMEOUT = '60'
$env:DUOLINK_DEV_OLLAMA = '0'
$env:DUOLINK_GENERATION = '0'
$env:DUOLINK_FIREBASE_AUTH = '0'
$env:DUOLINK_STORAGE = 'local'
foreach ($taskName in @('DUOLINK_INTERNAL_TOKEN','DUOLINK_REVIEW_TOKEN','DUOLINK_FIREBASE_PROJECT_ID')) {
    Remove-Item -LiteralPath ('Env:' + $taskName) -ErrorAction SilentlyContinue
}
& $taskPython .\tools\serve_api.py --host 127.0.0.1 --port 8000
```

Ctrl+C로 서버를 정상 종료한다. 같은 세션을 복원하려면 같은 DB 경로 환경변수를 유지한 터미널에서 마지막 서버 명령만 다시 실행한다. GPU를 쓰지 않는 제품 경로 확인은 `DUOLINK_STORY_MODE=mock`으로 명시해 실행할 수 있다. 그 결과는 실제 모델 검증과 구분한다.

## React (PowerShell 터미널 2)

통합 worktree 루트에서 시작한다. Firebase 로그인 화면 대신 독립된 로컬 탭 게임 화면을 연다.

```powershell
. .\tools\resolve_node.ps1
$taskNode = Resolve-DuoLinkNode
$env:PATH = (Split-Path $taskNode -Parent) + ';' + $env:PATH
$env:VITE_AUTH_MODE = 'local'
$env:VITE_GAME_API_MODE = 'backend'
$env:DUOLINK_API_TARGET = 'http://127.0.0.1:8000'
Set-Location .\frontend
& $taskNode .\node_modules\vite\bin\vite.js --host 127.0.0.1 --port 5173
```

브라우저에서 `http://127.0.0.1:5173`을 연다. 새 게임은 `director_demo` 최신 버전으로 생성된다. Vite `/api` proxy는 단일 FastAPI 서버를 향한다. 기존 A 개발용 Ollama bridge를 호출하지 않는다. `VITE_AUTH_MODE=firebase`에서는 기존 FirebasePortal의 Mock 게임 경로가 우선이며 B 세션을 계정 소유 게임으로 전환하지 않는다.

## 저장과 복구

탭의 `sessionStorage`에 세션 ID, Bearer capability 및 미확정 요청만 저장한다. Firebase UID·로컬 개발 archive와 연결하지 않는다. 일반적인 완료 대화/상태 전체를 브라우저에 archive하지 않는다. 미확정 요청에는 재전송에 필요한 입력문이 포함된다. 토큰·스토리·인증 응답을 콘솔, HAR, trace, Git에 내보내지 않는다.

같은 탭 새로고침 후 `이어하기`는 실제 상태와 LOG를 읽는다. 탭 종료 후 복원은 보장하지 않는다. 저장소가 차단되면 안내하며, 미확정 payload를 보존할 수 없으면 턴 POST를 보내지 않는다. 기존 세션은 새 게임을 시작해도 서버에서 삭제하지 않는다.

턴 응답이 유실되면 자동 재전송하지 않는다. `최신 상태와 LOG 확인`은 조회만 하며, 성공을 버전 증가로 추정하지 않는다. `동일 요청 다시 확인`은 보관한 request_id/version/message 그대로 POST한다. 종료 직전 요청도 같은 방식으로 확인할 수 있다. 상태 충돌은 최신 상태를 확인한 뒤 플레이어가 입력을 다시 검토해야 한다.

새 게임 생성에는 idempotency가 없다. 생성 응답/토큰을 받지 못하면 자동 복구할 수 없으며 재생성은 별도 세션을 만들 수 있다.

## 표시 및 범위

서버의 장소·캐릭터·감정·사건·엔딩을 표시한다. director_demo v2의 도서관/카페/캠퍼스는 중립 배경으로 구분한다. `local_b_*` context/composition은 화면 내부 임시값이다. 미디어 권한이나 서버 context가 아니며 이미지 생성에 사용하지 않는다. 백엔드 모드에서는 과거 대화의 음성 재생 및 실제 개인 음성/이미지 요청을 하지 않는다.

NORMAL/BAD/HAPPY는 서버 ending_id로만 판정한다. 종료 후 새 입력을 UI/Store 양쪽에서 차단하며 LOG와 새 게임은 유지한다. DTO 정수는 JavaScript의 정확한 정수 범위(2^53−1)까지 수용하고 범위를 벗어나면 반올림 대신 응답 오류로 차단한다.

턴 POST timeout은 최대 180초 모델 호출과 한 차례 재생성을 고려한 370초다. 조회/생성은 각 15초다. 별도 상태/LOG를 일관되게 읽기 위해 최대 두 차례 state→LOG→state 조회를 하며 변경이 계속되면 미확정 상태를 유지한다.

## 검증 명령

기존 설치 환경에서 실행한다. `$taskPython`, `$taskNode`는 위 resolver로 지정한다. 검증 출력은 Git 밖의 새 폴더를 사용한다.

```powershell
& $taskPython .\tools\run_backend_checks.py --output '<private-audit>/backend'
& $taskPython .\tools\validation\validate_http.py --label '<new-simple-label>' --artifacts-dir '<private-audit>'
Set-Location .\frontend
& $taskNode .\node_modules\vitest\vitest.mjs run
& $taskNode .\node_modules\typescript\bin\tsc --noEmit
& $taskNode .\node_modules\vite\bin\vite.js build
& $taskNode .\e2e-backend\real-game.mjs --python $taskPython --artifacts '<private-audit>/browser' --label '<new-simple-label>'
```

실제 Edge E2E는 새 임시 DB에서 실제 Uvicorn/Vite와 기존 8.2 자연어 경로를 사용한다. 결정론적 proposal provider는 검증 서버에서만 주입되며 제품 기본 경로에 포함하지 않는다. 모든 서버는 자체 stop 파일로 종료한다. trace/HAR/video는 생성하지 않는다. 기존 label/runtime을 덮어쓰지 않는다. 선택적 `--ollama true`는 사전에 GPU 유휴·설치 모델·다른 Ollama 작업 부재를 확인한 경우에만 실행한다. `--visual true`는 2턴과 두 PC 해상도만 짧게 확인한다.
