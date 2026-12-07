# 단일 서버 통합 후보 전달 요약

기준 backend: `f134bfb29aeb03e8cf32098e790027f99101426d`.
기준 frontend: `2a26f80f3f27db39f4f749eca0a51e3c54f464c7`.

- integration/duolink에서 frontend를 no-commit 병합하고 파일별 충돌을 해결한 후보입니다. commit/push는 사용자 검토 후 별도 승인 대상입니다.
- R1 인증 테스트 정합성과 LF 해시 체인을 반영했습니다. model-lock/recipe 원문·모델 metadata·보안 검사를 보존합니다.
- R2 단일 루트 FastAPI를 제품 설정에 연결했습니다. Game/Media/Auth bootstrap, 두 DB, 기존 31개 operation·역할별 오류/cache/CORS 경계를 유지합니다.
- Firebase/S3는 기존 구현의 명시적 opt-in을 지원합니다. 기본 인증은 차단되며 fake는 시험 도구에만 있습니다. 실제 계정·게임 소유권 연동은 구현하지 않았습니다.
- Python 3.13.2 및 기존 pyproject/uv.lock이 설치 기준입니다. requirements.game-legacy.txt는 B pins의 참고 사본입니다. `.env` 자동 로드는 없습니다.
- 기존 549개와 신규 제품 설정 23개가 통과했습니다. HTTP는 기존 94건과 기본 제품 smoke 11건을 통과했습니다. frontend 원본과 공개 자산을 보존하고 Vitest 144개·build가 통과했습니다.
- 제품 실행은 tools/serve_api.py, 전체 회귀는 tools/run_backend_checks.py를 사용합니다. 기존 mock/Firebase 개발 UI와 명시적 standalone review 도구도 보존했습니다.
- API startup은 이미지 worker를 자동 실행하지 않습니다. 두 DB의 원자성이나 게임·미디어 outbox 연동을 구현하지 않았습니다.
- 선택 실 Ollama 시험은 GPU 유휴 조건 미충족으로 대화를 실행하지 않았습니다. 실제 B용 React adapter, 이미지 연동, Firebase 게임 소유권 및 TTS는 후속 단계입니다.

공유용 실행 방법은 README 및 backend/README.md에 있습니다. 개인 PC 경로·로그·실제 DB·토큰·서비스 계정과 로컬 검토 보고서는 Git 대상에서 제외합니다.