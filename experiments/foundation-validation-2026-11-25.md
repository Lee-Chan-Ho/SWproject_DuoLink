# A 앱·서버 공통 기반 검증 v0.1.0

작성: 2026-11-25 KST · feature/a-style-experiments

## 구현 범위

React/Vite/TypeScript strict 클라이언트, FastAPI/Pydantic 내부 미디어 모듈,
SQLite context/head/receipt/owner fence 저장소를 구성했다.
실제 게임 진행·B 인증·GPU worker·품질 승인·클라우드 업로드를 완료했다는 의미는 아니다.
현재 첫 화면은 비활성 새 게임/이어하기 버튼을 가진 준비 화면이고, 기능 UI는 T016부터 구현한다.

| 항목 | 고정 버전/상태 |
|---|---|
| Node / npm | 24.16.0 / 11.13.0 |
| React / React DOM | 19.3.1 |
| TypeScript / Vite / Vitest | 7.0.2 / 8.3.8 / 5.1.1 |
| 응답 runtime schema | Zod 4.6.7 |
| Python / SQLite | 3.13.2 / 3.45.3 |
| FastAPI / Pydantic / Uvicorn | 0.165.0 / 2.14.4 / 0.54.0 |
| 테스트 | pytest 9.2.0 / httpx 0.28.1 / httpx2 2.16.2 |
| 재현 파일 | frontend/package-lock.json, backend/uv.lock, 런타임 version 파일 |

현재 SQLite는 WAL-reset 수정 버전보다 낮아 DELETE journal을 기본 사용한다.
WAL 선택 시 SQLite 3.51.3 이상 또는 3.50.7/3.44.6 계열 수정 백포트를 검사해 미달 시 실행을 거부한다.
수정 버전 기준은 [SQLite 공식 WAL 설명](https://www.sqlite.org/wal.html#walreset)으로 확인했다.
DB 연결별 foreign_keys/busy_timeout, 짧은 BEGIN IMMEDIATE 트랜잭션을 사용한다.

## 자동 검증

- backend: `python -m pytest -q` — 28개 통과.
- frontend: `npm test` — 11개 통과.
- frontend: `npm run build` — TypeScript 검사와 production build 통과.
- 최초 npm 설치 audit: 취약점 0건. 해당 시점/고정 의존성 기준이다.

백엔드는 다음을 검증했다.
준비 candidate 비활성/재시작 유지, 동일 커밋 멱등성·본문 충돌, candidate hash/문맥 불일치 거부,
역순 outbox와 context별 head 독립, receipt 저장 실패 시 head/생성 의도까지 rollback,
동시 요소 완료의 CAS 재병합과 같은 요소 변경 보존,
생성 자산이 생기기 전 scope 삭제 fence·과거 이벤트 취소·작업 논리 취소·삭제 후 조회/patch 차단,
owner/principal/auth_epoch·기본 비공개 정책·렌더링 입력 불변 조건,
server credential 없는 내부 API 비활성·브라우저 Origin 거부·role 추가 주장 거부와 인증된 prepare/commit 왕복.

프런트엔드는 Python과 공유하는 JSON fixture, context 혼합/레이어 중복/유한수 검증,
명시적 mock 선택·같은 request_id 멱등 응답·충돌/입력 보존 경계·복제본 격리,
cookie/CSRF 전달·응답 유실 시 자동 재제출 금지·서버 오류 보존·다른 요청/세션 응답 거부를 확인했다.

Windows 제한 환경에서 FastAPI TestClient의 이벤트 루프가 대기해 해당 실행을 중단하고,
로컬 이벤트 루프 접근이 허용된 환경에서 전체 백엔드 검증을 완료했다.
Starlette 권장 httpx2 전송 계층을 고정해 초기 deprecation 경고도 해소했다.

## 실제 실행 확인

API `http://127.0.0.1:8000/health` 200, Vite `http://127.0.0.1:5173/` 200,
main.tsx 변환 응답 200을 확인했다. 화면의 시각/사용성 검증과 실제 B 연동 시험은 별도다.
현재 개발 서버는 명시적 mock 모드로 시작했다. HTTP 실패를 mock으로 자동 전환하지 않는다.
실행 PID와 로그는 `.local/app-dev/`에 있으며 DB도 같은 폴더에 둔다.

## 남은 의존성

B 계약 대조표는 speckit-a의 `contracts/integration-review.md`에 두었다.
T012의 실제 합의와 T014의 실제 세션 verifier 연결은 대기 상태다.
현재 VerifiedPrincipal/SessionVerifier는 검증 결과를 받는 경계와 소유권 확인 함수를 제공하며,
실제 B cookie를 A가 임의로 발급/해석하지 않는다.
내부 API는 운영자 설정이 없으면 503이고, server-only token을 프런트엔드에 전달하지 않는다.

새 스키마는 공통 기반용 v1이다. 실제 자산/파일/품질/업로드/외부 attempt·감사/운영 지표는
후속 이야기의 스키마 migration과 service에서 확장한다.
patch 저장소 연산의 호출자는 실제 파일의 품질·권한을 별도 확인해야 하므로 이를 일반 브라우저 API로 노출하지 않았다.
scope 삭제는 논리 fence이며 원격 파일의 물리 삭제 완료를 의미하지 않는다.

다음 독립 구현은 T016~018의 자유 입력·확정 턴 상태·오류 복구 UI다.
실제 B 통합은 계약·credential 검증과 outbox 저장 증거를 받은 뒤 판정한다.
