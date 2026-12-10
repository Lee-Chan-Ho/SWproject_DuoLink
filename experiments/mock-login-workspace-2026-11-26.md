# 목 로그인·권한별 통합 웹 · 2026-11-26

사용자 요청에 따라 한 웹 안에 로그인과 사용자/검토 담당자/관리자 진입 흐름을 추가했다. 로그인 DB의 담당자·스키마·실제 인증 공급자는 결정하지 않았다. 샘플 ID/권한은 화면 개발용이며 서버 권한을 부여하지 않는다.

- `/login`: 이메일/비밀번호 폼, 실패 안내, 테스트 계정 입력 버튼. player/reviewer/admin@duolink.test, 공통 비밀번호 duolink123!.
- 일반 사용자 → `/game`, 검토 담당자 → `/review`, 관리자 → `/admin`. 상단 메뉴로 허용된 화면을 전환한다. 익명 직접 URL은 로그인으로, 다른 역할의 URL은 접근 제한 화면으로 이동한다.
- 목 세션은 sessionStorage에 fixture ID만 기록한다. 새로고침/뒤로가기/로그아웃을 처리한다. 이 방식은 실제 보안이나 인증이 아니며 브라우저에서 수정 가능한 데모 상태다.
- `/review`는 메모리 목 adapter를 사용한다. 목록/배경 미리보기·승인/거절·version/동일 ID 재확인·재생성 요청을 시연한다. 실제 검토 API나 GPU 작업을 호출하지 않으며 새로고침하면 샘플 상태가 초기화된다.
- `/admin`: 샘플 현황·검토 진입·계정 역할/접근 범위 표. 계정 생성/권한 변경/실제 통계는 구현했다고 표시하지 않는다.
- 기존 게임 화면/배경별 테마·TTS는 유지한다. 목 계정별 브라우저 저장소 namespace로 게임 데이터를 분리하며 기존 archive를 삭제하지 않는다. 명시적인 Ollama 개발 설정은 유지하고 그 외의 목 웹 게임은 mock adapter를 사용한다. 목 계정으로 실제 B HTTP 권한을 만들지 않는다.
- 기존 별도 실제 검토 콘솔은 서버가 주입하는 local-operator meta로 구분한다. 일반 웹 목 역할은 이 권한을 활성화하지 않으며 기존 서버 세션/CSRF 검증도 유지한다.

검증: production build 성공, 목 인증/계정별 archive/메모리 검토 + 기존 검토 UI 단위 시험 7개, 1366×768 브라우저 3개 통과. 세 역할·로그인 후 이동·직접 URL 거부·새로고침·로그아웃 뒤로가기·실제 API 요청 0·목 게임 시작/학교 장면·별도 로컬 콘솔 흐름을 확인했다. 기존 gameplay e2e의 로그인 fixture와 account namespace 참조를 맞췄으나 전체 반복 시험/실제 Ollama 생성은 실행하지 않았다.

5173은 확인 결과 다른 프로젝트가 사용 중이어서 중지하지 않았다. DUOLINK는 `http://127.0.0.1:5180/login`에서 VITE_GAME_API_MODE=mock으로 실행했다. 실행 PID/주소는 `.local/mock-web/process.json`, 로그는 같은 폴더에 있다. 5180에서 실제 DUOLINK 로그인/관리 홈을 캡처해 확인했다. 캡처는 `.local/mock-login-screen.png`, `.local/mock-admin-screen.png`, 검토 캡처는 `.local/mock-login-review.png`다. 별도 웹 배포나 DB 변경·GPU 생성은 하지 않았다.
