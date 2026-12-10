# 인증 자산의 게임 장면 연결과 기존 배경 등록

문서 버전: v1.0 · 2026-11-28 KST · 김준혁 A 파트

## 구현한 경로

현재 Firebase 로그인 게임에 A 측 SceneMediaSource를 연결했다. 승인된 자기/공유 자산 catalog → 장면·스타일 적합성 판정 → bearer 원본 조회·버전 확인 → blob 사전 디코딩 → 레이어/완성 CG 표시 순서다. 게임 대사와 진행은 여전히 목 adapter이며 B 상태를 만들어 커밋하거나 GPU 생성을 시작하지 않는다.

- GET `/api/assets/scene-catalog?style_id=...&after=...&limit=100`: 검증된 actor의 principal/auth_epoch와 승인·재사용 가능한 자산만 반환한다. 쿼리 owner/role 위조를 받지 않는다. 소유자 principal, lifecycle/owner epoch, private/public/shared 조건을 기존 서버 권한 경계에서 확인한다.
- 공개 표시 DTO는 version/visibility/purpose/해상도/style/rendering_tags/content_path와 검증된 scene_rules를 제공한다. 내부 경로·SHA·프롬프트·다른 소유자의 생성 근거·scope ID는 게임 catalog에 넣지 않는다. malformed semantic, 중복 character ID, 배경의 인물 혼입, 투명하지 않은 character는 제외한다.
- GET `/api/assets/{id}/content?expected_version=N`: 현재 권한/품질/재사용과 파일 hash를 재확인하고, catalog와 버전이 달라졌으면 409를 반환한다. 권한 철회·차단은 버전 일치만으로 우회되지 않는다.
- frontend의 source는 현재 Firebase UID와 응답 principal/style/auth epoch를 확인하고 최대 10페이지/1000개·전체 30초로 조회한다. 반복 cursor/페이지 간 epoch 변경/타인 private/임의 원본 경로를 거부한다.
- blob URL은 source가 인증 fetch로만 만들며 raw blob 문자열을 서버 catalog의 신뢰 근거로 삼지 않는다. decode 실패·계정/문맥 변경·늦은 응답·화면 이탈 시 정리한다. static 개발 fallback은 별도 scope/style로 선택하고 bearer로 요청하지 않는다.
- SceneImage는 해당 레이어에 적합한 후보만 변경 key에 포함해 다른 레이어의 불필요한 원본 재로딩을 줄인다.

## 현재 장면의 변경 확인

플레이 중 보이는 창에서 15초 간격으로 단일 catalog 요청을 수행한다. 요청을 겹치지 않고 숨긴 창에서는 타이머/현재 읽기를 중단해 원본을 해제한다. 돌아오면 다시 확인한다. scene/context/state_version/UID 변경 시 이전 결과가 현재 catalog를 덮어쓰지 못한다. 사용자는 장면 이미지 다시 확인 버튼으로 즉시 확인할 수도 있다.

조회 실패 시 개발 게임의 기존 학교/사무실·인물 fallback과 오류 안내를 유지하며 대화를 막지 않는다. fallback을 실제 승인 자산이나 최종 스타일로 바꾸어 표시하지 않는다. HTTP 게임 adapter에 이 media source를 주입하면 GameStore.refreshPresentation도 호출하도록 준비했고 session/state_version fence를 보강했다. 현재 Firebase 게임은 mock이므로 B presentation endpoint를 호출하거나 조작하지 않는다.

## 실제 로컬 배경 등록

`tools/import_development_backgrounds.py`는 기본 dry run이며 명시적 --apply에서만 기존 개발 배경 두 장을 한 명의 확인된 기존 Firebase owner에게 등록한다. user 존재/disabled와 현재 binding/scope/auth epoch를 읽고 owner를 확인했다. UID/이메일/비밀번호·서비스 키 내용을 보고서에 넣지 않는다.

| 원본 | 장면 조건 | 등록 직후 상태 |
|---|---|---|
| school-courtyard-v1.png | campus_courtyard / afternoon | REVIEW_PENDING / PRIVATE / NONE |
| office-daylight-v1.png | office_open_plan / afternoon | REVIEW_PENDING / PRIVATE / NONE |

사용자가 지정한 일반 사용자 계정의 owner scope로 dry run 후 로컬 적용했다. style은 기존 A 생성 규격 experimental_photoreal_v1을 사용하며 최종 팀 승인과 구분한다. 두 파일은 새로 생성하지 않았고 원본을 immutable attempt 경로로 복사·검사했다. 생성 job/context를 임의로 만들지 않았다. import 결과는 Git 제외 `.local/firebase/background-import.json`에 있다.

품질/공유를 자동 승인하지 않았다. 관리자 계정의 같은 웹 `/review`에서 원본을 보고 장면·구도·스타일과 사유를 확인해 품질 승인하면, 일반 사용자 `/game`의 해당 장소에서 새 catalog를 통해 선택된다. 기존 학교 장면은 학교 자산만 적합하고 office는 그 장소가 승인된 경우에만 사용한다. 품질 승인은 OWNER 재사용을 허용하며 다른 계정 전체에 공개하는 승인이 아니다.

operator import는 자산 root 공통 lock과 SQL 트랜잭션의 현재 scope/삭제 journal 재확인을 사용한다. 같은 파일/소유 epoch/조건의 재적용은 같은 ID를 반환하고 이미 거절·차단된 자산을 재승인/재활성화하지 않는다. dry run은 자산 파일이나 asset 행을 생성하지 않는다.

두 원본은 이미 frontend/public의 공개 개발 fallback으로 사용하던 시안이다. 비공개 등록은 새 자산 레코드/원본 API의 접근 범위를 뜻하며, 기존 공개 시안의 픽셀까지 기밀로 전환한 것은 아니다. 실제 개인 이미지와 개발 공개 시안을 구분한다.

## 변경 범위 검증

- frontend 36개 통과: 신규 인증 catalog/버전/blob/fallback/늦은 결과 9, 갱신·문맥/숨김/중복 방지 2, 관련 기존 선택/레이어/포털 25.
- backend 6개 통과: scene catalog의 신원·공개 DTO·품질/권한/semantic·원본 버전 3, import 기본 dry run·재적용·삭제 fence 및 import→검토→승인→catalog→원본 흐름 3.
- 합계 42개 변경 범위 확인. 최초 frontend 실패 1개는 비동기 원본 대신 초기 기본 장면의 role=img를 잡는 시험 대기 조건이었다. 승인 원본 alt로 기다리도록 고쳐 해당 실패 1개만 다시 통과했다.
- TypeScript/default build와 실제 Firebase 모드 build 성공. 기존 전체 suite/GPU/실계정 로그인 토큰 검증을 반복하지 않았다.
- 실제 사용자 자산을 자동 품질 승인해 시험하지 않았다. import→승인→원본의 완주는 임시 DB/합성 PNG에서 수행했으며, 실제 배경 두 장의 품질 결정은 관리자에게 남겨뒀다.
- 실행 반영 후 웹/API 각 200, 익명 scene catalog 401, OpenAPI의 catalog/expected_version 계약을 확인했다. 연결 반영 직후 실제 등록 자산 2개는 당시 REVIEW_PENDING/PRIVATE/NONE이고 job은 없었으며 두 파일 hash가 모두 일치했다. 근거는 `.local/firebase/scene-connection-readiness.json`이다.

## 유지한 경계

Firebase에는 계정/권한을 사용한다. 이번 신규 자산 메타데이터는 로컬 SQLite, PNG는 로컬 파일이며 Firestore asset 자동 동기화나 cloud 파일 저장 완료가 아니다. Firestore 문서 쓰기/역할·비밀번호 변경/GPU 생성은 0이다.

실제 B game credential/commit/outbox·현재 문맥, 새 context를 만드는 재생성, cloud 왕복/복원, 계정 이전/삭제와 관리자 운영 공유/차단 API는 남아 있다. 학교/사무실은 기존 개발 시안이고 인물은 여전히 별도 승인 이미지가 없으면 기존 개발 실루엣을 사용한다. T041의 A 로컬 렌더 연결이 진전됐어도 이 전체 연동을 완료로 체크하지 않는다.


후속: 사용자의 사무실 품질 승인 저장과 학교 검토 대기 상태를 확인했다. 상단 메시지를 놓치기 쉬운 문제를 개선한 결과는 [승인 피드백](review-approval-feedback-2026-11-28.md)에 기록한다. 위 표/최초 readiness는 등록 직후 상태의 이력이다.
