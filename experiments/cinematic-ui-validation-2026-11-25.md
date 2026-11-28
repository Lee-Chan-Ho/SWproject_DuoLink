# 시네마틱 다크 UI 검증 v0.1.0

2026-11-25 · 사용자 UI 콘셉트 반영 · feature/a-style-experiments

## 변경과 근거

사용자 지정 Cinematic/Realistic/Minimal/Immersive와
블랙/차콜·화이트/라이트 그레이·차분한 로즈/버건디를 적용했다.
참고는 [크랙 공식 스토어](https://play.google.com/store/apps/details?id=com.wrtn.character&hl=ko)의
캐릭터/이야기 중심 소개와 공개 홍보 화면이다. 실제 로그인 채팅방은 조사하지 않았다.
상세 기준은 상위 문서 공간의 `DUOLINK_UI_concept_design_v0.1.md`에 보관한다.

시작 화면을 이야기 카피와 큰 장면 콘셉트 프레임으로 구성하고,
플레이 화면은 넓은 장면 위에 반투명 다크 대화 패널을 겹쳤다.
로고 연결 심볼·건축 공간 SVG·라인 아이콘은 직접 작성했다. 외부 이미지나 캐릭터 자산을 복제하지 않았다.
SVG는 콘셉트 표시이며 사진/승인된 게임 CG가 아니다. 실제 장면 연결 전임을 표시한다.
전체/플레이어/NPC 음성은 필수 후속 구현 범위이며 현재 아이콘은 준비 중으로 비활성이다.

## 확인

- `npm test`: 26개 기능 시험 통과. 입력·IME 이벤트·요청 복구·문맥/개정 보호 유지.
- `npm run build`: TypeScript strict와 production build 통과.
- `npm run test:e2e`: 설치된 Edge, 1366×768/1920×1080에서 4개 시험 통과.
- 시작/게임 스크린샷 직접 점검. 브라우저 pageerror와 가로 넘침 없음.
- `prefers-reduced-motion` CSS에서 전환 중단, 키보드 focus 표현, 불투명 패널 fallback 마련.

`frontend/src/game.css`, `pages/GamePage.tsx`, `components/LineIcon.tsx`,
`components/scene/SceneArtwork.tsx`가 주 변경 파일이다.
스크린샷은 `.local/ui-qa/`, 변경 전 화면은 그 아래 `pre-cinematic/`에 보관한다.
26개 기능/4개 브라우저 시험은 이 단계의 화면 동작 검증이며 접근성/실제 GPU blur 성능 전체 인증이 아니다.

## 계속 대기하는 범위

현재는 mock 대사다. Ollama는 모델 예비 비교만 수행했고 UI에 연결하지 않았다.
실제 B 계약·세션 인증, 이어하기/LOG, 실제 CG/레이어, 필수 TTS는 각 후속 작업으로 추적한다.
실제 이미지와 모달을 붙인 뒤의 통합 UI 마무리는 별도 작업으로 남겼다.
