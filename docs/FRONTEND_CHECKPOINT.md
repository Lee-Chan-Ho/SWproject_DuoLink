# 프론트엔드 브랜치 저장 범위

기준일: 2026-11-29 · 브랜치: frontend · 담당 범위: 김준혁 역할 A

## 포함하는 파일

| 영역 | 포함 이유 |
|---|---|
| frontend/src, public, index.html | 게임·로그인·자산·검토·설정·녹음 화면과 개발용 학교/사무실 배경 |
| frontend/tests, e2e*, 설정·package-lock.json | 이미 작성한 시험과 설치/빌드 재현 |
| backend/app, tests, pyproject.toml, uv.lock | A 화면이 사용하는 인증·자산·검토·생성/복구 지원 API와 시험 |
| contracts | fixture와 A/B 인터페이스 초안. 별도 문서 작업공간의 계약 4개를 공유용 snapshot으로 포함 |
| workflows/comfyui | 실행 recipe·노드/모델 이름. 모델 가중치는 포함하지 않음 |
| tools | 시작/종료 보조·검증·로컬 자산 import 도구. 실제 실행 자격은 포함하지 않음 |
| infrastructure/firebase | client deny 규칙 초안·구조 제약·UID가 없는 예시 매핑 |
| experiments, README | 작성된 검토/측정/실행 기록과 한계. 로컬 raw 파일·실사용자 정보는 제외 |

backend/는 A의 미디어 지원 구현이다. B의 Story AI·Game Director 완료를 의미하지 않으며, 원격 backend 브랜치를 덮어쓰거나 자동 병합하지 않는다.

Firebase Web 앱의 공개 식별 설정은 클라이언트 실행 코드로 포함한다. 이는 서비스 계정 개인키와 다르다. 테스트 계정/고정 목 비밀번호는 데모용이며 실제 계정 자격이 아니다. 실제 이메일·UID·owner scope 및 임시 인증 토큰 보고서는 .local에만 둔다.

## 제외하는 파일

- 서비스 계정 JSON·개인키·인증서, 실제 .env/.env.* 및 cloud credential.
- .local/, storage/, DB·journal·로그·프로세스/PID·연결 경로·임시 grant와 token.
- 실제 개인 이미지/원격 캐시·음성 녹음·합성 결과. 브라우저 IndexedDB의 녹음도 업로드하지 않는다.
- node_modules/, .venv/, dist/, 각종 cache·시험 screenshot/trace/report.
- ComfyUI 설치·공유 모델·체크포인트와 가중치. 모델 버전/해시만 포함한다.
- 상위 폴더의 원본 설계서/PDF와 독립 speckit-a 작업공간, .specify 및 agent 도구 설정. 기존 분리 작업 원칙을 유지한다.

이미 Git에 포함하는 배경 PNG 2장은 frontend/public의 공개 개발 시안이다. 개인 사진이나 실제 사용자 자산 DB의 파일을 내보내는 것이 아니다. 원격 cloud 파일 저장을 완료한 것도 아니다.

## 현재 구현 상태

자유 입력/LOG/이어하기·레이어/fallback·필수 독립 TTS, Firebase 로그인/권한·자산/검토/관리 조회, 승인 자산의 인증 게임 표시 경로를 구현했다. 녹음·미리듣기·계정별 브라우저 저장/삭제와 채팅 사용 요청 토글도 있다. 실제 게임 대사/진행은 현재 목 모드다.

실제 음성 클로닝 모델/서버 합성은 아직 구현·설치하지 않았다. 마지막 음성 서버 확장 요청은 사용자 중단 후 현황 확인만 한 상태다. 기존 구현과 혼동하지 않는다. B 세션·commit/outbox, 새 context 재생성, cloud 왕복/복원, 계정 이전/삭제 및 관리자 운영 변경은 남아 있다.

원본 Spec Kit는 별도 작업공간에서 spec v0.5.3 / plan v1.21.0으로 관리한다. 여기서는 문서 작업공간 전체를 복제하지 않고 실행에 필요한 공유 계약과 구현 기록을 보관한다.

## 실행 및 확인

frontend에서 npm ci 후 npm run dev로 목 웹을 실행한다. backend는 uv sync --frozen으로 설치한다. 실제 Firebase 모드는 본인의 서버 서비스 계정과 Auth/Firestore binding을 설정해야 하며 개인 키를 Git에 넣지 않는다. 상세한 명령은 README와 backend/README를 따른다.

기존 개발 서버는 a-style-experiments 폴더에서 계속 실행한다. 새 frontend 작업공간에는 비밀 값·node_modules·가상환경·실사용 DB를 복사하지 않았으므로, 새 폴더로 실행 환경이 자동 이전됐다고 가정하지 않는다. 이번 저장 작업은 모델 실행/전체 시험 반복/실제 데이터 상태 변경을 하지 않는다.
