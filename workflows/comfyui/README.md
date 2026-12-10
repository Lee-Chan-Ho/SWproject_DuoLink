# ComfyUI API workflow 시험판 v1

이 폴더의 JSON은 ComfyUI 0.46.2에서 시험한 API 형식 노드 그래프다.
UI 배치 정보가 있는 편집기 형식과 구분한다. `/prompt` 요청의 `prompt` 본문으로 사용한다.
실험 실행 도구는 `tools/comfy_benchmark.py`다. `registry-v1.json`과 `backend/app/image_manager/workflow_registry.py`에 서버 내부 레지스트리를 추가했다. 영속 worker·게임 생성 서비스 연결은 후속 T033~035다.

- `character/zimage-portrait-birefnet-v1.json`: 832×1216 실사 전신 생성 후 원본/투명 PNG 저장.
- `character_variant/zimage-img2img-v1.json`: 기준 이미지 latent에 img2img 적용 후 배경 제거.
- `postprocess/birefnet-rgba-v1.json`: 기존 이미지에서 마스크를 추출하고 RGBA 저장.
- `postprocess/layer-composite-v1.json`: 독립 배경과 RGBA 인물 합성. 실제 게임 렌더러 검증과 별도다.
- `scene/zimage-scene-v1.json`: 선행 배경 실험과 같은 기본 그래프로 고정한 배경/사건용 시험 레시피. 새 사건 CG의 실제 실행/품질 검증은 아직 하지 않았다.

레지스트리는 5개 recipe의 v1·목적·정적 해상도/배치/모델·노드·입력 binding과 파일 SHA256을 고정한다. 레지스트리 자체와 model-lock 파일도 SHA256을 대조한다. 실제 설치된 대형 모델 파일의 재해시는 이 build 함수가 대신하지 않으며 worker의 실행 전 확인에서 연결한다.
가변 입력은 목적별 텍스트/seed와 참조 변형의 denoise(0.35~0.85)뿐이다. 모델/그래프/경로/노드/해상도/steps는 대화에서 바꿀 수 없다. 참조 파일명은 현재 접근 scope/epoch·품질/활성 검사를 통과한 서버 resolver의 SHA256으로 만들고 출력 경로는 서버 job ID로 결정한다.
기준 외형은 선행 실험의 `experimental-photoreal-v1`과 기준 RGBA 해시로 기록하되 REVIEW_PENDING이다. 최종 외형/모델/스타일 선정은 T052에서 팀 결정 후 반영한다. build 결과도 REVIEW_PENDING이며 자동으로 제출·승인·게임 반영하지 않는다. 레지스트리에는 현재 공개 HTTP route가 없다.

`reference_character.png`·`background.png`·`character_rgba.png`는 운영자가 제공할 입력 예시다.
실행별 실제 참조 파일은 `.local/<experiment>/<run_id>/workflow.json`에 보존한다.
재실행 전 입력 파일과 모델 이름을 확인한다. 게임 대화가 이 이름이나 그래프를 임의 변경하도록 노출하지 않는다.

BiRefNet은 전경=1 마스크를 출력하지만 JoinImageWithAlpha는 입력 마스크를 반전하므로,
RemoveBackground 뒤의 InvertMask를 유지해야 한다. LoadImage의 두 번째 출력은 이미 반전된 알파 마스크이므로
합성 그래프에서는 이를 그대로 JoinImageWithAlpha에 전달한다.
실제 배경 0·인물 중심 254·완전 불투명 255 및 합성 결과로 방향을 확인했다.

img2img 0.5에서는 미소가 반영됐으나 포즈/의상은 미반영이었다. 0.85 추가 시험 결과는
`experiments/photoreal-followup-results-2026-11-25.md`에 기록한다.
참조 이미지 img2img만으로 장기적인 동일 인물 보존을 보장하지 않는다.
