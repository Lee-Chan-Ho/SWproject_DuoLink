# Firebase A 측 연결 구성

기준일 2026-11-29. 현재 A의 Admin SDK/Web SDK 인증과 server-only accountBindings/ownerScopes 조회, 로그인 역할 분기·로컬 자산·품질 검토 API를 구현했다. 기존 프로젝트에서 실계정 로그인/권한 경계를 확인한 기록은 experiments/firebase-connection-2026-11-28.md와 후속 기록을 따른다. 이 브랜치를 받았다고 계정이나 실제 DB가 복사되는 것은 아니다.

Authentication은 이메일/비밀번호와 UID를 사용한다. 계정 역할은 서버가 accountBindings/{uid}에서 읽고 ownerScopes의 현재 principal/epoch/status를 확인한다. users/권한 문서에 비밀번호를 저장하지 않는다. 실제 이메일·UID·역할 provisioning 결과와 키 경로는 Git 제외 .local에만 둔다.

accounts.example.json은 UID/scope가 null이고 PROVISIONING인 미적용 템플릿이다. 목 비밀번호를 실제 계정으로 이전하지 않는다. 서비스 계정 JSON은 저장소 밖에서 관리하고 GOOGLE_APPLICATION_CREDENTIALS로 backend에만 전달한다. frontend의 Firebase Web 공개 식별 설정은 개인키가 아니다.

firestore.rules/storage.rules는 API 경유 client deny 초안이며 이 저장 작업에서 배포하지 않았다. 서버 SDK는 별도 IAM과 현재 사용자 권한 검증이 필요하다.

현재 실행은 로컬 SQLite의 이미지 catalog/파일을 사용한다. Firestore 자산 자동 동기화·cloud 이미지 저장/복원은 미완료다. Spark 유지 제약과 선택 범위는 plan-constraints.json에 기록했다. Hosting/Analytics·요금제 변경은 하지 않는다.

상위 작업공간의 원본 설계서와 speckit-a는 분리 관리하며 이 브랜치에 복제하지 않았다. 공유 실행/계약은 worktree의 README·contracts·docs/FRONTEND_CHECKPOINT.md를 따른다.
