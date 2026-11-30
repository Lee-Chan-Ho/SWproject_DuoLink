# 듀오링크 프로젝트 개요

최신 완료 여부와 검증 수치는 [현재 상태](PROJECT_STATUS.md), 단계별 후속 작업은 [개발 계획](DEVELOPMENT_PLAN.md), 과거 실패와 결정 근거는 [개발 이력](DEVELOPMENT_HISTORY.md)을 확인한다. 이 문서는 전체 구조를 설명하며 후보를 배포 완료로 표시하지 않는다.

## 게임과 개발 방식

듀오링크(SWproject_DuoLink)는 2인 개발 PC 웹 기반 AI 인터랙티브 연애 시뮬레이션이다. 최종 시나리오는 **우리의 마지막 학기**다. 현대 한국 대학교 4학년 마지막 학기에 처음 만난 두 사람이 팀 프로젝트와 진로·졸업·졸업 이후의 삶을 겪는다. 자연어 자유 채팅으로 진행하며 선택지 버튼으로 스토리를 결정하지 않는다.

주요 세계관·사건·엔딩은 사전 설계하고, 일상 대화와 작은 상황을 Story AI가 생성하는 혼합형 방식이다. AI가 만든 말과 실제 승인된 사건·약속은 구분한다.

히로인 한서윤은 시작 시점 23세, 시각디자인학과 4학년이며 브랜드/콘텐츠 디자이너 진로를 고민한다. 책임감 있고 신중하며 상대의 의견과 자신의 경계를 존중한다. 첫 만남에는 존댓말을 사용하고 관계에 따라 말투가 달라진다. 외형·얼굴·의상 디자인·목소리는 역할 A의 결정 영역이다. 플레이어 성격·외형은 임의 고정하지 않는다.

| 구성 | 범위 |
| --- | --- |
| 챕터 | 첫 만남 / 함께하는 팀 프로젝트 / 친구에서 연인으로 / 취업과 미래에 대한 고민 / 졸업과 새로운 시작 / 졸업 이후의 사랑 |
| 사건 | 메인 18개, 서브 12개. 완료와 긍정 결과를 구분하고 보상을 중복 지급하지 않음 |
| 주요 장소 | 8곳. 강의실·도서관·카페·캠퍼스·축제 장소·공원·집·회사. 실제 데이터의 ID와 이동 정책 사용 |
| NORMAL | 실제 연애 경험 없이 졸업 후 각자의 길을 선택한 사건 결과 |
| BAD | 실제 교제 성립 이후 유효한 이별 |
| HAPPY | 교제·필수 사건·점수·상호 미래 합의·프로포즈 수락 |

모든 플레이어가 CH.06에 진입하는 것은 아니다. 고백 거절이나 낮은 점수만으로 BAD/NORMAL을 자동 발생시키지 않는다. 정상적인 거절·의견 차이에 자동 감점하지 않는다.

## 시스템과 역할

```text
React 자유 채팅/설정/LOG
  → Bearer 인증·request_id·expected_state_version
  → FastAPI 게임 API
  → Story AI(Ollama)의 제안
  → Action Resolver의 발화·문맥 검증
  → Game Director의 규칙·동의·사건 승인
  → 상태/대사/보상/receipt를 SQLite 트랜잭션 저장
  → state/final/LOG를 웹 화면에 반영
```

Memory는 공개된 이름·전공·진로와 취향, 실제 사건·약속의 근거를 사용한다. 설정값 전체를 캐릭터가 처음부터 아는 것으로 처리하지 않는다. 직접 회상과 실제 모델 생성은 구분하고 회상에 관계 보상을 주지 않는다. 세션 간 기억은 공유하지 않는다.

하나의 FastAPI 서버가 게임·미디어·인증·음성 라우트를 구성하지만 게임 SQLite와 미디어 SQLite는 분리된다. `media_backend/`로 서버를 나누는 과거 제안은 현재 구조가 아니다. Ollama와 ComfyUI는 외부의 독립 프로세스이며 API 시작이 worker 실행을 뜻하지 않는다.

역할 B는 시나리오·스키마·엔진·관계/이동·저장·Story AI/Memory·게임 API와 B 웹 연동을 담당한다. 역할 A는 시각 디자인·ComfyUI·Image Manager·미디어 관리자·Firebase 인증·Voice AI/TTS를 담당한다. 최종 자산과 계정 소유권 연결은 두 역할의 계약 확인이 필요하다.

## 기술과 API

Python/FastAPI/Pydantic/SQLite, React/TypeScript/Vite/Zod를 사용한다. 기존 Python/Node 버전과 실제 모델 환경은 PROJECT_STATUS.md에서 관리한다. 미디어에는 자산 등록·승인/조회, scene/context 소유권 검증과 내부 작업 API가 있고, Voice API/worker 기반과 Firebase 로그인 화면도 존재한다.

게임의 주요 경로는 `POST /api/sessions`, `GET /api/sessions/{session_id}`, `POST /api/sessions/{session_id}/turns`, `GET /api/sessions/{session_id}/messages`다. 기본 게임 인증은 세션 Bearer capability이며 Firebase UID와 자동 연결된 것으로 간주하지 않는다.

최종 시나리오 opt-in에서는 `GET /api/sessions/{session_id}/final`, `POST /api/sessions/{session_id}/profile`을 추가한다. final은 현재 진행/장면 표현을 제공하고 기존 state의 엄격한 응답 형식은 유지한다. 프로필 변경은 메시지 추가 없이 state_version을 증가시킬 수 있다. LOG 개수를 무조건 version의 두 배로 계산하지 않는다. 자세한 기존 계약은 [API_CONTRACT](API_CONTRACT.md), [장면 계약](../contracts/scene.md), [미디어 계약](../contracts/media-api.md), [음성 계약](../contracts/voice-api.md)을 참고한다.

## 구현과 후속 범위

독립 S1/S2 후보에는 최종 시나리오 데이터·진행 엔진, 세 엔딩·저장, 실제 Ollama processor, 공개 정보 Memory, 플레이어 설정 및 React backend 게임 화면이 구현되어 있다. 기존 데모 시나리오도 유지한다. 실제 릴리스 반영 여부와 S3 결과는 STATUS가 기준이다.

최종 장면은 character/location/outfit/emotion/event/ending/CG 후보를 내부 매핑한다. 승인 자산이 없으면 placeholder를 사용하며 `asset_status=UNAPPROVED_MAPPING_ONLY`, `generation_allowed=False`를 유지한다. 현재 최종 게임 화면을 승인 이미지·실제 음성 통합 완료로 설명하지 않는다. 실제 ComfyUI 생성·최종 이미지 연결·Voice/TTS 합성·Firebase 계정별 게임 소유권·운영 배포는 후속 검증 및 통합 범위다.

스토리 원본과 이미지 제작 명세를 기준으로 구현하며, 공개 문서에 비공개 공유 원문·사용자 기록·증거 inventory를 복사하지 않는다.
