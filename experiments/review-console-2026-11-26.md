# 로컬 품질 검토 콘솔 구현 · 2026-11-26

T037의 로컬 운영자 흐름과 T038 일부를 구현했다. 게임 UI·TTS는 변경하지 않았으며 GPU 생성/worker를 실행하지 않았다.

- `/review`: 검토 대기 목록, 이미지 확대/스크롤, 밝은/어두운/체커보드 배경, 인물의 외형·신체·알파 확인을 제공한다. 미리보기 로드와 필수 체크/사유가 없으면 승인할 수 없다.
- 품질 승인/거절은 version CAS와 기존 audit/공유 분리를 사용한다. 거절 시 기본 장면 유지, 오래된 version은 새로고침 안내, 응답 유실은 동일 ID/불변 body로만 재확인한다.
- 재생성은 durable `review_regeneration_requests`에 AWAITING_CONTEXT_COMMIT으로 저장한다. 원본 intent를 변경하거나 GPU를 실행하지 않는다. 실제 새 B context/intent 연결은 미완료이며 저장 완료를 생성 완료로 표시하지 않는다.
- 별도 loopback 서버는 5분 단일 사용 grant를 1시간 HttpOnly/SameSite Strict cookie로 교환한다. CSRF header·Host·Origin·Fetch Metadata를 확인한다. actor는 서버 고정이다. server bearer와 B 사용자 인증을 브라우저에서 대체하지 않는다. 세션/이미지/API는 no-store다.
- grant는 URL fragment로 전달하고 UI가 즉시 주소에서 제거한다. StrictMode 중복 교환을 막았다. 로그에 grant를 기록하지 않는다. 로컬 실행기 자체를 사용하는 운영자가 권한을 부여하며 실제 B reviewer 인증은 연결하지 않았다.

검증은 변경 범위에 한 번씩 수행했다: frontend production build 성공, `tests/review.test.tsx` 4개, `tests/test_review_console.py` 3개, 1366×768 Edge `e2e/review.spec.ts` 1개 통과. 키보드 선택 후 상세 제목 focus, 미리보기, 거절→재생성 요청, 캐릭터 체크/이미지 실패, version 충돌/유실 응답, 세션/CSRF/위조 role/종료 후 접근을 포함한다. 전체 기존 suite를 반복하지 않았다. Fetch Metadata same-site 차단 강화는 아래 실제 HTTP 확인에서도 점검한다.

실행은 worktree 루트에서 `./tools/start_review_console.ps1 -Open`이다. 기존 DB/asset 경로가 필요하며 기본값은 `.local/app-dev/media.sqlite`, `.local/app-dev/assets`다. `-Database`/`-Assets`로 격리 GPU 결과를 열 수 있다. `.local/review-console/process.json`에 별도 PID가 있으며 종료는 그 PID에 한정한다. 재실행은 기존 콘솔을 종료한 뒤 한다. grant/session 만료 후에는 실행기로 새 세션을 만든다.

실행 확인: 격리 GPU run `d4959a0000644e6397cd488fb851c363`의 DB/assets를 사용해 127.0.0.1:8766에서 콘솔을 실행하고 브라우저 열기를 요청했다. 실제 HTTP에서 /review 200, 익명 API 401, same-site/다른 Origin/다른 Host 403을 확인했다. 이 확인은 승인/거절/재생성 요청을 제출하지 않았다.
