# 이미지 모델·실험 조건 매트릭스 v0.1.0

확인일: 2026-11-25. 김준혁 A 파트 우선 개발 방향은 실사풍이다.
이는 사용자의 후속 지시이며 이전 예비 결과를 팀 최종 결정으로 소급하지 않는다.
다른 두 후보의 기록과 FR-070~071 비교/팀 결정 요구사항은 유지한다.

## 후보와 적용 상태

| 역할 | 후보 | 라이선스 표시/출처 | 필요 파일·노드 | 상태 |
|---|---|---|---|---|
| 현재 실사 우선·세 스타일 예비 탐색 | Z-Image-Turbo | [Apache-2.0](https://huggingface.co/Tongyi-MAI/Z-Image-Turbo) | UNET 약 11.46GiB + Qwen 약 7.49GiB + ae 약 0.31GiB, Comfy 기본 UNET/CLIP/VAE loader | 설치·생성 검증, 정확 크기/해시는 model-lock.json |
| 2D 특화 비교 후보 | Animagine XL 4.0 | [OpenRAIL++](https://huggingface.co/cagliostrolab/animagine-xl-4.0) | SDXL 계열 checkpoint, CheckpointLoaderSimple + SDXL 조건/샘플러. 다운로드 파일·용량·권장 조건은 실행 전 고정 | 미설치·미검증 |
| 3D풍 범용 비교 후보 | SDXL base 1.0 | [OpenRAIL++](https://huggingface.co/stabilityai/stable-diffusion-xl-base-1.0) | SDXL checkpoint, 기본 loader/샘플러. 실제 3D 시스템이 아닌 3D풍 프롬프트 적합성 실험 | 미설치·미검증 |
| 실사 대안 | RealVisXL V5.0 | [OpenRAIL++](https://huggingface.co/SG161222/RealVisXL_V5.0) | SDXL 계열 checkpoint, 기본 loader/샘플러. 다운로드 파일·용량·권장 조건은 실행 전 고정 | 미설치·미검증 |
| 투명 PNG 후처리 | Comfy-Org BiRefNet | [MIT](https://huggingface.co/Comfy-Org/BiRefNet) | 444473596 bytes, LoadBackgroundRemovalModel → RemoveBackground → InvertMask → JoinImageWithAlpha | SHA256 대조·실제 RGBA 검증 |

라이선스는 해당 공개 모델 카드의 표시를 기록한 것으로, 추가 모델 채택 시 그 파일의 라이선스 전문과
조건을 함께 보관한다. 미설치 후보의 적합성/성능은 보장하지 않는다.
현재 실행 core는 ComfyUI 0.46.2, 별도 custom node 설치 없이 기본 노드로 구성한다.
현재 가중치의 정확한 식별은 [model-lock.json](model-lock.json), 실행별 입력/노드는 workflow.json으로 남긴다.

## 공통 조건과 권장 조건

동일 성인 가상 인물·캠퍼스·장비를 유지한다. 사용자 입력을 workflow/경로로 치환하지 않는다.
공통 해상도는 후보가 모두 지원하는지 확인한 뒤 배경 1024×576, 인물 세로 832×1216을 출발 제안으로 둔다.
이번 실사 검증은 768×1152와 832×1216을 모두 실행했다. 최종 생성 해상도는 미확정이다.
모델별 권장 해상도·샘플러·steps·CFG·프롬프트 문법은 각 카드에 맞춰 별도 프로파일에 고정한다.
같은 steps/seed가 서로 다른 모델에서 같은 연산량/인물/품질을 뜻하지 않는다.

조건별 cold 1회와 warm 최소 3회로 시작하고, 가능하면 10회로 늘린다.
시간 순서 편향을 줄이기 위해 스타일별 실행 순서를 순환하고 실패/재생성도 표본에 포함한다.
AC 전원·전원 모드·팬/열 안정화·동시 GPU 앱을 기록하고, 미고정 조건은 미측정으로 표시한다.
현재 예비 실험은 이 반복/전원 조건을 완료하지 않았다.

## 평가·판정 기록

| 항목 | 판정/기록 방식 |
|---|---|
| 전신 구도 | 머리·양손·신발·프레임 여백, 알파 bbox와 수동 확인 |
| 외형/성인 설정 | 기준 얼굴·머리·체형과 명확한 성인 외형을 담당자 검토 |
| 변형 | 표정·포즈·의상별로 요청 반영과 얼굴 보존을 따로 평가. seed 고정만으로 일관성 합격 처리 금지 |
| 투명도 | PNG decode, RGBA, 실제 alpha 0~255, 배경/인물 표본·가장자리/머리카락·발 확인 |
| 합성 | 독립 배경+인물, 크기·발 anchor·원근·조명·그림자·UI 가독성. Comfy 예비 합성과 실제 게임 검증 분리 |
| 비용 | queue/적재/생성/후처리/다운로드/검토/재생성 구분, GPU 장치 MiB·샘플 간격·온도·파일 크기 |
| 재사용 | 기준 외형/표정/의상/style/version·권한 일치 시 기존 자산 검색, 파일 해시 중복과 외형 적합성 구분 |

최소 품질/성능의 최종 수치와 팀 선정은 미확정이다.
기술 성공·담당자 품질 검토·팀 스타일 결정을 서로 다른 상태로 기록한다.
