# A 파트 전체 점검 후 결함 수정

문서 버전: v1.0 · 2026-11-28 KST · 대상: current-state-review-2026-11-28.md의 R01~R05

## 수정 결과

| 항목 | 변경 | 확인 |
|---|---|---|
| R01 게임 초기화 | GameBootstrap이 마운트당 초기화 결과를 보존. 같은 계정 focus 재검증은 기존 GameStore/미전송 입력을 유지하고 UID 교체는 keyed boundary로 새 runtime 사용 | 실제 FirebasePortal 컴포넌트의 focus 후 draft 보존, 계정 전환 후 이전 입력·이어하기 미노출 |
| R02 삭제 기록 | Firebase scope INSERT/UPDATE 분기 전에 동일 트랜잭션에서 storage_deletions 확인. 삭제 기록이 있으면 ACCOUNT_SCOPE_REVOKED/403 | scopes 행 없는 부분 복구와 기존 ACTIVE 행 모두 생성/epoch 갱신 거부, 기존 삭제 상태 거부 유지 |
| R03 요청 대기 | Firebase 전송 helper가 토큰 확보·헤더·전체 본문 수신에 공통 30초 제한 적용. JSON 2MiB/PNG 32MiB 상한. 목록/원본/감사·검토 읽기에 화면 이탈 취소 전달 | 토큰 대기/헤더 대기/본문 대기 시간 초과, 화면 이탈·이미 취소된 요청, HTTP 409·정상 JSON·과대 본문 |
| R04 TTS 분리 | Firebase/목 계정의 scoped Storage를 GamePage/useGameVoice에 전달. 전체·플레이어·NPC 세 설정을 같은 UID 범위에 저장 | 계정 간 격리, 같은 UID 재진입 복원, 기존 전역 키 미상속 |
| R05 계정 경로 | /account의 실제 읽기 전용 FirebaseAccountPage 및 내 계정 메뉴 제공 | 직접 URL 진입에서 실제 계정 이메일/역할/UID 표시, 자산 화면 오연결·목 삭제/이전 버튼 없음 |

인증이 실제로 만료/철회되거나 계정이 바뀐 경우에는 화면 접근을 해제한다. R01은 성공한 동일 계정 재검증에서의 불필요한 runtime 교체를 고친 것이다. 게임 화면을 떠났다가 다시 들어올 때까지 미전송 입력을 영구 보존하는 기능을 추가한 것은 아니다.

TTS의 기존 단일 전역 설정은 다른 사용자에게 잘못 귀속되지 않도록 자동 이전하거나 삭제하지 않았다. 계정별 설정은 첫 사용 시 전체 OFF/플레이어·NPC ON 기본값으로 시작하며 직접 켠 설정은 이후 같은 계정에 복원된다. 필수 독립 제어·중지 동작은 유지한다.

## 요청 실패·취소 의미

토큰을 받기 전 시간 초과/이미 취소된 요청은 전송하지 않으며 uncertain=false다. 전송한 쓰기 요청의 timeout/연결 소실은 uncertain=true로 분류한다. 기존 검토 UI는 같은 review_id/request_id·본문으로 결과를 다시 확인한다. 시간 초과를 서버 처리 취소 또는 실패 확정으로 바꾸지 않는다. 명확한 HTTP 4xx는 기존대로 확정 오류다.

응답 본문을 제한 시간 안에 읽어 buffered Response로 돌려주므로 호출자의 json()/blob()이 별도 네트워크 대기로 빠지지 않는다. 화면 이탈 취소는 자산 목록/원본/감사와 검토 읽기에 적용한다. 검토 쓰기는 30초 제한으로 종료하되 화면 이탈 때문에 임의 재전송하거나 서버 변경이 취소됐다고 가정하지 않는다.

세션 재조회는 토큰 확보를 중복 수행하지 않고 같은 SDK User 객체의 진행 중 요청만 합친다. 동일 UID로 새 로그인한 별도 User 객체는 이전 세션 요청을 공유하지 않는다.

## 검증

- frontend 변경 범위 24개: transport 5, Firebase portal/음성 격리 4, 자산 4, 초기화 복구 4, 검토 4, 음성 설정 2, 세션 요청 격리 1.
- backend 3개: 신규/기존 scope의 삭제 journal 우선 2, 기존 scope 삭제 거부 1.
- 최초 실행의 1개 실패는 이미 취소된 signal이 CONNECTION_UNKNOWN으로 분류되는 경우였다. 전송 전 즉시 REQUEST_CANCELLED를 반환하도록 수정하고 해당 실패 1개만 다시 통과했다. 이후 추가한 세션 격리/읽기 취소 2개도 해당 항목만 실행했다.
- TypeScript/default production build 성공. 실제 VITE_AUTH_MODE=firebase 별도 production bundle도 성공했다. 후자는 `.local/build-firebase`에 보관해 기본 dist/기존 운영자 콘솔 산출물을 덮어쓰지 않았다. Firebase 번들 약 516kB/압축 157kB로 Vite 500kB 안내가 있으나 빌드 오류는 없다.
- 전체 suite·GPU·실계정 로그인/토큰 발급·Firestore 쓰기를 반복하지 않았다. 실제 B/cloud 전체 통합 완료를 주장하지 않는다.

이전 점검에서 바람직하지 않은 동작을 재현했던 `.local/audit/findings.test.tsx`/설정 파일은 수정 전 증거 `.txt`로 이름을 바꿔 기본 시험 수집에서 제외했다. 해당 JSON 결과는 이력으로 보존하며 제품의 수정 후 회귀 시험은 frontend/tests와 backend/tests에 둔다.

## 실행과 잔여 범위

실제 웹 5181은 유지하고 수정한 API 8010만 자기 PID/실행 경로/포트 소유자를 확인해 재시작했다. 개발 웹의 자동 반영과 서버 재시작 영향을 사용자에게 사전 안내했다. 웹/API/수정된 FirebasePortal·firebaseTransport 개발 모듈은 각 200, 익명 자산 요청은 401을 확인했다. 결과는 `.local/audit/defect-fix-runtime.json`이다. 다른 프로그램·프로젝트·GPU 프로세스는 조작하지 않았다.

실제 계정용 자산은 이번 수정으로 생성/이전하지 않는다. 실계정 게임은 여전히 목 모드이고, 승인 자산과 게임 장면 연결·B 계약·새 context 재생성·Firestore 자산 자동 동기화·cloud 파일 저장/복원·계정 이전/삭제·관리 운영 변경은 남아 있다. R01~R05 수정 완료와 이 연결 공백은 구분한다. stage/commit/push는 하지 않는다.
