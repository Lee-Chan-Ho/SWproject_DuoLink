# Ollama 실대화 연결 검증 v0.1.0

2026-11-25 KST · 사용자 승인에 따른 개발용 LLM 연결

## 현재 동작

브라우저 OllamaGameApi → Vite /api proxy → FastAPI의 opt-in 개발용 bridge →
localhost:11434/api/chat → gemma4:26b로 연결했다.
서버 DUOLINK_DEV_OLLAMA=1, 클라이언트 VITE_GAME_API_MODE=ollama를 명시적으로 설정했다.
모델은 서버 DUOLINK_OLLAMA_MODEL로 고정한다. 브라우저는 임의 model/URL/system role을 지정하지 못한다.
httpx 0.28.1을 서버 런타임 의존성으로 고정했다.

첫 인사는 고정된 테스트 인사이고, 사용자가 전송한 뒤의 대사는 실제 Ollama 응답이다.
진행 상태·장면·임시 인물 설정은 개발용이며 B의 Director/실제 게임 로직과 분리한다.
실대화 모드에서는 Ollama 실패를 고정 mock 대사로 대체하지 않는다.
화면 상단 모드 표시와 초기 적재 대기·실패 안내를 제공한다.

## 요청·이력·보존

- POST /api/dev/ollama/requests: 작업 등록 후 PENDING. 동일 client nonce/session/request와 본문은 동일 작업을 반환한다.
- GET /api/dev/ollama/sessions/{session}/requests/{request}: PENDING/SUCCEEDED/FAILED 조회.
- 같은 key의 다른 본문은 409, 다른 client nonce/session의 조회는 404다.
- UI는 최근 대화 최대 12개와 새 입력을 전달하고 총 16000자 이내로 제한한다.
- 서버가 고정한 시스템 지시를 사용하며 context 4096, 최대 출력 256 tokens, think=false, keep_alive=2m이다.
- 생성 동시성 1, 미완료 작업 최대 4, 캐시 최대 64, 완료 결과 보관 10분이다.
- 요청별 결과 조회와 180초 대기 한도를 사용한다. 결과가 불명확하면 입력을 보관하고 같은 요청을 조회한다.
- AI 성공 후에만 개발용 확정 대사를 기록한다. 실패 시 입력을 유지하고 편집·재전송이 가능하다.

개발 bridge는 기본 비활성이고 loopback client/허용 Host/Origin과 페이지별 무작위 nonce를 확인한다.
이 nonce는 테스트 결과 캐시 격리용이며 실제 계정/세션 인증을 대체하지 않는다.
브라우저 입력으로 도구·workflow·게임 상태·파일 경로를 변경하지 않는다.

테스트 게임 상태와 대화는 브라우저 메모리, bridge 결과는 서버 메모리다.
새로고침/서버 재시작/캐시 만료를 넘는 영속 복구는 제공하지 않는다.
서버 취소/시간 초과가 Ollama의 외부 계산 중단을 보장하지 않아 전역 interrupt를 호출하지 않는다.
ComfyUI와 동시 GPU 생성/장기 대화는 미검증이다.

## 실측 결과

설치된 Edge의 별도 브라우저에서 실제 UI에 다음 두 입력을 전송했다.
1. 준혁이라는 이름과 좋아하는 색이 파란색임을 말하고 산책을 제안.
2. 앞서 말한 이름과 색을 다시 질문.

실제 답변:
“반가워, 준혁아! 파란색을 좋아하는구나? 나도 시원한 느낌이라 참 좋아해. 응, 좋아! 같이 걷자.”
“준혁이잖아, 그리고 파란색을 좋아한다고 했고! 어떻게 그걸 잊겠어?”

브라우저 전송부터 입력 초기화/확정 표시까지 첫 턴 30.17초, 두 번째 4.97초였다.
첫 턴 서버 모델 적재는 23.59초다. 각 조건 1회이며 성능 보장은 아니다.
두 작업 모두 model=gemma4:26b, done_reason=stop을 확인했고 브라우저 pageerror는 없었다.
정확한 출력·타이밍은 `.local/ollama-live/browser-result.json`, 화면은 `browser-chat.png`에 보존했다.

## 회귀 검증

- Backend pytest: 34개 통과. 기존 28개와 개발 경로 비활성/멱등/격리/Origin/입력/실패/큐/전송 검증 6개.
- Frontend Vitest: 31개 통과. 기존 26개와 실제 텍스트·이력 전달·확정 실패·조회 복구·본문/문맥 검증 5개.
- Mock PC Edge E2E: 1366×768/1920×1080 합계 6개 통과, 5174의 독립 mock 서버 사용.
- Live Ollama Edge E2E: 실제 두 턴 1개 통과, 5173의 실행 중인 Ollama 화면 사용.
- TypeScript strict / production build 통과.

초기 실브라우저 시험에서 native fetch를 객체의 메서드로 호출해 Illegal invocation이 발생했다.
globalThis 수신자로 호출하도록 Ollama/HTTP adapter를 수정했고, 실제 브라우저 HTTP adapter 회귀 시험을 추가해 재검증했다.
자동 시험은 실제 B 인증/영속 복구·장기 기억·Comfy 동시 성능을 대신하지 않는다.
