# DUOLINK A 미디어 서버·worker

## Firebase 인증 모드

사용자 제공 프로젝트 duolink-jun의 공개 웹 설정과 서버 key 경로를 분리했다. SDK는 firebase-admin 7.8.0이며 실제 token 서명/만료/철회·비활성 사용자와 현재 accountBindings/ownerScopes를 확인한다. 서버 key는 GOOGLE_APPLICATION_CREDENTIALS 경로로만 읽고 frontend에 전달하지 않는다. Firebase 기능은 DUOLINK_FIREBASE_AUTH=1과 프로젝트 ID가 있을 때만 활성화한다.

worktree 루트에서 `./tools/start_firebase_app.ps1 -KeyPath '<서버 키 파일 경로>'`로 웹 5181/API 8010을 실행한다. 이후에는 .local/firebase/connection.json의 경로를 재사용할 수 있다. 이는 로컬 경로만 저장한 파일이며 key 내용은 복사하지 않는다. 실제 API PID는 .local/firebase/api-process.json, 웹 PID는 processes.json을 참고해 그 프로세스만 종료한다.

Firestore 생성과 Authentication 계정 등록이 필요하다. 계정 역할 연결은 `tools/firebase_account.py --key '<경로>' --email '<등록 이메일>' --role USER`의 기본 dry run 결과를 보고 --apply로 적용한다. 관리자/검토자는 ADMIN/REVIEWER를 명시한다. 계정 생성/비밀번호 처리는 이 도구가 하지 않는다. 공개 목 계정을 실제 계정으로 만들지 않는다. 준비 확인은 tools/check_firebase.py로 읽기만 수행한다. [실제 확인 범위](../experiments/firebase-connection-2026-11-28.md)를 따른다.

Python 3.13.2, 고정 의존성 `uv.lock`, 이미지 검증 Pillow 13.0.0. 현재 UI를 변경하지 않고 서버 내부 생성/검토 경계를 구현했다. 실제 B credential/outbox·브라우저 reviewer·cloud는 연결 전이다.

## 자산 저장·조회·복구

로컬 담당자 검토 화면은 별도 loopback 콘솔이다. frontend를 빌드한 다음 worktree 루트에서 `./tools/start_review_console.ps1 -Open`으로 연다. 기존 DB/asset 경로는 `-Database`/`-Assets`로 선택한다. 서버의 내부/reviewer bearer를 브라우저에 넣지 않는다. 실행기가 만든 단일 사용 grant→HttpOnly cookie와 CSRF를 사용하며 실제 B reviewer 인증과 별개다. GPU worker를 실행하지 않고 재생성 요청은 AWAITING_CONTEXT_COMMIT으로만 기록한다. 구현·검증·종료 방법은 [검토 콘솔 기록](../experiments/review-console-2026-11-26.md)을 따른다.

S3 기능은 기본 비활성이다. `.env.example`의 DUOLINK_STORAGE=s3, bucket/region과 서버 SDK credential을 명시해야 한다. private access block 네 항목과 bucket versioning이 필수다. bucket을 자동 생성하거나 공개 URL을 발급하지 않는다. boto3 1.44.12를 고정했다.

backend 폴더에서 API와 동일한 DB/asset 경로로 실행한다. API 실행만으로 업로드 worker가 켜지지는 않는다.

```powershell
.venv/Scripts/python.exe -m app.workers.upload --database ../.local/app-dev/media.sqlite --assets ../.local/app-dev/assets --once
# --once를 생략하면 지속 처리. GPU를 사용하지 않는다.
```

내부 조회 경로는 GET `/api/internal/media/assets`, `/{asset_id}`, `/{asset_id}/content`이며 owner_scope/owner_epoch와 내부 bearer가 필요하다. 실제 B는 인증된 session에서 scope를 도출해야 한다.

`RecoveryService.backup(path)`는 SQLite 일관 백업과 SHA-256을 반환한다. `restore_backup_to_staging(backup, destination, expected_sha)`는 별도 파일에서 자산을 차단하고 작업을 취소한 상태로 복원한다. 기존 DB를 덮어쓰지 않는다. 검증되지 않은 manifest는 `quarantine_manifest`로만 저장한다. 누락 이미지 캐시는 현재 권한/버전과 remote head를 재검증하고 복구한다.

실제 클라우드 왕복은 미실행이다. 구현 범위와 후속 항목은 [저장·복구 기록](../experiments/cloud-roundtrip.md)을 참고한다.

T042 유지보수는 `tools/recover_assets.py --database <현재 DB> --assets <asset root>`의 scan → quarantine → reconcile-files 순서로 수행한다. scan은 후보만 기록하고 기본 유예는 24시간이다. 등록/활성 생성 파일과 링크 경로는 이동하지 않는다. backup/stage/activate·manifest-import/manifest-rebuild·events 명령도 제공한다. activate는 현재 권한 원본의 기존 asset에 검증된 캐시만 재연결하고, 권한이 확인되지 않으면 격리를 유지한다. 파일/권한을 백업 상태로 일괄 덮어쓰지 않는다. [단계별 명령·검증](../experiments/recovery-maintenance-2026-11-26.md)을 따른다.

## API 실행 설정

backend 디렉터리에서 실행한다. `.env.example`은 참고이며 자동으로 읽지 않는다.

```powershell
uv sync --frozen --cache-dir ../.local/uv-cache
$env:DUOLINK_DATABASE_PATH='../.local/app-dev/media.sqlite'
$env:DUOLINK_ASSET_DIRECTORY='../.local/app-dev/assets'
$env:DUOLINK_GENERATION='1'
# 실제 서버 프로세스 환경에 서로 다른 DUOLINK_INTERNAL_TOKEN / DUOLINK_REVIEW_TOKEN을 설정한다.
# 이 키를 VITE_ 설정이나 브라우저에 전달하지 않는다.
.venv/Scripts/python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

생성 플래그 또는 내부 credential이 없으면 생성 내부 호출을 거부한다. 검토는 별도 capability가 있어야 하며 Origin이 붙은 요청을 받지 않는다. 기본 익명 플레이어에게 검토 권한을 주지 않는다. API를 켜는 것만으로 GPU worker가 자동 시작되지는 않는다.

## Worker 실행

```powershell
.venv/Scripts/python.exe -m app.workers.generation --database ../.local/app-dev/media.sqlite --assets ../.local/app-dev/assets --models $env:DUOLINK_MODEL_DIRECTORY
```

동일 호스트의 API와 DB/asset 경로를 맞춘다. ComfyUI는 loopback에 준비한다. 외부 Comfy 큐가 비었고 외부 앱 점유를 제외한 GPU 가용량 5GiB 이상, 로컬 free 512MiB 이상일 때만 새 요청을 제출한다. Comfy 자체의 모델 상주 할당량은 가용 예산에 포함하고 allocator cache는 중복 계산하지 않는다. 사용자 게임 종료 후 실제 GPU 시험을 완료했다.

Ctrl+C는 worker 프로세스만 멈추며 원격 Comfy 실행을 전역 interrupt하지 않는다. 재시작은 같은 DB에서 attempt/lease를 조정한다. 응답 유실 뒤 큐/이력에 흔적이 없으면 무조건 재제출하지 않고 SUBMISSION_UNKNOWN을 유지한다. 검토 전 이미지는 PRIVATE/REVIEW_PENDING이며 frontend static/public 경로로 복사하지 않는다.

## 검토와 실제 검증

worktree 루트에서:

```powershell
backend/.venv/Scripts/python.exe tools/review_assets.py list
backend/.venv/Scripts/python.exe tools/review_assets.py download --asset-id asset_example --output .local/review/asset_example.png
backend/.venv/Scripts/python.exe tools/review_assets.py decide --body-file .local/review/decision.json
# 실제 GPU 사용이 가능한 때만:
./tools/start_comfy_generation.ps1
backend/.venv/Scripts/python.exe tools/validate_generation.py --models $env:DUOLINK_MODEL_DIRECTORY
```

검토 결정 예시는 asset의 실제 version에 맞춰 작성한다. 인물에는 appearance/anatomy/alpha 체크도 필요하다. SHARE 승인만으로 공개되지 않는다.

```json
{
  "review_id": "review_example",
  "asset_id": "asset_example",
  "expected_asset_version": 1,
  "action": "QUALITY",
  "decision": "APPROVE",
  "reason": "장면과 구도를 확인함",
  "checks": {"scene_fit": true, "composition": true, "style": true}
}
```

기본 SQLite journal은 DELETE다. schema v1 저장소는 generation v2로 확장하고 검토 서비스가 v3를 추가한다. 원본 DB와 결과 파일을 보관하며 테스트/실행 DB를 섞지 않는다. 삭제는 현재 논리 fence/접근 차단이며 원격/로컬 물리 정리는 후속 작업이다.

검증 기록은 [현재 기록](../experiments/generation-integration.md)을 따른다. Windows 경로/자체 모델 VRAM 판정 수정에 대해 client 시험 17개와 실제 GPU 3개 사례를 확인했다. 변경 범위 검증 후 전체 suite를 반복 실행하지 않았다.


DUOLINK_MODEL_DIRECTORY는 각자의 ComfyUI 모델 디렉터리 절대 경로로 지정한다. 모델 파일과 개인 PC 경로는 이 브랜치에 포함하지 않는다.
