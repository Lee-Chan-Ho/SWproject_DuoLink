# A 웹 세션·자산 접근 연결 초안 · 2026-11-28

상태: A 측 경계 구현 / 실제 인증 공급자·credential 형식·계정 DB 담당·팀 합의는 미확정.

`create_app(session_verifier=...)`로 서버가 신뢰하는 비동기 `SessionVerifier.verify(Request)`를 주입한다. 검증기는 실제 cookie/bearer를 검증한 뒤 `VerifiedSession(principal_id, auth_epoch, owner_scope, owner_epoch, expires_at, capabilities)`를 반환해야 한다. 이 객체는 클라이언트가 보내는 JSON이 아니다. role/owner 헤더·query·목 로그인 상태로 이 객체를 만들면 안 된다. 서명·철회·인증 공급자 확인은 실제 검증기에서 수행해야 하며 현재 구현에서 제공됐다고 보지 않는다.

A는 추가로 UTC epoch 초 만료, 현재 scope의 principal/auth_epoch/lifecycle_epoch/삭제 상태를 확인한다. 관리자 읽기에는 `media:admin` capability를 요구한다. 이 명칭의 실제 역할 매핑은 팀 합의 전 초안이다. 검증기를 연결하지 않은 기본 앱은 SESSION_AUTH_NOT_CONFIGURED/503으로 닫힌다.

| 구현 경로 | 경계 |
|---|---|
| GET /api/assets | 검증된 본인 scope + 허용된 공유 자산, cursor/limit |
| GET /api/assets/{id} | 본인 생성 근거와 공개 DTO 분리 |
| GET /api/assets/{id}/content | 현재 권한/품질/버전·로컬 hash 확인 |
| GET /api/admin/media/assets | 관리자 capability, 유형/품질/lifecycle/검색/cursor |
| GET /api/admin/media/assets/{id}/content | 관리자 capability + 원본 접근 감사 |
| GET /api/admin/media/audit | 관리자 capability, 원본 접근 이력 |

응답은 private/no-store, Vary Cookie/Authorization이다. query로 owner_scope/owner_epoch/principal_id/role을 지정하면 거부한다. 브라우저 변경 API는 이번에 열지 않았다. 실제 검토/관리 변경을 합칠 때는 기존 버전 CAS와 audit를 유지하고 cookie 기반 변경 요청의 CSRF/Origin을 실제 인증 방식에 맞춰 합의해야 한다. 기존 loopback 운영자 콘솔의 검토 세션은 별도다.

검증: 인프로세스 fake verifier로 기본 닫힘/소유자/타인/private·public/공유 철회/만료/auth_epoch/위조 role/admin capability/접근 감사 4개 시험을 확인했다. 실제 B 인증 검증이나 조직의 역할 부여가 완료됐다는 뜻은 아니다.

계정 이전은 두 credential 확인과 게임/미디어 소유권 일관성이 필요하므로 아직 구현/노출하지 않는다. 실제 계정 삭제의 운영 완료도 목 화면의 삭제 대기와 구분한다. 음성 복제·사용자 사진 기능은 채택/동의 합의 없이 활성화하지 않는다.
