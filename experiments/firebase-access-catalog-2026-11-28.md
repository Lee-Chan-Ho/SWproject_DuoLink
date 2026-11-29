# Firebase 실계정 권한과 실제 자산 화면 연결

작성일: 2026-11-28 · 김준혁 A 파트

## 결과

사용자가 관리자·일반 사용자 양쪽 비밀번호 로그인을 직접 성공했다고 확인했다. 이번 단계는 해당 두 기존 계정의 실제 Firebase ID 토큰과 현재 Firestore binding/scope로 API 경계를 검증하고, 간이 자산 화면을 실제 catalog UI로 교체했다. 게임 대사·진행은 개발용 adapter이며 실제 B 세션 통합 완료를 뜻하지 않는다.

- 사용자: 서버 cursor에 따른 이전/다음 페이지, 소유·공유 구분, 품질/저장 상태, 소유자 생성 근거, 원본 보기·PNG 다운로드.
- 관리자: 장면/자산/스타일 검색, 유형·품질·사용 상태 필터, 페이지 이동, 현재 소유자 상태에 따른 원본 접근, 원본 접근 감사 이력과 추가 페이지.
- 원본은 매번 인증 fetch로 다시 검사한다. 이전 선택에서 늦게 도착한 blob은 표시하지 않고 폐기하며, 화면 이탈·선택 변경 시 object URL을 정리한다. 불러오기·빈 목록·오류는 구분한다.
- 서버의 실제 생성 목적 EVENT/POSTPROCESS가 관리자 검색 허용 목록에서 누락된 부분을 수정했다. 기존 CG/FULL_CG 값은 호환 목적으로 유지한다.
- 실제 연결에서 새 ID 토큰이 로컬 PC 시각보다 앞서 InvalidIdTokenError로 거절되는 경우를 확인했다. Admin SDK `clock_skew_seconds=30`으로 발급/만료 시간 검사의 짧은 오차를 허용한다. `check_revoked=True`와 MediaAccess의 현재 만료·principal·epoch 검사는 유지한다.

## 실제 권한 확인 방식과 범위

`tools/validate_firebase_access.py`는 `--run`과 두 기존 UID를 요구하는 운영자 도구다. Auth get_user 및 ACTIVE/역할 binding을 먼저 확인해 오타 UID로 신규 계정이 만들어지지 않게 한다. [Admin SDK custom token](https://firebase.google.com/docs/auth/admin/create-custom-tokens)을 [Auth REST signInWithCustomToken](https://firebase.google.com/docs/reference/rest/auth#section-sign-in-with-custom-token)으로 교환하고, 검증된 ID 토큰의 UID를 확인한다. custom token/ID token/refresh token·비밀번호·서비스 키 내용은 파일/콘솔에 출력하거나 저장하지 않는다. 웹에 우회 로그인 endpoint를 추가하지 않았다.

이 과정에서 검증용 로그인 세션은 발생한다. 기존 사용자의 역할·비밀번호·이메일 인증 상태·refresh-token 철회 상태는 변경하지 않는다. 생성된 refresh token은 사용/보관하지 않으며 프로세스 종료로 폐기한다. 사용자 브라우저 세션을 강제 로그아웃시키지 않는다.

실서버 8010에서 양쪽 session UID/role과 USER의 관리 catalog/품질 검토 403, ADMIN의 두 API 200을 확인했다. X-Role ADMIN 헤더로 일반 사용자를 승격할 수 없었다.

그 뒤 별도 임시 SQLite/8×8 합성 PNG에서 동일한 실제 SDK verifier와 Firestore 현재 binding을 사용해 아래를 확인했다. 실제 사용자 자산 DB나 원격 자산 문서는 시험 데이터로 채우지 않았다.

| 경계 | 확인 결과 |
|---|---|
| 익명 자산 목록 | 401 |
| 양쪽 계정 자신의 메타데이터·PNG | 200, private/no-store |
| 양쪽 계정 상대 개인 메타데이터·PNG | 404 (ADMIN도 일반 사용자 경로에서는 격리) |
| 쿼리 owner scope 위조 | 403 |
| 관리자 전용 원본 접근 | 200, 감사 actor가 실제 관리자 UID |
| 승인 공유 자산의 공개 DTO | owner/민감 생성 근거 제외 |
| 공유 철회 후 사용자 원본 재요청 | 404 |

실계정 중복 제외 26개 확인 항목 통과(공통 신원 6, 실서버 역할 6, 격리 자산 14). 첫 실행 도구의 응답 필드 가정과 합성 attempt ID 형식 오류를 수정했다. 이미 통과한 실서버 단계는 반복하지 않고 `--phase assets`로 남은 자산 단계만 이어갔다. 무토큰 로컬 결과는 `.local/firebase/access-validation.json`(먼저 통과한 실서버 단계)과 `access-validation-assets.json`(나머지 단계 성공)에 있다. 초기 파일 전체 status는 합성 fixture 진입 오류로 FAILED이므로 개별 통과 항목과 후속 성공을 함께 해석한다.

## 변경 범위 검증

- frontend 신규 3개: 서버 cursor/실패 표시, 늦은 원본 폐기·대기 자산 차단, 관리자 필터/원본 후 감사 갱신.
- backend 해당 2개: 시간 오차 허용 인자와 철회 검사 유지, 실제 EVENT/POSTPROCESS 검색.
- TypeScript 및 production build 성공. 전체 suite·이전 통과 시험은 반복하지 않았다.
- 5181 웹 유지, 수정한 8010 API만 재시작. GPU worker 실행 없음.

## 유지하는 제한

Firestore 문서 쓰기 0, 검증 PNG/SQLite 임시 폴더 정리 완료. 실계정 이메일/UID를 버전 관리 문서에 넣지 않는다. Spark 유지, Storage/Hosting/Analytics·과금 변경 없음. 이미지와 자산 catalog는 여전히 로컬 서버 SQLite/파일이며 Firestore 자산 자동 동기화를 구현한 것은 아니다.

T041의 실제 인증·로컬 catalog/원본 연결은 이번 단계로 구현/확인했다. 실제 cloud 복원·동기화 검증은 T043의 파일 공급자 선택 전 대기다. T012/T014 실제 B 게임 세션 계약, T037 context 기반 재생성, T047 운영 변경 API, 계정 이전/삭제를 완료로 처리하지 않는다. 이번 화면은 기존 UI 재설계가 아니라 실제 읽기 데이터 연결이다.
