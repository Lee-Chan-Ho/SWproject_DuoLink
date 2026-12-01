# DuoLink 역할 A 연동 안내 — 8단계 백엔드 기준

이 문서는 실제 구현된 API의 개발용 연동 안내다. 기존 공개 API 변경 없음. CG/TTS 호출 계약, 에셋 경로와 생성 진행 표시 방식은 팀 협의 대상이다.

## 환경
- PC 로컬 서버: `http://127.0.0.1:8000`, Swagger `/docs`, OpenAPI `/openapi.json`.
- 백엔드에서 `DUOLINK_STORY_MODE=director` 설정 후 `python -m uvicorn app.main:app --reload`.
- React 기본 허용 origin: `http://localhost:5173`, `http://127.0.0.1:5173`. 다른 origin은 `DUOLINK_CORS_ORIGINS`에 쉼표로 지정하고 서버 재시작.
- 새 게임 요청은 `POST /api/sessions`, JSON `{"world_id":"director_demo"}`. 기본값 `test_world`는 초기 개발 시나리오이므로 진행 데모에서는 명시적으로 `director_demo` 사용.

## 흐름
1. 생성 응답에서 `state.session_id`, `session_token`, `state.state_version`, `state.scene`, `state.story`를 보관한다. 토큰은 세션 접근 권한이므로 Git/콘솔/공유 로그에 기록하지 않는다.
2. 이어하기: 동일 세션 ID 및 Bearer 토큰으로 `GET /api/sessions/{session_id}`. 최신 상태 반환. 서버 재시작 전후 같은 DB와 시나리오 버전 파일 유지 필요. 토큰이 없으면 현재 복구할 방법이 없다.
3. 대화: `POST /api/sessions/{session_id}/turns`, `Authorization: Bearer <session_token>`, JSON `{"request_id":"고유 ID","expected_state_version":0,"message":"플레이어 입력"}`. UUID 등 고유 ID를 생성한다. 입력창에서 자유 채팅을 허용하고 처리 중 중복 제출을 막는다. 실제 네트워크 오류에는 동일 payload/ID 재전송. 사용자가 새 메시지를 보내면 새 ID와 최신 버전 사용.
4. 성공 응답(200)의 `messages` 두 건, `scene`, `story`, `state_version`으로 화면 갱신. 재전송 응답은 turn_id/message_id 기준 중복 표시 방지. 기존 상태보다 낮은 버전 응답은 최신 화면 상태를 덮어쓰지 않는다. `relationships` 및 `pending_actions`는 턴 응답에 없으므로 필요하면 GET 상태 API로 조회.
5. 이미지: 승인된 `scene.location_id`, `character_id`, `emotion`, `revision`, `story.active_event_id`, `story.ending_id`로 역할 A의 에셋/생성 모듈에 전달. revision 변경은 장면 표시 정보 변경 신호로 사용하되 관계 수치만 변화할 때 증가하지 않을 수 있음. 늦게 도착한 이미지가 최신 장면을 덮어쓰지 않도록 session_id 및 revision 비교. 공개 API에 이미지 URL/생성 엔드포인트 없음.
6. TTS: 승인된 `messages`의 `speaker` 및 `character_id`로 플레이어/캐릭터 음성 구분. 토글은 UI에서 처리. 같은 message_id는 재생 중복 방지. 음성 API는 역할 A와 별도 협의.
7. LOG: GET `/api/sessions/{session_id}/messages?limit=30` 및 `before_id=next_before_id`로 이전 기록 조회. 각 페이지는 시간순, 이전 페이지는 앞에 추가. 메시지 ID 중복 제거. 읽기는 게임 상태를 변경하지 않는다.
8. `story.ending_id`가 NORMAL/BAD/HAPPY이면 종료 화면 표시 및 입력 차단. 기존 LOG, 상태 조회 가능.

## 오류 처리
- 401/404: 토큰과 세션 ID 확인. 404는 토큰 불일치도 포함.
- 409 STATE_CONFLICT: GET으로 최신 상태 조회. 사용자 의사 없이 이전 발화를 새 ID로 자동 재실행하지 않음.
- 409 REQUEST_CONFLICT: 새 요청에 이전 ID를 재사용하지 않음.
- 409 SESSION_ENDED: 입력 차단. 기존 성공 요청 재전송은 허용.
- 409 SCENARIO_UNAVAILABLE: 원래 시나리오 복원 필요.
- 422: 입력 또는 문맥 한도 문제. 502/503: AI 출력/접속/DB 문제. 동일 요청 재시도 가능. 원래 요청이 성공했는지 모를 경우 ID와 payload 유지.

## 검증할 항목
새 게임 생성, 자유 입력, 승인된 대사/장소/감정 표시, 오래된 이미지 결과 차단, TTS ON/OFF, LOG 조회 및 이어하기, 세 엔딩 표시, 모델 미실행/오류 시 UI 안내. 본 단계에서 React·ComfyUI·TTS 실행은 하지 않았으며 실제 통합 검증은 9단계에서 수행한다.
