# DUOLINK A 파트 실제 생성 예비 검증

작성일: 2026-11-25 (KST) · 버전: 0.1.0 · 담당: 김준혁

## 검증 범위

실제 로컬 API를 통해 smoke 1회와 세 스타일 × 배경/캐릭터 6회를 실행했다.
각 케이스 표본은 1개다. 기존 Z-Image-Turbo의 동일 파라미터에서 스타일 문구만 달리한 탐색으로,
스타일별 전용 모델 비교와 E-T01/E-T02 완료를 대신하지 않는다. 모든 결과는 REVIEW_PENDING이다.

## 실행 환경

| 항목 | 실제 확인 |
|---|---|
| 장비 | Lenovo Legion Pro 5i / RAM 64GB |
| GPU | NVIDIA RTX 4070 Laptop GPU / 8188MiB / driver 580.88 |
| 서버 | ComfyUI 0.46.2 / localhost:8188 / 노드 1077개 |
| 런타임 | Python 3.13.12 / torch 2.10.0+cu130 / comfy-aimdo 0.6.0 |
| 모델 | z_image_turbo_bf16 / qwen_3_4b / ae |
| 샘플링 | 8 steps / CFG 1 / res_multistep / simple / AuraFlow shift 3 |
| 재현 입력 | style_preflight.json / seed 20261125 / run별 workflow.json |
| 생성 동시성 | 1 |

Desktop 실행 후 설치된 core의 `.venv`로 백엔드를 별도 시작했다.
기존 standalone-env는 현재 core와 맞지 않아 실행에 실패했으며, 설치 패키지를 변경하지 않고
Desktop의 현재 `.venv`로 전환해 API와 생성 성공을 확인했다. 출력은 작업 브랜치의 `.local/`에 둔다.

## 실측 결과

| 케이스 | 해상도 | 제출~다운로드·검증(s) | 샘플 최대 VRAM(MiB) | PNG(bytes) | run_id |
|---|---|---:|---:|---:|---|
| smoke 실사 인물 | 512×512 | 22.49 | 7015 | 246201 | fb37bfab4b774d2fb7c91b22722f9407 |
| 2D 배경 | 1024×576 | 13.33 | 7023 | 798585 | af1bb0b660ec46a0a023e24c086c4f14 |
| 2D 인물 | 1024×1024 | 19.35 | 7247 | 700947 | 4d8fc76f2c244f53840226cd1d98eda0 |
| 3D풍 배경 | 1024×576 | 13.72 | 6991 | 651977 | 71c06e3e005f40a88952bb8e8a2504cd |
| 3D풍 인물 | 1024×1024 | 19.42 | 7055 | 729447 | 3489784626f24375b39a9588aa10c60b |
| 실사 배경 | 1024×576 | 12.32 | 6927 | 815992 | ec1c100921954dc894fa6abeeacd86f2 |
| 실사 인물 | 1024×1024 | 19.47 | 7087 | 796361 | 64f715509e5e4423841a8f5bfde632d6 |

7/7 API 작업과 PNG 디코딩에 성공했다. 모든 파일은 RGB이며 알파 투명 영역은 없다.
시간은 로컬 제출·큐·필요한 적재·생성·1초 간격 history 확인·다운로드·디코딩을 포함한다.
단계별 적재/생성 시간 분리, 배경 제거, 사람의 품질 검토, 재시도 비용은 미측정이다.
smoke는 최초 실행이므로 후속 실행과 같은 조건으로 비교할 수 없다.
GPU 수치는 1초 간격 장치 전체 사용량이며 프로세스 전용/연속 최대치가 아니다.
소수 표본의 시간 차이를 스타일 성능 순위로 해석하지 않는다. 전원 모드·열 안정화 조건은 미고정이다.

## 캐릭터 3장 시각 점검

2D와 실사 결과는 `full body` 요청에도 하체가 프레임 밖으로 잘렸다.
3D풍은 전신이 보이나 머리와 신체 비율이 다른 후보와 크게 다르고 어려 보이는 표현이 있어
성인 외형의 명확성과 게임 외형 규격을 추가 검토해야 한다.
세 이미지의 스타일 표현 차이는 보이나 참조 이미지/identity 제어를 쓰지 않아 동일 인물 유지 검증은 아니다.
배경 3장은 생성·파일 검증까지 수행했으며 인물 부재·배치 공간·레이어 조화의 시각 평가는 남아 있다.
캐릭터는 투명 PNG 후처리와 가장자리 검토 전이므로 게임 제공 자산으로 승인하지 않는다.

## 후속 실험과 결정

1. 인물용 세로 해상도와 전신 프레이밍, 성인 비율 기준을 공통/권장 조건으로 분리한다.
2. 스타일별 후보 모델과 라이선스·필요 용량을 검토하고 고정 workflow·버전으로 반복 측정한다.
3. 표정·포즈·의상 변형에 기준 이미지를 연결해 외형 일관성을 확인한다.
4. core의 LoadBackgroundRemovalModel/RemoveBackground 노드는 확인했으나 가중치가 없어 실행하지 않았다.
   호환 가중치·후처리 workflow를 검증하고 RGBA 실투명·머리카락/손 가장자리를 측정한다.
5. 독립 배경·캐릭터의 합성, 실제 렌더러 교체/복원, 파일 재사용을 검증한다.
6. 전체 자산 확보 시간과 품질 기준을 팀이 검토한 후 StyleDecision을 남긴다.

현재 모델의 공식 자료와 workflow: [Z-Image-Turbo](https://huggingface.co/Tongyi-MAI/Z-Image-Turbo),
[ComfyUI 공식 가이드](https://docs.comfy.org/tutorials/image/z-image/z-image-turbo).
추가 검토 후보는 [Animagine XL 4.0](https://huggingface.co/cagliostrolab/animagine-xl-4.0),
[SDXL base](https://huggingface.co/stabilityai/stable-diffusion-xl-base-1.0),
[RealVisXL V5.0](https://huggingface.co/SG161222/RealVisXL_V5.0)다.
추가 후보는 아직 다운로드·실행하지 않았다. SDXL의 3D풍 적합성도 실험 대상이며 전용 3D 모델로 확정하지 않는다.

## 도구 검증

`python -m unittest discover -s tools -p 'test_*.py' -v`: 4 tests 통과.
검증 항목은 해상도 거부, 실제 알파·손상 파일 판정, 기존 작업 시 제출 금지,
응답 유실과 명시적 거절의 구분·이력 보존·자동 재제출 방지다.
로컬 gallery/CSV는 `python tools/report_benchmark.py`로 재생성한다.
