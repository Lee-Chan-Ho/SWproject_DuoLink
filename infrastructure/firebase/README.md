# Firebase A 측 연결 구성

기준일 2026-11-29. 현재 A의 Admin SDK/Web SDK 인증과 server-only accountBindings/ownerScopes 조회, 로그인 역할 분기·로컬 자산·품질 검토 API를 구현했다. 기존 프로젝트에서 실계정 로그인/권한 경계를 확인한 기록은 experiments/firebase-connection-2026-11-28.md와 후속 기록을 따른다. 이 브랜치를 받았다고 계정이나 실제 DB가 복사되는 것은 아니다.

Authentication은 이메일/비밀번호와 UID를 사용한다. 계정 역할은 서버가 accountBindings/{uid}에서 읽고 ownerScopes의 현재 principal/epoch/status를 확인한다. users/권한 문서에 비밀번호를 저장하지 않는다. 실제 이메일·UID·역할 provisioning 결과와 키 경로는 Git 제외 .local에만 둔다.

회원가입은 운영 안내 문구와 보유·삭제 방침을 확정한 후 `tools/start_firebase_app.ps1 -SignupPolicyVersion signup-ko-v2`로 활성화한다. Firebase 브라우저 SDK가 계정을 만들고, A API는 해당 계정의 ID 토큰과 동의 문구 버전을 검증한다. `accountBindings`, `ownerScopes`, `signupConsents`는 하나의 Firestore 트랜잭션에서 생성한다. 새 계정의 역할은 `USER`다. 동의 기록에는 UID, 문구 버전, 동의 여부, Firestore 서버 시각만 보관한다. Auth만 생성된 경우 동일한 자격 증명으로 가입 화면에서 다시 시도할 수 있다. 최종 게임 세션의 UID 연결은 B 통합 작업에 해당한다.

업데이트 소식은 선택 동의 시 가입 이메일과 문구 버전·동의 시각을 `updateSubscriptions/{uid}`에만 보관한다. 내 계정의 **업데이트 이메일**에서 주소 확인 링크를 요청하거나 수신을 해지할 수 있다. 해지하면 발송 대상 문서가 삭제된다. `tools/send_update_email.py`는 UID별 출시·기능 업데이트 발송 도구이며 기본은 적격 여부만 확인한다. 실제 `--send`에는 `DUOLINK_SMTP_HOST`, `DUOLINK_SMTP_USER`, `DUOLINK_SMTP_PASSWORD`, `DUOLINK_UPDATES_FROM`, `DUOLINK_UPDATES_ORIGIN`이 필요하다. `DUOLINK_SMTP_PORT` 기본값은 465다. 전송 직전 계정 활성 여부, 현재 주소의 확인 여부, 동일 주소의 수신 동의를 확인한다.

accounts.example.json은 UID/scope가 null이고 PROVISIONING인 미적용 템플릿이다. 목 비밀번호를 실제 계정으로 이전하지 않는다. 서비스 계정 JSON은 저장소 밖에서 관리하고 GOOGLE_APPLICATION_CREDENTIALS로 backend에만 전달한다. frontend의 Firebase Web 공개 식별 설정은 개인키가 아니다.

firestore.rules/storage.rules는 API 경유 client deny 초안이며 이 저장 작업에서 배포하지 않았다. 서버 SDK는 별도 IAM과 현재 사용자 권한 검증이 필요하다.

현재 실행은 로컬 SQLite의 이미지 catalog/파일을 사용한다. Firestore 자산 자동 동기화·cloud 이미지 저장/복원은 미완료다. Spark 유지 제약과 선택 범위는 plan-constraints.json에 기록했다. Hosting/Analytics·요금제 변경은 하지 않는다.

상위 작업공간의 원본 설계서와 speckit-a는 분리 관리하며 이 브랜치에 복제하지 않았다. 공유 실행/계약은 worktree의 README·contracts·docs/FRONTEND_CHECKPOINT.md를 따른다.
