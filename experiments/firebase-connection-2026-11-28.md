# Firebase 실연결 준비·검증 · 2026-11-28

최신 계정 연결: 사용자가 관리자와 일반 사용자 이메일을 각각 지정했다. 두 Auth 계정을 get_user_by_email로 확인하고 dry run 2건 후 각각 Firestore 트랜잭션으로 users/accountBindings/ownerScopes를 연결했다. ADMIN 1명/USER 1명 모두 ACTIVE binding 및 현재 SQLite scope mirror 재조회가 성공했다. 기존 비밀번호/이메일 인증 상태는 변경하지 않았고 새 Auth 계정을 생성하지 않았다. 실제 이메일/UID가 담긴 실행 보고서는 Git 제외 .local/firebase/account-provisioning.json에만 보관한다. 사용자 비밀번호 로그인은 본인이 웹에서 수행해야 하며 이 결과를 그 시험으로 간주하지 않는다.

프로젝트 duolink-jun, 사용자 제공 서버 키 경로와 공개 웹 설정으로 진행했다. 서비스 계정 내용·개인키·실제 사용자 토큰/비밀번호는 출력하거나 저장소에 복사하지 않았다. 키는 현재 Git worktree 밖에 있으며 worktree .gitignore에 키 파일 패턴도 추가했다.

## 구현

- Admin SDK 7.8.0: 프로젝트 ID 일치 확인, verify_id_token(check_revoked=True), Firestore accountBindings/ownerScopes 조회, 현재 SQLite scope mirror 확인. 비활성/삭제·낮은 epoch/다른 principal은 재활성화하지 않는다.
- Web SDK 13.4.0: 제공된 공개 설정, 이메일/비밀번호 로그인과 session persistence. 인증 실패/미등록 권한을 안내하고 목 계정 역할로 진입하지 않는다. Analytics·Storage client는 초기화하지 않았다.
- /api/auth/session은 서버가 확인한 UID/role/만료만 반환한다. Firebase review API는 bearer·현재 역할·Origin·품질 전용 action·version CAS를 확인한다. 내부 service/reviewer bearer를 웹에 넘기지 않는다. 이미지 원본도 bearer로 fetch한 blob을 사용한다.
- 실제 인증 웹은 FirebasePortal, 기존 mock 웹은 PreviewApp으로 구분한다. 같은 실제 웹에서 역할에 따라 게임/내 자산/검토/관리 조회를 제공한다. 게임 대사/진행은 여전히 개발용이고 실제 B 게임 API 연결과 구분한다. 원격 자산 메타데이터 동기화 전체를 완료했다고 보지 않는다.
- 계정은 자동 생성하지 않는다. tools/firebase_account.py는 기존 Auth UID/email에 대한 역할 연결을 먼저 dry run하고 --apply에서만 Firestore 프로필/binding/scope를 쓴다. 초기 UID가 없거나 삭제된 로컬 scope는 새 권한으로 되살리지 않는다. 공개 목 이메일/비밀번호를 자동 이전하지 않는다.
- tools/start_firebase_app.ps1은 기존 mock 웹/다른 프로젝트를 중지하지 않고 웹 5181·API 8010을 시작한다. 서비스 키 경로는 backend 환경에만 전달한다. .local/firebase의 connection/process 파일은 Git 제외이며 GPU/Storage/Analytics/과금 설정은 변경하지 않는다.

## 실제 읽기 전용 준비 상태

후속 갱신: 사용자가 Firestore 생성을 완료한 뒤 Auth·Firestore 읽기 모두 성공했고 등록 사용자/binding은 없었다. 고유한 _connectionChecks 임시 문서 1개를 create/get/최종 update_time 조건부 delete/get으로 확인해 저장·조회·정리를 검증했다. 원격 쓰기(저장+삭제) 2회, 잔존 검증 문서 0개이며 실제 계정/역할/자산 문서는 생성하지 않았다. 결과는 .local/firebase/firestore-roundtrip.json에 있다. 아래 표는 DB 생성 전의 최초 상태 기록이다.

사용자는 실제 수신 이메일이 필요한지 문의했다. 현재 최소 구성은 이메일 인증 완료를 로그인 조건으로 강제하지 않으므로 유효한 형식의 테스트 주소로 로그인 시험할 수 있다고 안내했다. 운영의 인증/비밀번호 재설정은 수신 가능한 주소가 필요하며 남의 주소를 테스트용으로 사용하지 않는다. 계정 생성과 역할 연결에는 사용자에게 관리자·일반 사용자 이메일만 받고 비밀번호를 요청하지 않는다.

최초 서비스 조회는 Auth CONFIGURATION_NOT_FOUND와 Firestore SERVICE_DISABLED였다. 사용자가 Authentication 이메일/비밀번호를 활성화한 뒤 갱신한 결과는 다음과 같다.

| 항목 | 결과 |
|---|---|
| 서비스 계정·프로젝트 초기화 | 성공 |
| Authentication 조회 | 성공, 등록 사용자 없음 |
| Firestore 조회 | API 비활성(FIRESTORE_API_DISABLED), 생성 안내 후 대기 |
| 실제 원격 쓰기 | 0 |
| 실제 Firebase 계정 로그인·권한별 성공 | 실계정/Firestore 준비 전이라 미검증 |
| 웹 5181 / API health | 각 HTTP 200 |
| 익명 /api/auth/session | HTTP 401 |

Firestore는 콘솔에서 Standard/(default)/서울 asia-northeast3/프로덕션 모드로 생성하도록 안내했다. 생성 시 위치는 변경할 수 없으며 [공식 위치 안내](https://firebase.google.com/docs/firestore/locations), 서버 경유에 프로덕션 규칙을 사용할 수 있음은 [공식 시작 안내](https://firebase.google.com/docs/firestore/quickstart)를 따른다. 이후 실제 Auth 계정을 사용자가 등록하고 이메일/UID만 확인되면 역할 연결을 할 수 있다. 실제 비밀번호는 채팅이나 Firestore에 보관하지 않는다.

## 변경 범위 검증

빌드 성공, frontend 7개(로그인 3/비동기 이미지 검토 4), backend 11개(gateway 4/기존 browser 경계 4/검토 API 1/provision 2), Firebase 모드 브라우저 1개 = 19개 통과. 실제 사용자 로그인 시험이 아니라 SDK/HTTP의 mock 및 인프로세스 회귀다. 브라우저 인증 요청은 가로채서 실제 자격을 전송하지 않았다. 서비스 키/프로젝트 조회만 실제 읽기였다.

검토 원본이 비동기 blob fetch로 바뀌어 기존 시험의 상세 진입 대기를 맞췄고 실패한 검토 4개만 재실행했다. 새 테스트의 DOM 타입 옵션도 수정한 후 빌드를 확인했다. 전체 suite를 반복하지 않았다.

설치 시 grpc-js 1.9.16의 실제 권고가 발견돼 1.13.6 override로 고정했다. npm install의 최종 audit는 0 vulnerabilities였다. 자동 major downgrade fix를 사용하지 않았다. 생성 산출물에서 서비스 키/개인키 패턴은 발견되지 않았다. 이 작업에서 GPU 생성·Cloud Storage·Analytics·Firebase Hosting 배포·요금제 변경은 실행하지 않았다.


## 후속 완료 상태

사용자가 두 계정의 실제 비밀번호 로그인 성공을 확인했다. 실제 토큰 권한/계정별 자산 격리/원본 감사 및 실제 catalog UI 연결은 `firebase-access-catalog-2026-11-28.md`에 이어서 기록했다. 이 문서의 계정 없음·Firestore 비활성·로그인 대기는 초기 준비 이력이며 현재 상태가 아니다.
