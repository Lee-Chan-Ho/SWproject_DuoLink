# A 내부 생성·검토 계약 · v0.1 · 2026-11-26

이 문서는 구현된 서버 내부 경계이며 실제 B 세션 verifier/outbox 합의 완료를 뜻하지 않는다. 브라우저 GameApi나 ImageJobResult 공용 DTO와 구분한다. UI는 변경하지 않았다.

## 접수와 실행

- `DUOLINK_GENERATION=1`과 기존 `DUOLINK_INTERNAL_TOKEN`이 모두 있어야 생성 내부 API를 사용한다. Origin이 붙은 브라우저 호출은 거부한다.
- `POST /api/internal/media/compose`: ComposeRequest(owner_scope/epoch, scene, body, generation spec)를 받아 registry/purpose/입력/참조 권한을 검증한다. 반환값은 `prepared` 식별/해시와 B가 저장할 `request` 기본 구성/의도다. 준비 자체는 GPU 작업을 만들지 않는다.
- 기존 `POST /api/internal/media/commits`: B의 확정 outbox와 동일 candidate/hash/의도일 때만 context를 활성화하고 작업을 접수한다. 외부 게임 저장이 끝난 뒤 큐가 가득 찼다면 확정 receipt는 보존하고 429/retryable을 반환한다. 같은 event 재전달은 중복 작업 없이 잔여 접수를 이어간다.
- `GET /api/internal/media/jobs/{job_id}?owner_scope=...&owner_epoch=...`: 내부 상태/asset IDs/cancel_version/last_error만 반환한다. graph/원문 prompt/파일 경로/credential은 반환하지 않는다.
- `POST /api/internal/media/jobs/{job_id}/cancel`: owner_scope/epoch를 확인해 논리 취소한다. 실행 중인 Comfy 전체 interrupt를 호출하지 않는다.
- 기존 `GET /api/internal/media/contexts/{context_id}/head`: 해당 context의 구성과 pending_job_ids를 읽는다. A가 B의 현재 게임 context 포인터를 바꾸지 않는다.

worker는 별도 프로세스다. SQLite 파일은 같은 실행 호스트에서만 공유한다. GPU 슬롯은 DB당 하나이며 외부 Comfy 큐가 비어 있고 외부 앱 점유를 제외한 가용 GPU 예산이 5GiB 이상일 때만 새 작업을 제출한다. 이 예산에는 Comfy 자신의 active 할당량을 더하되 이미 free에 포함된 allocator cache는 중복 계산하지 않는다. 다른 앱을 종료하거나 그 모델을 해제하지 않는다. 현재 장면 우선순위의 실제 B 신호는 연동 합의 전이므로 현재 기본 정책은 접수 FIFO다.

```powershell
# worktree 루트에서, 기동된 ComfyUI와 실제 모델 경로를 확인한 뒤 실행
backend/.venv/Scripts/python.exe tools/validate_generation.py --help
# 모듈 실행은 backend 디렉터리를 기준으로 한다.
Set-Location backend
.venv/Scripts/python.exe -m app.workers.generation --database ../.local/app-dev/media.sqlite --assets ../.local/app-dev/assets --models $env:DUOLINK_MODEL_DIRECTORY
```

전체/소유 범위의 접수 중 작업 한도는 10/2, lease/heartbeat는 60/15초, 실행 확인 기한은 300초다. 참조 업로드는 PREPARING, 실제 prompt 전송 직전은 SUBMITTING으로 영속 기록한다. SUBMITTING 뒤 응답 유실·프로세스 재시작은 같은 prompt UUID·attempt ID·graph hash로 큐/이력을 조회한다. 흔적이 없다는 이유로 POST를 재시도하지 않는다. 종료 여부를 모르는 동안 GPU 슬롯도 유지한다. Comfy 이력을 지운 경우에는 별도 운영자 확인이 필요하며 자동 재제출하지 않는다.

생성 결과는 최종 출력 node 한 장을 최대 32MiB/8,294,400픽셀의 PNG로 실제 디코딩한다. 인물/배경 제거 목적은 알파의 완전 투명 영역과 가시 영역을 확인한다. 파일은 attempt 전용 경로에 불변 저장하며 scope/epoch·lease·취소 개정·참조 버전을 재검증한 뒤 PRIVATE/REVIEW_PENDING으로 등록한다. 실패한 시도의 미등록 파일은 임의 공개/삭제하지 않는다. 물리 삭제/고아 정리는 후속 작업이다.

## 최종 게임에서 본인 이미지 표시

최종 게임의 이미지 API는 Firebase 게임 세션 소유자에게 확정 장면과 일치하는 비공개 워커 결과를 제공한다. 워커의 PNG·크기·알파 검사, 이미지 해시, 소유자 및 장면 조건을 확인한다. 검토 상태와 공유·재사용 범위는 그대로 유지한다. 일반 배경·캐릭터 레이어는 턴 번호만 달라지고 장면 개정과 표시 조건이 같으면 이어서 사용할 수 있다. 이벤트 CG는 현재 context에 한정한다.

B의 커밋은 최종 게임의 `context_id`, 게임 세션 ID, 상태 버전 및 장면 개정을 사용한다. 첫 이미지 목록 요청에서 접수된 intent를 조회할 수 있게 연결한다. 목록의 `pending: true`는 화면의 주기적 재확인에 사용한다. 이 경로는 신규 작업의 허용·접수와 ComfyUI 기동을 수행하지 않는다.

## 품질 검토

별도 `DUOLINK_REVIEW_TOKEN`과 설정된 `DUOLINK_REVIEWER_ID`를 로컬 운영자의 검토 capability로 사용한다. 내부 서비스 토큰과 같은 값은 거부한다. 실제 브라우저 reviewer 세션 인증은 아직 연결하지 않는다. 프런트엔드나 VITE 변수에 이 키를 넣지 않는다.

- `GET /api/internal/media/reviews/pending`: 활성 소유 범위의 검토 대기 메타데이터 최대 100개.
- `GET /api/internal/media/reviews/assets/{asset_id}/content`: 검토 원본 읽기. 읽기 감사 기록을 남기고 no-store로 반환한다.
- `POST /api/internal/media/reviews`: ReviewDecision(review_id/asset_id/expected_asset_version/action/decision/reason/checks). actor는 요청 body가 아닌 서버 설정에서 정한다. 같은 review ID/내용은 같은 결과이며 다른 내용/과거 버전은 409다.

QUALITY 승인에는 scene_fit/composition/style, 인물에는 추가 appearance/anatomy/alpha의 통과 항목이 필요하다. 품질 승인 후에도 PRIVATE/OWNER 재사용이며 공유 승인은 별개다. SHARE 승인만으로 PUBLIC이 되지 않는다. 공개는 후속 소유자 동의/게시 정책에서 수행한다. 거절/차단/공유 철회는 기존 head의 부적합 참조도 대체하고 새 원본 접근/재사용을 차단한다. 품질 결정·감사·asset version·후속 이벤트는 함께 저장하고 실제 구성 적용은 다시 scope/버전/target intent를 확인한다.

```powershell
# 키는 로컬 프로세스 환경에서만 설정한다. 이 도구가 값을 출력하지는 않는다.
backend/.venv/Scripts/python.exe tools/review_assets.py list
backend/.venv/Scripts/python.exe tools/review_assets.py download --asset-id asset_example --output .local/review/asset_example.png
backend/.venv/Scripts/python.exe tools/review_assets.py decide --body-file .local/review/decision.json
```

실제 ReviewPage/브라우저 인증·재생성 조작(T037), 프런트엔드 검토 접근성 시험(T038), 실제 cloud 업로드/동기화는 아직 완료하지 않았다. 검토를 통과한 파일도 현재 개발 클라이언트가 실제 B 자산 content API에서 가져오는 연결은 후속 통합 경계다.


DUOLINK_MODEL_DIRECTORY는 각자의 ComfyUI 모델 디렉터리 절대 경로로 지정한다. 모델 파일과 개인 PC 경로는 이 브랜치에 포함하지 않는다.
