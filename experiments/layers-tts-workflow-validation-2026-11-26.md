# 레이어·필수 TTS·워크플로 레지스트리 구현 검증 · 2026-11-26

사용자 요청에 따라 플랜 순서의 실행 가능한 작업을 진행했다. T025~030과 T032를 완료했으며 전체 61개 중 34개 완료다. spec v0.5.1의 필수 요구사항은 축소하지 않았다. plan v1.9.0, 상세 설계 v1.3.0, 데이터 모델 v0.5.0으로 갱신했다.

## 레이어와 구성

`LayeredScene`은 1920×1080 논리 좌표에서 viewport contain 비율, center/bottom_center 앵커, 기준 높이/scale, 요소별 z-index/visible을 적용한다. 배경과 투명 인물·효과를 독립 로드하고 오류 안내/재시도는 canvas 배율 밖에서 표시해 가독성을 유지한다. 대화/주요 조작은 이미지 위에 유지한다. FULL_CG는 기존 레이어를 제거하고 단일 이미지를 표시한다.

`PresentationStore`는 승인 snapshot을 활성화하고 context·session/turn·scene revision·head revision과 대상 요소를 검사한다. 서로 다른 요소의 동시 결과는 대상이 바뀌지 않았을 때만 rebase하고 같은 요소의 과거 결과는 거부한다. 구성 patch는 GameStore 대사/입력을 바꾸지 않는다. 개발 adapter는 composition patch를 기존 브라우저 archive에 저장한다. HTTP의 승인 presentation 조회 함수는 준비했지만 실제 B endpoint는 여전히 대기다.

원본 SVG 시험 인물 실루엣을 개발 catalog에 추가했다. 두 인물/전경의 z-order, 효과 제거, 숨김, 배경만 교체할 때 인물 재로드 없음, FULL_CG 왕복, 독립 patch/복원을 단위 검증했다. 실제 Edge에서 인물 비율 resize·이어하기와 누락 시 대화 유지를 확인했다. ComfyUI 미승인 실험 이미지를 게임 자산으로 승격하지 않았다.

## 필수 음성 제어

`TtsController`는 앱 큐에서 하나씩 브라우저에 전달한다. 전체·플레이어·NPC의 세 boolean, 중지·설정 저장/복원, message 중복/과거 재생 방지, 취소 세대/늦은 콜백 fence를 구현했다. 현재 화자 OFF는 그 화자를 취소하고 다른 화자의 대기는 유지한다. 다른 화자가 재생 중이면 해당 발화를 취소하지 않는다. 전체 OFF/중지/세션·장면 전환은 큐를 비운다. 중지는 설정을 바꾸지 않는다.

기본 설정은 전체 OFF/플레이어·NPC ON이다. UI 우측 음성 설정에서 변경하고 새로 확정된 대사부터 읽는다. LOG·이어하기·OFF 동안 관찰한 과거 대사는 ON 후 재생하지 않는다. 현재 구현은 설치된 로컬 한국어 음성을 선택하며 없거나 재생이 거부되면 안내하고 텍스트 진행을 유지한다. 시작 10초/완료 180초 watchdog과 미리듣기 중복 클릭 방지를 포함한다.

실제 Edge에서 `Microsoft Heami - Korean (Korean)` / ko-KR / localService=true를 조회했다. 앱의 한국어 미리듣기가 네이티브 start/end 이벤트를 발생시켰다. 최종 두 짧은 문장 시험의 시작은 약 152/238ms, 종료는 약 5020/5101ms다. 소표본·고정 문장이며 일반 지연/품질 보장이 아니다. 이후 2026-11-26 사용자가 “잘 들렸어.”라고 실제 음성 출력 청취를 확인했다. 긴 대사 발음·개별 제어·장면 전환의 전체 수동 시연은 아직 남아 T031은 미완료로 유지한다. [청취 확인 절차](../frontend/tests/manual-korean-tts.md)를 참조한다.

## 워크플로 레지스트리

서버 내부 `WorkflowRegistry`에 배경/사건, 인물, 참조 변형, 배경 제거, 합성의 5개 recipe v1을 등록했다. registry/원본 workflow/model-lock 파일 해시, 허용 노드와 목적별 입력 binding, 실험 기준 외형/참조 해시를 고정했다. 모델/경로/노드/해상도/steps 변경을 허용하지 않고 텍스트/seed·변형 denoise만 제한된 범위에서 받는다. 참조는 현재 scope/epoch·품질/활성 검증을 거친 서버 resolver의 content digest로 파일명을 만든다. 결과 출력 경로는 서버 job ID로 결정한다.

build는 순수 그래프 준비이며 GPU 제출·품질 승인·게임 반영을 하지 않는다. 신규 scene recipe는 선행 실험 기본 그래프에서 도출했으며 이번에 실제 ComfyUI로 재실행하지 않았다. 현재 설치 모델 전체의 파일 재해시/실행 전 검사는 worker와 연결해야 한다. 실험 기준 외형과 build 결과는 REVIEW_PENDING이며 최종 팀 스타일/외형 선정 T052와 구분한다.

## 검증 결과

- 프런트엔드 Vitest 87개 통과, TypeScript/프로덕션 build 통과.
- 백엔드 pytest 55개 통과. 신규 21개는 고정 recipe·해시 변조·입력/목적/버전·참조 scope/epoch/품질/활성을 검증한다.
- Edge PC 1366×768/1920×1080 전체 브라우저 24개 통과. 네이티브 한국어 preview 2개는 실제 엔진이며 설정/대화 큐 시험의 모의 음성과 구분한다.
- 실제 gemma4:26b Ollama 이어하기·맥락/LOG 복원 1개 통과(전체 테스트 약 53.9초). 이 테스트의 기본 음성은 OFF다.
- `.local/ui-qa/layers-pc-1366.png`, `voice-pc-1366.png` 등의 스크린샷을 확인했다. 안내를 canvas 밖으로 옮긴 뒤 전체 회귀를 재실행했다.
- `git diff --check` 통과. commit/push는 수행하지 않았다.

## 다음 단계와 의존성

다음 개발은 T033~035의 영속 job/lease·단일 GPU 실행·제출 불명 조정·서버 자산 검색/구성 patch와 실제 ComfyUI 통합이다. 앱의 대화가 현재 자동으로 새 이미지를 생성하는 상태는 아니다. 그 이후 기본 품질 검토 T036~038을 연결한다. 실제 B 계약/credential verifier T012·014, 실제 cloud credential/round-trip, 팀 최종 스타일 결정과 T031 청취 검증은 각각 남은 조건으로 관리한다. 선택적 계정·전체 관리자·음성 복제는 채택 전 착수하지 않았다.
