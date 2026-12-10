# A 후속 개발 — 코드 구현 기록

2026-11-29 KST · frontend 브랜치 · 기준 2a26f80 · Task T050/T065~T069

## 적용 범위

사용자 후속 지시서를 실행 요청으로 적용했다. 이후 사용자가 모델 설치/실행
질문에 **우선 코드 구현만 진행**으로 정정하여 실제 모델 설치·다운로드·GPU
실행·기존 서버 재시작·실제 녹음/브라우저 조작은 하지 않았다. 원격 푸시/PR/
병합/배포·클라우드 업로드·원격 문서 쓰기도 하지 않았다.

새 frontend와 기존 a-style-experiments 구현을 비교했다. 구현 소스는 같았으며
차이는 공유용 문서/snapshot이었다. 기존 실행 DB·설정·모델·node_modules·venv를
복제/교체하지 않았다. 새 frontend 웹 의존성만 기존 lock의 205개 패키지를
오프라인 npm 캐시로 구성했다. CPU 백엔드 시험은 기존 Python 3.13.2 venv의
인터프리터/설치 패키지를 변경 없이 사용했고 새 코드와 임시 DB만 실행했다.

## T065 — 기존 실사 이미지 가져오기 코드

- 변경: backend/app/media_api/asset_import.py, assets.py,
  tests/test_asset_import.py, tools/import_generated_images.py,
  frontend/src/services/firebaseMedia.ts, pages/FirebaseAssetsPage.tsx.
- 배경 전용 import를 캐릭터/변형/EVENT로 확장했다. 인물 semantic 1명과 투명
  알파, EVENT 조건, 출력 해시·모델/워크플로·실험 파라미터를 확인/보존한다.
  이 근거는 운영자 입력에 따른 기록이며 워크플로 재실행 검증을 뜻하지 않는다.
- 기존 배경 ID 생성 규칙은 유지했다. 기본 dry run, 지정 runtime DB·자산 경로,
  실제 Firebase owner 확인, manifest 전체 사전 검증 후 명시 apply를 제공한다.
  PRIVATE / REVIEW_PENDING / NONE으로만 등록하고 기존 상태를 재승인하지 않는다.
  가져오기 근거는 소유자 상세에만 제공한다.
- 읽기 전용 기존 DB 확인: 승인 배경 2개, 인물/변형/EVENT 등록 0개. 두 배경의
  PNG 존재와 해시가 일치했다. 기본/미소/포즈/의상 실사 생성물이 기존 .local에
  존재한다. 기본 832×1216 후보를 시각 확인했으며 외형/품질 확정은 하지 않았다.
- 검증: Level 2~3, 임시 DB/합성 PNG의 9개 통과. 검토 전 차단·승인 후 인증
  catalog/원본·버전 변경·타인 차단·삭제 journal·중복 import·불투명/잘못된
  semantic/근거 누락/해시 변조 거부를 확인했다.
- 판정: 코드/Fixture 완료. 사용자 코드 전용 정정 이후 실제 캐릭터 DB 등록,
  사용자 품질 승인, 게임 화면 확인, EVENT 자산 확보는 수행하지 않았다(T069).

## T049/T050/T066 — 비공개 서버 음성 지원

- 변경: backend/app/voice/{audio,models,repository,engine,worker,api}.py,
  app/main.py, .env.example, tests/test_voice_consent.py,
  tools/run_voice_worker.py, voice-engine/{qwen_runner.py,README.md}.
- PCM 디코딩/길이/용량/샘플링·채널 변환·무음/클리핑 검증, 별도 boolean 동의,
  서버 동의 시점·정책·샘플 ID·프로필 버전/계정 revision, 현재 owner/auth/lifecycle
  검증, 프로필 교체/삭제와 관련 결과 정리, 멱등성·대기 한도·취소·요청 전 취소·
  중복 별칭·복구 deadline·늦은 worker 결과 차단을 구현했다.
- VoiceEngine 인터페이스와 격리 Qwen child adapter를 구현했다. 모델은 로컬
  디렉터리만 offline으로 읽고, worker는 명시 실행과 가용 VRAM 선행 확인을
  요구한다. 기존 서버 시작 시 모델이 실행되지 않으며 API도 기본 비활성이다.
- 검증: Level 3, 총 22개 고유 CPU Fixture 통과(마지막 20개 + 새 API 2개만 추가
  실행). 19개 단계에서는 동의/경합을 보완했고 이후 중복 별칭 취소를 추가했다.
  실제 GPU/마이크/자연인 음성은 사용하지 않았다.
- T050 시험 구현 완료. T049 전체는 부분 완료: 실제 모델/특징 추출 품질·성능·
  브라우저 실제 포맷·실제 복제 재생은 미검증이다. 임베딩 영속화는 채택 모델의
  직렬화 규격 확인 후 결정한다. 전체 계정 삭제/클라우드 정책은 별도다.

## T067 — 동의 UI와 기존 단일 TTS 큐

- 변경: frontend/src/services/voice/{serverVoice,useServerVoice,CloningSpeechDriver}.ts,
  browserSpeech.ts, TtsController.ts, useGameVoice.ts,
  components/voice/{ServerVoicePanel,VoiceSettings}.tsx, pages/GamePage.tsx,
  FirebasePortal.tsx, services/firebaseTransport.ts;
  tests/{cloning-speech,server-voice-client,firebase-transport}.test.ts,
  tests/server-voice-ui.test.tsx 및 직접 영향 기존 시험.
- 자동 업로드 없이 별도 동의+등록 버튼으로 WAV를 전송한다. 로컬 샘플 ID와
  서버 프로필이 일치하고 서버 엔진 설정/요청 토글/필수 TTS 설정을 모두 통과한
  새 플레이어 대사만 합성한다. 서버 삭제/교체/계정 변경/정지/문맥 변경 시
  기다리는 요청과 음성을 차단한다. 기본 TTS와 별도 자동재생 큐를 만들지 않았다.
- 기존 필수 전체·플레이어·NPC ON/OFF·중지·중복/과거 대사 차단을 유지한다.
  합성 시작 전 실패/70초 초과는 기본 한국어 TTS로 한 번 전환하고, 이미 일부
  재생한 대사는 처음부터 다시 출력하지 않는다. 오류가 텍스트 진행을 막지 않는다.
- 검증: Level 2~3, 프론트엔드 총 73개 고유 관련 시험 통과. 실행 묶음은
  음성 관련 5파일 49개, 변경 후 clone/UI/transport 28개(19개 중복),
  새 client 5개, 영향 Firebase portal/assets 10개다. 전체 suite는 실행하지 않았다.
  기본 모드 및 Firebase 모드 타입 검사/production build 통과. Firebase JS
  546.72kB(gzip166.78kB), 단일 chunk 500kB 경고는 비차단으로 남아 있다.
- 실제 브라우저/마이크/SDK 로그인/웹서버를 자동 조작하거나 재시험하지 않았다.
  실제 AudioContext WebM/MP4 변환과 모델 재생 성공을 주장하지 않는다.

## 모델 후보 조사와 측정 상태

Qwen3-TTS 0.6B Base의 공식 카드: Korean, Apache-2.0, 참조 음성 복제.
공식 저장소는 새 Python 3.12 환경과 x_vector_only_mode를 안내하며, 전사 없는
화자 특징 전용 방식은 품질 저하 가능성을 명시한다. PyPI 메타데이터는 qwen-tts
0.1.1 / transformers4.57.3 / accelerate1.12.0이었다. 조회 시 모델 revision은
5d83992436eae1d760afd27aff78a71d676296fc, 저장소 파일 합계 2,516,106,051 bytes다.
이는 전체 환경 설치 용량/의존성 잠금이나 실제 설치 성공을 뜻하지 않는다.

- https://huggingface.co/Qwen/Qwen3-TTS-12Hz-0.6B-Base
- https://github.com/QwenLM/Qwen3-TTS
- https://pypi.org/project/qwen-tts/0.1.1/

이번 읽기 전용 nvidia-smi: RTX4070 Laptop, 사용6226MiB / 여유1723MiB.
사용자에게 설명 후 설치/시험을 문의했으나 **코드만 진행**으로 답변받았다.
실제 로딩·추출·합성 지연·RTF·VRAM·RAM·한국어 발음·유사도·실패율 측정은 0회다.
다른 후보의 장비 성능/최종 라이선스 비교는 아직 하지 않았다. 현재 후보의
실행 성공을 확인하기 전 다중 모델 대량 설치/벤치마크를 진행하지 않는다.

## 잔여 게이트와 판정

| Task | 판정 | 선행 조건/다음 작업 |
|---|---|---|
| T065 | 코드/Fixture 완료 | 실제 인물 적용은 T069 |
| T066 | 코드/Fixture 완료 | 실제 모델 실행은 T068 |
| T067 | 코드/Fixture 완료 | 실제 포맷/음성 재생은 T068 |
| T068 | 보류 | 모델 설치·GPU·실제 샘플·서버 적용의 별도 승인 후 최소 실행 시험 |
| T069 | 부분/대기 | 기존 캐릭터 검토 대기 등록 → 사용자 품질/외형 확인 → 인증 게임 합성/재사용 확인; EVENT 후보 확보 |
| A-1/A-2 전체 | 미완료 | 위 실제 승인·실환경 게이트 충족 전 완료 선언 금지 |

기존 서버와 실행 폴더는 변경하지 않았으므로 현재 열린 웹에는 새 코드가 아직
반영되지 않는다. 실제 B, 클라우드 복원, 팀 최종 인물 규격은 계속 외부 의존이다.
클라이언트가 취소 요청을 전달하지 못하면 서버가 문맥 변경을 알 수 없어 이미
시작한 결과를 비공개로 저장할 수 있다. 클라이언트는 이 늦은 결과를 재생하지
않는다. 실제 B의 현재 문맥 검증을 통한 서버 등록 차단은 통합 계약 이후다.
현재 성능에 대한 실제 모델 측정은 승인 전이므로 생략했다. 단순 CSS 전체 개편·
전체 GPU 생성·기존 실계정 로그인 검증 반복도 변경 범위와 무관하여 생략했다.

## 후속 사용자 지시 — 웹 서버 반영

위 코드 전용 단계 이후 사용자가 서버 재시작을 명시 요청했다. 5181/8010 모두
비어 있음을 확인하고 새 frontend 코드로 웹/API를 숨김 시작했다. 실행기는
RuntimeDirectory/PythonPath를 명시 지정할 수 있도록 보완했고 기존 런타임의
DB·이미지·인증 설정·Python을 복제 없이 재사용했다. 음성 API는 활성화했고
엔진 설정/모델/GPU worker는 비활성이다. 새 음성 테이블만 기존 DB에 추가된다.
HTTP 확인: 로그인 웹200, health200, 새 CloningSpeechDriver 모듈200, 익명
voice/profile401. 실제 로그인/마이크/음성 업로드/모델 실행은 하지 않았다.
따라서 현재 웹에는 새 코드가 반영됐으며, 실제 모델 미검증 게이트는 유지한다.

## T070 — 관리자도 사용자 화면에서 시작

사용자가 관리/사용 화면을 보기 위해 재로그인하는 불편을 설명해 기본 관리자
landing을 /game으로 바꾸고 Firebase/목 웹 상단에 사용자 화면·관리 화면 메뉴와
현재 화면 표시를 제공했다. 관리 메뉴는 ADMIN에만 표시하며 기존 서버 권한은
유지한다. 검토 화면 직접 진입의 뒤로가기 기본 목적지도 /game이다. 기존 관리
화면 URL 직접 진입은 그대로 허용하고 로그인 중 메뉴 전환에는 로그아웃하지 않는다.

변경: services/mockAuth.ts, FirebasePortal.tsx, PreviewApp.tsx,
tests/firebase-portal.test.tsx. Level 2로 관련 UI/권한 시험 11개와 타입 검사가
통과했다. 관리자 로그인 기본 진입·관리 왕복 시 인증 재호출/로그아웃 없음·
일반 사용자 관리 메뉴 비노출 및 직접 접근 차단을 Fixture로 확인했다.
실행 중인 Vite의 FirebasePortal 모듈 HTTP200과 새 메뉴 문구 제공을 확인했다.
성능 영향이 없는 탐색 변경이라 벤치마크/전체 회귀/GPU 시험은 생략했다.
브라우저 실제 계정 조작 없이 HMR로 반영했으며 서버 재시작은 필요하지 않았다.
구현/Fixture 완료이며 관리자/일반 계정의 개인 데이터 소유권은 합치지 않는다.

## T071 — 계정/관리 영역 내부 메뉴 정리

사용자 요청으로 상단은 사용자 화면·계정 화면·권한이 있는 관리 화면으로
정리했다. 계정 정보/내 자산은 계정 영역 내부 탐색에, 자산 관리/품질 검토는
관리 영역 내부 탐색에 배치했다. ADMIN은 두 관리 메뉴, REVIEWER는 기존 권한의
품질 검토만 제공하며 USER는 관리 메뉴와 관리 자산에 접근할 수 없다.
직접 URL/브라우저 뒤로가기/계정별 현재 영역 표시는 기존 경로를 사용한다.

Firebase/목 웹의 중복 메뉴를 components/PortalNavigation.tsx로 통합했고
FirebasePortal.tsx, PreviewApp.tsx, portal.css와 관련 UI 시험/두 e2e 시나리오의
탐색 경로를 갱신했다. Level 2 관련 단위/UI 12개와 타입 검사 통과. e2e 파일은
새 경로로 수정만 했고 실제 브라우저는 실행하지 않았다. 성능/서버/DB 변경이
없는 메뉴 배치여서 전체 회귀·GPU·벤치마크는 생략했다. 서버 권한 변경과
재로그인은 없으며 개발 서버 HMR로 반영한다. 구현/관련 Fixture 완료.

## T072 — 사용자 아이콘으로 계정 화면 진입

최신 사용자 정정으로 상단의 계정 화면 텍스트 메뉴를 제거하고 우측 끝 원형
사용자 아이콘을 누르면 /account가 바로 열리도록 변경했다. 계정 정보/내 자산의
내부 메뉴와 로그인/권한은 유지한다. 아이콘은 기존 LineIcon에 추가하고 접근성
이름·키보드 버튼 조작·현재 계정 영역 표시를 제공한다. PortalNavigation.tsx,
LineIcon.tsx, portal.css, 관련 Firebase UI 시험과 e2e 탐색 경로를 수정했다.
Level 2 관련 UI 9개와 타입 검사 통과. e2e 파일은 경로만 수정했으며 실제
브라우저/전체 회귀/GPU/벤치마크는 실행하지 않았다. 개발 서버 HMR로 반영한다.

## T073 — 상단 이름/역할 표시 간소화

사용자 요청으로 PortalNavigation.tsx의 상단 이름을 제거했다. ADMIN은 관리자만,
REVIEWER는 검토 담당자만 표시하고 PLAYER는 이름/역할 문구를 모두 숨긴다.
아이콘 tooltip에서도 이름을 제거했다. 계정 상세/인증/접근 권한은 유지한다.
Level 1 타입 검사 통과. 단순 표시 조건 변경이므로 새 시험 작성·전체 회귀·
GPU·벤치마크는 생략했으며 기존 개발 서버 HMR로 반영한다.

## T074 — 관리 내부 메뉴의 중복 제목 제거

사용자 요청으로 PortalNavigation.tsx 관리 하위 탐색의 관리 화면 텍스트만
제거했다. 자산 관리/품질 검토 탭·접근성 탐색 이름·권한·상단 전환은 유지한다.
Level 1 변경 diff 검사 통과. 문구 제거만이라 단위/전체 회귀/GPU 시험과 측정은
생략했다. 기존 개발 서버 HMR로 반영한다.

## T075 — 관리자 원본 접근 이력 전용 탭

사용자 요청으로 기존 FirebaseAssetsPage 하단의 원본 접근 이력을 분리하고
관리 내부에 /admin/audit 원본 접근 이력 탭과 AdminAuditPage를 추가했다.
접근 시각/관리자/자산/버전을 표로 제공하며 새로고침·서버 cursor 추가 조회·
오류와 빈 목록 구분·다음 페이지 실패 시 기존 행 보존·이탈 취소를 유지한다.
자산 관리에서 이력 API를 자동 호출하지 않으며 원본 조회의 서버 감사 기록
생성은 기존 API가 계속 수행한다. 새 탭을 열면 최신 기록을 읽는다.

변경: pages/{AdminAuditPage,FirebaseAssetsPage}.tsx, FirebasePortal.tsx,
PreviewApp.tsx, components/PortalNavigation.tsx, services/mockAuth.ts,
pages/assets.css와 직접 관련 시험 4파일. USER/REVIEWER는 새 경로에 접근할 수
없고 기존 서버 media:admin 검증을 그대로 사용한다. 목 웹은 원본 조회 이벤트만
보이며 제공되지 않는 버전을 생성하지 않는다. 기존 목 관리 변경 이력은 유지한다.

Level 2 관련 UI/권한/페이지/취소 19개와 타입 검사 통과. 코드/Fixture 완료.
API·DB·로그인 정책 변경이 없어 백엔드 전체 회귀·실계정 로그인 반복·GPU·
벤치마크는 생략했다. 기존 개발 서버 HMR로 반영하며 재시작/원격 배포는 없다.

## T076 — 승인됨/미승인 자산 탭, 기본 미승인

사용자 요청으로 관리자 자산 목록을 미승인(검토 대기+거절)/승인됨으로 분리하고
최신 정정대로 기본 미승인으로 연다. 미승인 내부에서 검토 대기/거절 세부 검색은
유지하고 승인됨에서는 충돌하는 품질 select를 숨긴다. 탭 변경은 검색어/유형/
사용 상태를 유지하면서 품질 세부 조건·페이지 cursor·선택 원본을 초기화한다.
키보드 방향키/Home/End 이동과 탭/패널 접근성 연결을 제공한다. 내 자산은 변경하지 않는다.

페이지 일부를 받은 뒤 브라우저에서 제외하지 않고 기존 관리자 API의
quality=UNAPPROVED를 SQL 페이지 처리 전에 검토 대기+거절로 확장했다.
Firebase/목 자산 페이지와 목 필터에 같은 분류를 적용했다. 변경 파일은
backend/app/media_api/admin.py, frontend/src/components/AssetApprovalTabs.tsx,
pages/{FirebaseAssetsPage,AssetsPage}.tsx, services/mockMedia.ts, pages/assets.css,
직접 관련 frontend/backend 시험 및 e2e 탐색 코드다.

Level 2 관련 frontend 9개/backend 3개 및 타입 검사 통과. 기본 미승인·페이지
초기화·선택 초기화·키보드 이동·미승인 통합 필터의 페이지 전 적용을 확인했다.
모델/이미지/DB 스키마 변경이 없어 GPU·전체 회귀·성능 측정은 생략했다.
실행 경로와 8010 포트 소유권을 확인한 DUOLINK API만 새 필터 반영을 위해
재시작했고 기존 설정/DB/웹 서버/모델 비활성 상태는 유지했다. 원격 배포는 없다.
health200, 관리자 새 필터 익명401, 새 탭 코드200을 확인했다. 코드/Fixture 완료.

## 2026-11-30 저장 체크포인트 정리

사용자가 현재 상태 정리와 frontend Git 푸시를 명시 요청했다. 오래된 체크포인트의
음성 서버 미구현/옛 작업공간 소스 실행 설명을 최신 상태로 교정하고 README와
별도 Spec Kit plan의 실행/승인 상태를 갱신했다. 새 버전/잔여 범위/공유 제외
항목은 docs/FRONTEND_CHECKPOINT.md에 정리했다. 별도 Spec Kit 전체는 Git에
복제하지 않는다. 원격 frontend는 저장 시작 시 기존 HEAD와 같았다.

기존 검증 근거를 재사용하고 최신 Firebase 모드 타입/빌드만 한 번 확인했다.
빌드 통과, JS550.43kB/gzip167.83kB이며 500kB chunk 경고는 기존 비차단 제약이다.
전체 시험/GPU/마이크/실계정 로그인을 반복하지 않았다. 푸시 후보 소스 58개에
개인키/토큰/DB/음성/가중치/런타임 디렉터리가 없는지 점검했다.
