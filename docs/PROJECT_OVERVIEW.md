# 듀오링크 프로젝트 개요

최신 완료 여부와 검증 수치는 [현재 상태](PROJECT_STATUS.md), 단계별 후속 작업은 [개발 계획](DEVELOPMENT_PLAN.md), 과거 실패와 결정 근거는 [개발 이력](DEVELOPMENT_HISTORY.md)을 확인한다. 이 문서는 전체 구조를 설명하며 후보를 배포 완료로 표시하지 않는다.

2026-12-08 역할 B 단독 개발은 HOTFIX4에서 종료·동결 승인됐다. 실제 사용자는 여러 후보를 정상 이어하기로 연결해 HAPPY 엔딩에 도달했다. 기술 검증·실제 도달과 자유 플레이 품질을 구분하며 전체 제품은 PARTIAL, 최종 사용자 품질·출시 승인은 PENDING이다. backend 개발 결과 보존과 A/B 통합 준비 단계이며 통합 제품의 출시 완료를 의미하지 않는다.

## 게임과 개발 방식

듀오링크(SWproject_DuoLink)는 2인 개발 PC 웹 기반 AI 인터랙티브 연애 시뮬레이션이다. 최종 시나리오는 **우리의 마지막 학기**다. 현대 한국 대학교 4학년 마지막 학기에 처음 만난 두 사람이 팀 프로젝트와 진로·졸업·졸업 이후의 삶을 겪는다. 자연어 자유 채팅으로 진행하며 선택지 버튼으로 스토리를 결정하지 않는다.

주요 세계관·사건·엔딩은 사전 설계하고, 일상 대화와 작은 상황을 Story AI가 생성하는 혼합형 방식이다. AI가 만든 말과 실제 승인된 사건·약속은 구분한다.

히로인 한서윤은 시작 시점 23세, 시각디자인학과 4학년이며 브랜드/콘텐츠 디자이너 진로를 고민한다. 책임감 있고 신중하며 상대의 의견과 자신의 경계를 존중한다. 첫 만남에는 존댓말을 사용하고 관계에 따라 말투가 달라진다. 외형·얼굴·의상 디자인·목소리는 역할 A의 결정 영역이다. 플레이어 성격·외형은 임의 고정하지 않는다.

| 구성 | 범위 |
| --- | --- |
| 챕터 | 첫 만남 / 함께하는 팀 프로젝트 / 친구에서 연인으로 / 취업과 미래에 대한 고민 / 졸업과 새로운 시작 / 졸업 이후의 사랑 |
| 사건 | 메인 18개, 서브 12개. 완료와 긍정 결과를 구분하고 보상을 중복 지급하지 않음 |
| 주요 장소 | 8곳. 강의실·도서관·카페·캠퍼스·축제 장소·공원·집·회사. 실제 데이터의 ID와 이동 정책 사용 |
| 엔딩 | NORMAL, BAD, HAPPY 세 가지 결말 |

모든 플레이어가 CH.06에 진입하는 것은 아니다. 고백 거절이나 낮은 점수만으로 BAD/NORMAL을 자동 발생시키지 않는다. 정상적인 거절·의견 차이에 자동 감점하지 않는다.

## 시스템과 역할

```text
React 자유 채팅/설정/LOG
  → Bearer 인증·request_id·expected_state_version
  → FastAPI 게임 API
  → 명시적으로 선택한 Story AI(OpenAI 우선 / Ollama 별도)의 제안
  → Action Resolver의 발화·문맥 검증
  → Game Director의 규칙·동의·사건 승인
  → 상태/대사/보상/receipt를 SQLite 트랜잭션 저장
  → state/final/LOG를 웹 화면에 반영
```

Memory는 공개된 이름·전공·진로와 취향, 실제 사건·약속의 근거를 사용한다. 설정값 전체를 캐릭터가 처음부터 아는 것으로 처리하지 않는다. 회상만 하는 턴은 저장 기록으로 답하고 Story AI 호출 없이 대화 로그와 상태 버전을 기록한다. 회상에 관계 보상을 주지 않는다. 세션 간 기억은 공유하지 않는다.

하나의 FastAPI 서버가 게임·미디어·인증·음성 라우트를 구성하지만 게임 SQLite와 미디어 SQLite는 분리된다. `media_backend/`로 서버를 나누는 과거 제안은 현재 구조가 아니다. Ollama와 ComfyUI는 외부의 독립 프로세스이며 API 시작이 worker 실행을 뜻하지 않는다.

역할 B는 시나리오·스키마·엔진·관계/이동·저장·Story AI/Memory·게임 API와 B 웹 연동을 담당한다. 역할 A는 시각 디자인·ComfyUI·Image Manager·미디어 관리자·Firebase 인증·Voice AI/TTS를 담당한다. 최종 자산과 계정 소유권 연결은 두 역할의 계약 확인이 필요하다.

## 기술과 API

Python/FastAPI/Pydantic/SQLite, React/TypeScript/Vite/Zod를 사용한다. 기존 Python/Node 버전과 실제 모델 환경은 PROJECT_STATUS.md에서 관리한다. 미디어에는 자산 등록·승인/조회, scene/context 소유권 검증과 내부 작업 API가 있고, Voice API/worker 기반과 Firebase 로그인 화면도 존재한다.

게임의 주요 경로는 `POST /api/sessions`, `GET /api/sessions/{session_id}`, `POST /api/sessions/{session_id}/turns`, `GET /api/sessions/{session_id}/messages`다. 기본 게임 인증은 세션 Bearer capability이며 Firebase UID와 자동 연결된 것으로 간주하지 않는다.

최종 시나리오 opt-in에서는 `GET /api/sessions/{session_id}/final`, `POST /api/sessions/{session_id}/profile`을 추가한다. final은 현재 진행/장면 표현을 제공하고 기존 state의 엄격한 응답 형식은 유지한다. 프로필 변경은 메시지 추가 없이 state_version을 증가시킬 수 있다. LOG 개수를 무조건 version의 두 배로 계산하지 않는다. 자세한 기존 계약은 [API_CONTRACT](API_CONTRACT.md), [장면 계약](../contracts/scene.md), [미디어 계약](../contracts/media-api.md), [음성 계약](../contracts/voice-api.md)을 참고한다.

## 구현과 후속 범위

S3 릴리스에는 최종 시나리오 데이터·진행 엔진, 세 엔딩·저장, 실제 Ollama processor, 공개 정보 Memory, 플레이어 설정 및 React backend 게임 화면이 구현되어 있다. 기존 데모 시나리오도 유지한다. S3는 GitHub의 integration/duolink 브랜치에 반영됐다. 상세 검증 결과는 STATUS를 확인한다.

최종 장면은 character/location/outfit/emotion/event/ending/CG 후보를 내부 매핑한다. 승인 자산이 없으면 placeholder를 사용하며 `asset_status=UNAPPROVED_MAPPING_ONLY`, `generation_allowed=False`를 유지한다. 현재 최종 게임 화면을 승인 이미지·실제 음성 통합 완료로 설명하지 않는다. 실제 ComfyUI 생성·최종 이미지 연결·Voice/TTS 합성·Firebase 계정별 게임 소유권·운영 배포는 후속 검증 및 통합 범위다.

스토리 원본과 이미지 제작 명세를 기준으로 구현하며, 공개 문서에 비공개 공유 원문·사용자 기록·증거 inventory를 복사하지 않는다.

## R5 당시 내부 진행 기능과 검증 범위

OpenAI는 현재 최종 게임의 우선 Story AI 경로이고 기존 Ollama는 자동 전환 없이 별도 실행 경로로 보존한다. R5는 현재 사건의 소개·공동 작업·실제 참여·결과 확인 기회를 내부에 기록한다. 작업·일정·Memory 원장을 복제하지 않고 기존 Director의 승인과 단일 요청 저장을 사용한다. 별도 새로운 엔진이나 SQL 테이블을 도입하지 않았다.

CH2에서는 발표 준비와 실제 수행을 분리하고, 현재 소식·졸업 등 사전 설계된 상황을 게임이 제시할 수 있다. NPC의 미확정 제안은 실제 수행·동의·관계 변경과 다르다. R5 당시에는 기존 final.situation/day로 상황·날짜를 표시했고 실제 시계·새 시간표·narrator LOG·A의 이미지/음성/인증 통합을 완료로 보지 않았다. 당시 결과는 CPU 구현·검증이었으며 이후 실제 검증과 R6의 별도 Narration은 아래 이력 및 PROJECT_STATUS와 구분한다.


## R6 동결본의 활동과 Narration

역할 B 동결본은 모델 의미 제안의 실제 근거와 서버 권한을 분리하고, 검증된 저위험 공동 활동을 기존 Director에 연결한다. 중요한 관계 선택·보상·엔딩 규칙과 기존 시나리오 원문은 유지한다. 모델은 DB를 직접 수정하지 않는다. OpenAI API 우선·Ollama 별도 예비 실행을 보존하며 자동 장애 전환은 제공하지 않는다.

Narration은 승인된 활동·이동·사건·장면의 표현이다. 별도 원장에 대사·상태·receipt와 원자적으로 저장하고 opt-in `GET /api/sessions/{session_id}/timeline`에서 기존 대사와 서버 순서로 합친다. 기존 `/messages`의 PLAYER/CHARACTER 계약은 유지한다. React 화면과 LOG는 Narration을 별도 유형으로 표시하며 TTS에는 CHARACTER만 전달해야 한다. 임의 모델 사실을 Narration으로 우회해 상태나 Memory를 변경하지 않는다.

실제 GPT·Moderation·React 검증과 자동 시험, 과거 결과 재사용 및 사용자 품질 승인은 구분한다. 원격 frontend 후속 변경·역할 A 이미지/CG/음성/Firebase 통합은 이번 후보에 포함하지 않는다. 정확한 최신 판정은 PROJECT_STATUS를 기준으로 한다.

R6 종료 검토에서 Narration과 활동/이동 보완은 구현됐으나 전체 판정은 PARTIAL이다. 고정 후보의 실제 세 엔딩, 변경을 포함한 진단 자유 플레이, 최종 동일 후보 전체 재검증과 사용자 승인을 구분한다. 최신 숫자·한계·후속 범위는 PROJECT_STATUS를 따른다.
