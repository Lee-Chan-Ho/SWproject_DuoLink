# 생성 큐·구성·검토 서버 검증 · v0.2 · 2026-11-26

## 현재 결론

T033 영속 생성 worker와 T034 서버 검색/구성, T036 품질 검토 서버를 구현했다. 이전 backend 107개 통과 기록에 이어, 사용자의 게임 종료/재개 지시 후 **T035 실제 ComfyUI GPU 시험 3건을 완료했다.** UI는 수정하지 않았다.

## 실제 GPU 결과

근거: [실행 JSON](generation-real-gpu-2026-11-26.json), run `d4959a0000644e6397cd488fb851c363`. RTX 4070 Laptop 8GB, PyTorch 2.10.0+cu130, 기존 ComfyUI 가상환경과 disable-dynamic-vram으로 실행했다. 시작 전 nvidia-smi free 7946MiB이며 최대 VRAM 벤치마크는 수행하지 않았다.

| 항목 | 결과 |
|---|---|
| 실제 접수 후 응답 유실 + lease 61초 경과 + worker 재생성 | 동일 prompt/attempt로 회수, 재제출 없음, PRIVATE/REVIEW_PENDING |
| 실제 제출 후 취소 | 원격 완료까지 조정한 뒤 CANCELLED, 자산 등록 0 |
| 실제 제출 후 scope 삭제 | 늦은 완료 후 CANCELLED, 자산 등록 0 |

정상 종료 run의 제출은 3회이고 각 작업 attempt는 1개다. 취소/삭제 작업의 Comfy 실행은 12.053초/11.977초였다. 응답 유실 복구 사례의 0.047초는 첫 실패 run에서 이미 생성된 동일 입력의 Comfy 캐시 재사용이며 신규 생성 속도로 간주하지 않는다. 첫 run에서는 실제 샘플링을 수행해 27.398초에 PNG를 생성했지만 Windows subfolder의 역슬래시를 차단해 수집이 실패했다. 경로를 정규화한 뒤 절대 경로/UNC/drive/상위 경로 차단을 유지하도록 수정했다.

Comfy 자신의 모델 상주 VRAM을 외부 앱의 점유로 오인하는 선행 조건도 수정했다. available = min(total, vram_free + max(0, torch_vram_total - torch_vram_free))이며 이미 free에 포함된 allocator cache를 중복 계산하지 않는다. 실제 외부 앱 점유는 여전히 제외한다. 변경한 client 시험 17개를 한 번 실행해 통과했다. 전체 기존 suite는 반복하지 않았다.

수집한 1024×576 학교 배경을 확인했으며 자동 품질 승인/게임 적용은 하지 않았다. 원본은 `.local/generation-integration/d4959a0000644e6397cd488fb851c363/assets/attempts/f1df477509bd4a6cb6a831983a47b8c9/10.png`에 있다. 실제 B 계약·브라우저 reviewer·캐릭터 변형/알파 생성 경로·클라우드 왕복은 이번 시험 범위 밖이다.

## 구현/실패 주입 검증

- SQLite generation schema v2와 품질 검토 schema v3, 기존 v1 저장소와 호환되는 초기화/복원을 추가했다.
- 미커밋 candidate에서 실행하지 않으며 commit 후에만 작업을 접수한다. 접수 중복·전체 10/owner 2 한도·부분 접수·FIFO·단일 GPU lease를 검증했다.
- lease/heartbeat·제출 전 attempt ledger·PREPARING/SUBMITTING 분리, 실제 POST 응답 유실·재시작 시 같은 prompt UUID/attempt/hash 확인과 재제출 방지를 구현했다. 원격 실행이 불명확하면 슬롯을 유지한다.
- 취소·scope 삭제·lease 교체·참조 권한/버전 철회·시간 제한을 주입해 결과 등록이 차단되는 것을 확인했다. Comfy 전체 interrupt는 호출하지 않는다.
- PNG의 실제 디코딩·바이트/픽셀/해상도·인물 투명도, attempt별 불변 파일과 등록 멱등성을 확인한다. 결과는 PRIVATE/REVIEW_PENDING이며 자동 표시/공유하지 않는다.
- 적합하고 승인된 기존 자산은 재사용하며 미검토/다른 scope/다른 사건·외형·스타일/누락 캐시는 제외한다. 같은 context에서 독립 요소 결과를 병합하고 과거 context의 완료는 새 턴의 head를 바꾸지 않는다.
- 별도 로컬 검토 capability, reviewer body 위조 거부·원본 읽기 감사·asset version CAS·동시/중복 결정·품질/공유/공개/재사용 분리·거절/차단 fallback을 검증했다. 실제 브라우저 reviewer 인증은 아직 없다.

## 최초 준비 당시의 대기 기록

최초 ComfyUI 시작 시 comfy_aimdo.control.init의 simple_vram_headroom 인자 호환성 오류를 확인했다. 설치 파일/의존성을 갱신하지 않고 `--disable-dynamic-vram` 옵션을 준비했으며 이후 실제 시험에서 성공을 확인했다. 시작 스크립트는 PyTorch가 설치된 ComfyUI/.venv/Scripts/python.exe를 우선 선택하도록 수정했다.

다른 게임 프로세스가 GPU 메모리를 사용 중인 것을 확인했다. 사용자는 “게임 종료 후 GPU로 검증”, 이어 “게임 종료 하기 전까지 다른 작업 하고 있어”라고 지정했다. 이후 게임을 종료하거나 모델을 해제하지 않았고 실제 생성 요청도 보내지 않았다. 다른 작업으로 검토 서버·운영자 CLI·실패 주입 검증을 진행했다.

준비한 도구:

- `tools/start_comfy_generation.ps1`: 기존 설치를 loopback/전용 input/output/user 폴더로 숨김 실행한다. 기존 8188 listener가 있으면 두 번째 프로세스를 만들지 않는다.
- `tools/validate_generation.py`: 격리된 fixture DB/scope에서 실제 Comfy 요청 후 응답 유실을 주입하고, lease 만료/worker 재구성·동일 prompt 복구·제출 뒤 취소·scope 삭제를 확인한다. 원자료는 `.local/generation-integration/<run_id>/result.json`에 남긴다. 결과를 자동 품질 승인하지 않는다.
- `tools/review_assets.py`: 별도 환경 변수의 로컬 검토 자격으로 목록/원본/결정을 실행한다. frontend에 키를 넣지 않는다.

## 남은 경계

실제 B 게임 commit/outbox·세션 verifier와 현재 장면 우선순위 신호는 합의/연결 전이다. 현재 브라우저의 Ollama 개발 대화에서 자동 이미지를 생성하는 연결을 완료했다고 보지 않는다. ReviewPage와 브라우저 reviewer 세션, cloud 동기화, 물리 삭제/고아 파일 정리도 후속 단계다.

Pillow 13.0.0을 고정 의존성에 추가했다. [공식 release notes](https://pillow.readthedocs.io/en/stable/releasenotes/index.html), [Comfy server routes](https://docs.comfy.org/development/comfyui-server/comms_routes)와 설치된 server.py의 prompt UUID/extra_data 동작을 확인했다. source/모델 해시 검증은 실제 worker preflight에 연결했다. 실제 GPU 결과와 측정 한계는 위 실제 GPU 결과 절에 기록했다.
