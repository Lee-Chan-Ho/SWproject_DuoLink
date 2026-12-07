# 3단계 개발 검증 기록

- 검증 환경: Python 3.13.5, FastAPI 0.128.2, Pydantic 2.13.5, Uvicorn 0.48.0, HTTPX 0.28.1, pytest 9.0.2.
- 이전 단계 20개 + 신규 HTTP 테스트 20개 = 40개 통과.
- Uvicorn을 별도 프로세스로 실행하고 HTTPX로 실제 로컬 TCP 요청을 시험했다.
- POST /api/sessions: 201, POST /turns: 200, GET /session: 200 (state_version=1), GET /messages: 200 (2건).
- 권한 없음, 타 세션 토큰, 잘못된 입력, 중복/동시 요청, DB 재시작 복원, 트랜잭션 롤백, 종료 세션, LOG 페이지 조회, CORS 및 OpenAPI 시험을 수행했다.
- 아직 검증하지 못한 범위: Windows/RTX 3060, 실제 LLM, 정식 스토리, React 실연동, 외부 공개 배포.
- 3단계 설계 결정: Mock은 상태 버전만 증가, Bearer 세션 토큰, 인증 없는 요청 401/유효하지 않은 세션 또는 토큰 404, 충돌 409, 저장 실패 503, LOG 커서 방식. 팀 API 협의 필요.
- GitHub 원격에 직접 반영하지 않았다. 이전 쓰기 시도에서 403이 발생했으므로 사용자 로컬 커밋으로 반영한다.
