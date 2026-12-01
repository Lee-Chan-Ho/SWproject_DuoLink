# DUOLINK A 파트 현재 상태 전체 점검·검토·평가

문서 버전: v1.0 · 기준일: 2026-11-28 KST · 담당: 김준혁 역할 A

후속 상태: 아래는 수정 전 v1.0 점검 기록이다. 사용자 승인 후 R01~R05를 수정했으며 결과는 [결함 수정 보고서](defect-fixes-2026-11-28.md)에 기록했다. 연결 공백 I01~I03은 유지한다.

## 종합 판정

**개별 기능을 개발·확인할 기반은 갖췄지만, 실제 서비스 또는 A 파트 최종 인도 완료로 판정할 수 없다.** 로그인/권한과 로컬 자산 API는 실제 연결됐고, 게임/생성/검토/저장을 구성하는 모듈도 있다. 그러나 현재 로그인 웹의 게임은 목 모드이며, 실제 계정의 이미지 자산·게임 장면·생성 작업으로 이어지는 경로는 연결 전이다. 정상 경로 중심 기존 시험에서 놓친 상태 초기화와 복구 경계 문제도 발견했다.

이번 요청은 점검·검토이므로 제품 소스의 동작은 수정하지 않았다. 발견 사항을 새로 확인하고 이 보고서 및 Git 제외 점검 산출물에 기록했다. 따라서 아래 결함은 수정 완료가 아니다.

## 범위와 방법

- 기준 문서: spec v0.5.2, plan v1.19.3, tasks, A/B 계약 초안, 실행/생성/검토/Firebase 검증 기록.
- 정적 검토: FirebasePortal/PreviewApp, 게임 API·상태·렌더러, 기본 TTS·설정, 자산/검토/관리 API, Firebase gateway/provision, 저장·복구 경계와 실행 스크립트.
- 현재 상태 확인: 웹/API HTTP, 익명 보호, 로컬 SQLite 읽기 전용 quick_check·행 수·품질 상태, 기존 실험 파일 hash, Git 추적 상태, 소스의 개인키 패턴 검사.
- 새 문제 확인: frontend 한정 점검 4개, backend 임시 저장소 재현 1개. 기존 전체 suite/빌드/실계정 로그인·토큰 발급·GPU 생성을 반복하지 않았다.
- 원격 Firestore 문서/규칙을 변경하거나 사용자 비밀번호를 받지 않았다. 이번에 원격 Firestore 전체 collection이나 배포 규칙을 직접 전수 조회하지 않았으므로 해당 운영 상태까지 합격이라고 판단하지 않는다.

## 수정이 필요한 결함

### R01 · P1 · 권한 재조회 후 게임 상태와 미전송 입력 초기화

근거: `frontend/src/FirebasePortal.tsx:15`, `:26`, `:32`; `frontend/src/components/RecoveryScreen.tsx:25`.

FirebasePortal은 창 focus 시 서버 세션을 다시 확인하고 새 session 객체를 상태에 넣는다. 같은 사용자인 경우에도 상위 컴포넌트가 다시 렌더링된다. GameBootstrap은 렌더마다 initialize()를 호출하며 FirebaseGame의 factory는 매번 새 GameStore를 만든다.

실제 GamePage/MockGameApi를 렌더해 새 게임 시작 → 미전송 대사 입력 → 같은 GameBootstrap 재렌더 순서로 확인했다. 대사 입력창이 사라지고 시작 화면으로 돌아왔다. 저장된 대화가 있을 때 이어하기는 가능하더라도 미전송 입력은 잃을 수 있다. 정상적인 권한 갱신이 진행 상태 초기화로 이어져서는 안 된다.

수정 방향: 계정 UID별 GameStore/API runtime을 안정적으로 보존하고, 계정 교체·명시적 초기화 때만 재생성한다. 초기화 실패 처리도 유지한다. focus/토큰 갱신 전후 draft·현재 장면 보존과 계정 교체 시 격리를 함께 확인해야 한다.

### R02 · P1 · 부분 복구 시 삭제 journal보다 scope 생성이 우선됨

근거: `backend/app/media_api/firebase_gateway.py:46`, `:51`, `:59`.

_mirror_scope는 기존 scopes 행이 있으면 storage_deletions를 확인하지만, 행이 없는 분기에서는 삭제 journal 확인 없이 ACTIVE scope를 INSERT한다.

임시 SQLite에 scope 행 없이 삭제 journal만 남겨 두고, 아직 ACTIVE인 원격 binding/scope snapshot을 전달했다. 삭제 journal 1개가 남은 채 같은 scope가 ACTIVE로 생성됐다. 이는 부분 DB 복구/재구성 시 삭제 fence를 우회하는 상태다. 실제 현재 사용자가 삭제됐다는 의미는 아니며, 이번에는 실계정/원격 DB를 변경하지 않았다.

수정 방향: 신규/기존 scope 분기 모두에서 삭제 journal을 먼저 확인하고, 과거 owner/auth/lifecycle epoch의 scope를 되살리지 않는다. 원격 상태·로컬 삭제 기록의 충돌은 명시적 복구 정책으로 닫혀 있어야 한다. 자산 복원까지 포함한 삭제 우선 검증이 필요하다.

### R03 · P2 · Firebase 요청의 앱 시간 제한·취소 경계 부재

근거: `frontend/src/services/firebaseAuth.ts:31`, `:37`; 사용처 `FirebaseAssetsPage`, `ReviewPage`.

firebaseRequest는 fetch에 AbortSignal/timeout을 전달하지 않는다. 로컬 게임 HTTP adapter의 30초 제한과 달리 Firebase session/catalog/검토/원본 요청에는 앱이 정한 대기 종료가 없다. 응답이 멈춘 연결에서는 loading/busy와 비활성 버튼이 오래 유지되고, 요청이 끝나지 않아 오류 안내에도 도달하지 못할 수 있다. 화면 이탈 후 결과 적용은 sequence로 막지만 네트워크 작업 자체는 취소하지 않는다.

점검 fetch에서 실제 요청 옵션에 signal이 없음을 확인했다. getIdToken과 response.json/blob 처리에도 완료 시간 경계를 고려해야 한다.

수정 방향: 토큰 확보·HTTP·본문 처리의 제한 시간과 화면 이탈 취소를 설계한다. 쓰기 timeout은 미확정 결과로 처리하고 검토의 동일 request ID 재확인 기능을 유지한다. 서버에서 이미 실행된 쓰기가 취소됐다고 가정하면 안 된다.

### R04 · P2 · 계정별 TTS 설정이 분리되지 않음

근거: `frontend/src/services/voice/useGameVoice.ts:10`, `:11`; `frontend/src/state/voicePreferences.ts:7`; spec FR-011.

게임 archive는 UID별 저장 영역을 사용하지만 음성 설정은 window.localStorage의 단일 `duolink.voice-preferences.v1` 키를 쓴다. 계정 A에서 전체 ON/플레이어 OFF로 저장한 뒤 새 설정 store를 만들면 그대로 읽는다. 실제 계정 기능을 도입한 현재 FR-011의 사용자별 설정 분리와 맞지 않는다.

전체/플레이어/NPC 독립 제어 자체는 유지돼 있다. 필수 제어가 조건부로 바뀐 문제가 다시 발생한 것은 아니다.

수정 방향: 로그인 사용자 UID별 설정 저장소를 voice runtime에 주입한다. 비로그인 설정 이전 여부와 기존 전역 키 처리 규칙을 정하고 다른 계정에 자동 복사하지 않는다.

### R05 · P2 · 실제 웹 /account 경로가 자산 화면으로 처리됨

근거: `frontend/src/services/mockAuth.ts:28`; `frontend/src/FirebasePortal.tsx:54`.

공유 canVisit은 /account를 허용하지만 FirebasePortal은 /game, /review, 그 밖의 자산 화면만 분기한다. 따라서 실제 계정 웹의 /account 직접 진입은 접근 거부나 계정 화면 대신 자산 화면이 된다. 실제 nav에는 계정 링크가 없어 일반 메뉴 흐름에서 드러나지 않았던 불일치다.

수정 방향: 현재 지원하는 실제 경로를 명확하게 한정하거나 실제 계정 요약 화면을 제공한다. 목 계정 삭제/이전 조작을 실제 기능처럼 연결해서는 안 된다.

## 구현 완료와 구분해야 하는 연결 공백

### I01 · 핵심 연결 미완료 · 실제 계정 → 게임 → 생성 → 승인 자산 제공

- FirebaseGame은 `createGameApi('mock', ...)`을 명시적으로 사용한다. 설정만 Ollama/http로 바꿔도 이 분기에는 적용되지 않는다. Firebase 로그인 성공이 B 게임 인증 통합이나 실대화 연결 성공을 뜻하지 않는다.
- 현재 Firebase 실행기의 API도 개발 Ollama를 끈다. 기존 별도 Ollama 개발 adapter와 실제 응답 기록은 존재하나 로그인 웹과 연결된 상태가 아니다.
- GamePage는 mock/ollama에서 개발 catalog, http에서 빈 catalog와 developmentScope를 사용한다. 현재 관리 화면에서 열 수 있는 자산이 게임의 배경/캐릭터로 자동 표시되는 구조가 아니다.
- 게임의 SceneImage는 Image/src URL 로딩을 사용하고 Firebase private 원본은 bearer fetch를 요구한다. 자산 catalog 변환·인증 blob 수명·현재 UID/epoch 연결이 추가로 필요하다.
- GameStore.refreshPresentation은 구현돼 있지만 제품 코드에서 이를 호출하는 경로를 찾지 못했다. 생성/승인 뒤 현재 장면을 비동기로 갱신하는 구독/폴링/이벤트 연결이 없다.
- 실제 브라우저 검토의 재생성은 AWAITING_CONTEXT_COMMIT 요청 저장까지만 한다. GPU 실행을 시작하지 않으며 새 B context/intent 커밋이 남아 있다.

이 공백 중 catalog/blob/runtime 연결은 A 측 구현이 필요하다. B 실제 세션 인증·commit/outbox·현재 문맥 의미는 계약 합의가 필요하다. 모두를 B 작업으로 넘기거나 UI 기능 완료만으로 전체 완료로 표시하면 안 된다.

### I02 · 핵심 저장 미완료 · Firestore 자산 메타데이터/클라우드 파일

현재 Firebase는 Auth 신원과 accountBindings/ownerScopes/users 연결에 사용한다. 실제 이미지 catalog는 로컬 SQLite, PNG는 로컬 파일이다. 자산을 Firestore에 자동 동기화하는 adapter나 원격 PNG 저장이 현재 실행 경로에 연결돼 있지 않다.

S3 저장/업로드/복구 모듈과 fixture는 있지만 실제 공급자 왕복은 미검증이고 실행 설정도 비활성이다. Spark 유지 제약을 존중하면서 파일 제공/보관·원격 메타데이터의 역할을 결정해야 한다. 단순히 Firestore DB를 생성한 것만으로 이미지 원격 저장이 완료되지는 않는다.

### I03 · 채택·최종 확인 대기

계정 이전/삭제, 실제 관리자 공유 승인/철회·사용 차단·운영 삭제는 아직 목 흐름 또는 내부 기반 단계다. 음성 복제는 미채택 선택 기능이다. 실사 A 개발 방향과 팀 최종 이미지 규격 확정은 구분돼 있다. 최종 인물/CG 전수 품질·실제 게임 배치·장면별 가독성·T031 수동 조합·실제 B 통합 및 인도 측정도 남아 있다.

## 현재 실행·데이터 확인 결과

| 점검 | 현재 결과 |
|---|---|
| 실제 Firebase 웹 5181/login | HTTP 200 |
| 실제 미디어 API 8010/health | HTTP 200 |
| 익명 session / assets / admin assets | 모두 HTTP 401 |
| 목 웹 5180/login | HTTP 200 |
| 현재 Firebase용 media.sqlite | quick_check ok, scopes 2, assets 0, generation jobs 0 |
| 기존 생성 실험 DB 두 개 | 둘 다 quick_check ok |
| 생성 실험 자산 | 1개, REJECTED; 파일 존재·SHA-256 일치 |
| 현재 계정용 DB의 승인 자산 | 0개 |
| 소스 영역 개인키 패턴 검사 | 대상 경로에서 매치 없음(전 PC 비밀정보 전수 검사 아님) |

예전 실사 이미지/후처리 산출물이 `.local` 실험 폴더에 별도로 있을 수 있다. 그것이 현재 실계정의 승인 자산으로 등록됐다는 뜻은 아니다. 이번 행 수는 현재 실행 DB와 영속 generation-integration DB를 대상으로 하며 실험 폴더의 모든 PNG 수와 다르다.

앞선 Firebase 권한 검증은 유효한 실제 ID 토큰과 별도 임시 자산으로 수행됐다. 보관된 결과에서 실서버 단계 12개 true와 후속 자산 단계 20개 true, 공통 신원 6개를 중복 제외한 26개를 확인했다. 최초 결과 전체 status는 합성 fixture ID 오류로 FAILED이고 후속 assets 결과는 PASSED다. 하나의 완주 성공 보고서로 오독하지 않아야 한다. 이번에 그 실계정 세션을 다시 만들지는 않았다.

## 문서·계획·형상관리 평가

- tasks는 64개 중 체크 44개/미체크 20개다. 구현 일부·외부 의존성·조건부 기능이 섞여 있으므로 44/64를 제품 완료율로 쓰지 않는다.
- plan 앞부분은 Firebase v1.19.3을 반영하지만 이전 진행 요약에는 아직 후속 구현을 기다리는 표현이 남아 있다. README에는 현재 5173/Ollama, GPU 검증 대기, 검토 UI 후속 등의 과거 상태가 현재형으로 남아 있다. 현재 5181/Firebase·mock 게임 상태와 맞지 않는다.
- final-validation의 G4, SC-010/011/013/020/022 등에는 실제 A Firebase 인증/검토/조회 증거를 반영하지 않은 항목이 있다. 반대로 B credential/outbox/cloud는 여전히 미완료다. 둘을 분리해 갱신해야 한다.
- 계약 기본안은 B cookie/CSRF이고 A Firebase는 bearer이다. UID/역할의 서버 신뢰 원본과 B 세션 연결 방식을 합의해야 한다. 단순 모드 전환으로 인증이 이어지지 않는다.
- Git branch는 feature/a-style-experiments이며 작업 파일 210개가 아직 untracked, README는 수정 상태다. 이번에 stage/commit/push하지 않았다. 로컬 구현의 원격 Git 보존/팀 인도는 아직 완료가 아니다. 키 이름 후보는 Git 대상 untracked 목록에서 발견되지 않았다.

## 다음 작업 권고 순서

1. R01 게임 runtime 보존과 R02 삭제 journal 우선 적용을 우선 수정한다. GPU 불필요.
2. R03 요청 제한·미확정 쓰기 처리, R04 UID별 음성 설정, R05 실제 라우트를 정리한다. GPU 불필요.
3. 현재 상태 표와 실행 안내를 하나의 최신 기준으로 맞추고, 이전 검증 기록은 이력으로 보존한다. GPU 불필요.
4. A 측 인증 자산 catalog/blob/장면 갱신 경로를 연결하고 실제 계정에 귀속된 승인 자산으로 게임 표시·재사용을 확인한다. 기존 적합 자산으로 연결 구현은 가능하고 새 생성 검증 시에만 GPU가 필요하다.
5. B 계약·파일 저장소·원격 메타데이터 채택을 확정해 실제 전체 경로와 cloud 복원을 마무리한다. B/팀 합의나 외부 설정이 필요한 부분을 A 단독 완료로 처리하지 않는다.
6. 선택 확장은 채택 범위를 확정한 다음 진행하고 마지막에 최종 UI·TTS 조합·실제 시연/인도 검증을 수행한다.

## 이번 점검의 한계와 산출물

기존 전체 suite와 GPU를 반복하지 않았다. 새 frontend 점검 4개가 통과했다는 것은 바람직하지 않은 현재 동작/구조를 확인하는 점검이 성공했다는 뜻이며 제품 결함 수정이나 회귀 합격을 뜻하지 않는다. backend 삭제 journal 사례도 실제 문제 재현이다. 실제 브라우저의 두 계정 교차 시나리오·최종 음성 청취·실제 cloud 전체 동작은 이번에 다시 실행하지 않았다.

상세 로컬 자료: `.local/audit/database-inventory.json`, `runtime-status.json`, `mirror-reproduction.json`; frontend의 `.local/audit/findings.test.tsx`, `vitest.config.mts`, `frontend-findings.json`. 시험 폴더는 Git 제외이며 backend 임시 DB는 정리됐다. 기존 서비스/설정/실계정/자산은 수정하거나 삭제하지 않았다.
