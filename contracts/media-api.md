# A 미디어 서비스와 worker 계약

**버전** 0.2.0 제안 · **갱신일** 2026-11-24

## 공통

게임 API의 검증된 principal·세션 접근·CSRF 정책을 공유한다.
모든 조회는 owner_scope·privacy·삭제/차단 상태를 검사한다.
존재를 숨겨야 하는 다른 소유자 자산·작업은 404, 관리자 역할 부족은 403을 반환한다.
202는 영속 작업 등록 성공, 실제 파일 생성·업로드 완료는 후속 상태로 확인한다.
오류 형식은 [게임 계약](game-api.md)과 동일하다.

## A의 HTTP 표면

| 메서드·경로 | 계약 |
|---|---|
| GET /api/assets | session_id, asset_type, character_id, appearance_id, expression, pose, outfit_id, style_id, render_mode, cursor, limit으로 접근 가능한 자산 검색 |
| GET /api/assets/{id} | 권한별 metadata projection·품질·visibility/review/reuse·동기화 상태·content 경로 제공 |
| GET /api/assets/{id}/content | owner scope·품질·삭제/차단 검사 후 local/object bytes 전달. 개인은 private no-store |
| POST /api/image-jobs | request_id, context_id, session_id, state_version, scene_id/revision, purpose, target_element_id, reference IDs. 서버가 확정 문맥·scope epoch·한도·허용 mapping 검증 |
| GET /api/image-jobs/{id} | 생성 status·실패 단계·retryable·asset IDs·원래 장면 제공 |
| POST /api/image-jobs/{id}/retry | 같은 작업의 재시도 요청. 제출 불확실은 reconciliation 우선 |
| POST /api/image-jobs/{id}/cancel | 202 cancel_version 반환. 결과 등록 차단과 실제 실행 종료 상태를 구분 |
| GET /api/quality-reviews | quality_reviewer 역할의 기본 검토 대기 목록 |
| GET /api/quality-reviews/{id}/preview | 검토 권한·삭제 상태 확인 후 검사 전 원본/합성 미리보기, no-store·audit |
| POST /api/quality-reviews/{id}/decision | idempotency_key, expected_asset_version, decision, checks, reason. 품질 승인/거절 |
| POST /api/quality-reviews/{id}/regenerate | 원 job·거절 사유를 연결한 새 작업, 한도와 scope 재검증 |
| GET /api/upload-jobs/{id} | local/queue/transfer/manifest/register 단계와 상태, 재시도 예정·실패 이유 |
| POST /api/upload-jobs/{id}/retry | 소유자 또는 담당 권한 검사 후 기존 등록을 대조하며 재처리 |
| DELETE /api/assets/{id} | 202 deletion_id 반환, tombstone·대기 작업 취소 |
| GET /api/deletions/{id} | 제공 차단·파일/manifest/cache/복제본 처리 범위별 성공·실패·대기 |
| GET /api/admin/assets | 조건부 관리자 목록·필터·레이어/알파/생성 기록 조회 |
| PATCH /api/admin/assets/{id} | 조건부 공유 승인·거절·차단·라벨 변경. expected_lifecycle_version과 사유 기록 |

초기 목록 limit은 30, 최대 100이다. 파일 content 경로는 object key·ComfyUI 경로와 분리한다.
클라우드 파일이 아직 없으면 같은 호스트의 검증된 로컬 파일을 제공한다.
완료된 업로드라도 최신 접근/삭제 상태를 우선한다.
비공개 브라우저 캐시는 auth_epoch별 memory로 관리하고 로그아웃 시 blob URL을 revoke한다.

## 생성 요청 예시

```json
{
  "request_id": "img_req_demo",
  "context_id": "ctx_demo_state4",
  "session_id": "session_demo",
  "state_version": 4,
  "scene_id": "scene_demo",
  "scene_revision": 2,
  "purpose": "CHARACTER",
  "target_element_id": "character_demo",
  "reference_asset_ids": []
}
```

사용자 자유 workflow JSON·모델 경로·object 경로·owner_id는 입력으로 받지 않는다.
서버는 승인 장면과 허용 workflow registry에서 purpose·node 입력·출력 규격을 결정한다.
작업 응답은 job_id, status, scene_id/revision, asset_ids, retryable, last_error를 반환한다.
context_id/key, quality_review_id, cancel_version과 외부 실행 조정 상태도 반환한다.
동일 principal·request_id에 다른 요청 본문은 409, 이미 존재하는 동등 작업은 기존 job ID를 반환한다.

## ComfyUI adapter

| 연산 | 설치 환경에서 검증할 계약 |
|---|---|
| POST /prompt | API 형식 workflow와 client_id. prompt_id·큐 번호 또는 노드 오류 확인 |
| GET /history/{prompt_id} | 완료 이력과 출력 이미지의 filename/subfolder/type 확인 |
| GET /view | 검증된 history 출력 참조만 사용해 bytes 수신·decode |
| GET /queue | 제출 불확실·재시작 후 진행 여부 대조 |
| WS /ws | client_id 상관관계로 progress 수신, 단절 시 history polling 복구 |
| GET /system_stats, /object_info | 개발 환경·필요 노드/모델 가용성 확인 |

현재 base URL은 제공 설계서의 127.0.0.1:8188을 초기 설정으로 사용한다.
실제 Desktop의 경로·workflow 입력·호출자 지정 prompt_id 지원은 G1에서 확인한다.
WebSocket의 노드 executed 메시지만으로 파일 생성 완료를 판정하지 않는다.
history 출력·다운로드·포맷/알파 자동 검사·로컬 검토 등록 후 REVIEW_PENDING으로 표시한다.
담당자 품질 승인 트랜잭션 완료 후 READY로 전환한다.

외부 호출 직전 SUBMITTING을 영속 기록한다.
응답 소실은 SUBMISSION_UNKNOWN으로 전환하고 지원되는 상관 정보로 history/queue와 대조한다.
실행 여부가 불명확하면 담당자 확인 대상으로 두며 무한 자동 재제출하지 않는다.
최초 파일/자산 등록부터 owner scope epoch·job cancel_version·lease·참조 자산 버전을 같은 트랜잭션에서 검사한다.
소유자 삭제가 반영되기 전의 과거 outbox도 scope를 재활성화하지 못한다.
검증된 결과가 오래된 장면이면 자산만 보관한다.
논리 취소는 결과 사용을 막는다. 공유 Desktop의 전역 interrupt는 개별 취소에 사용하지 않는다.

## 업로드와 저장소 adapter

공통 연산은 put(key, bytes, metadata), stat(key), read(key), delete(key)다.
local 개발 adapter와 S3 호환 object adapter가 같은 의미를 제공한다.
클라우드 접속 endpoint·region·bucket·credential은 서버 설정이며 VITE 환경 변수에 넣지 않는다.
key는 owner 범위·asset/file·lifecycle·attempt ID로 정하고 사용자 이름·대화·원문 prompt를 포함하지 않는다.
외부 쓰기 전 attempt ledger를 영속 기록하고 유효한 lease/epoch의 시도만 현재 key로 게시한다.

파일 업로드 후 stat의 길이와 SHA-256 metadata를 대조하고 지원되는 checksum도 확인한다.
그 다음 제한된 metadata manifest를 업로드·검증한다.
민감 prompt 원문은 manifest에서 제외하고 provenance 참조만 보관한다.
object 파일·manifest 확인 후 현재 권한·품질·owner epoch·asset version을 재검사하고 SQLite file·upload job을 함께 SYNCED로 전환한다.
metadata 등록 실패는 stage=REGISTER 실패로 두고 객체를 다시 조회한 뒤 수렴시킨다.
S3 ETag가 파일 SHA-256과 같다고 가정하지 않는다.

worker는 lease_token·lifecycle_version을 I/O 전후에 확인한다.
삭제가 끼면 최종 등록을 거부하고 업로드된 고아 파일·manifest를 정리한다.
전송 중 또는 외부 종료가 불명확한 attempt가 남으면 PENDING_RECONCILIATION으로 두고 물리 삭제 완료를 표시하지 않는다.
재시도 상한 도달 시 FAILED 상태와 담당자 재시도 경로를 제공한다.

## 개인정보·관리자·음성 확장

공용 승인 조건은 visibility=PUBLIC·review_status=APPROVED·quality_status=ACCEPTED·reuse_scope=PUBLIC·삭제/차단 없음이다.
신규 결과는 PRIVATE·NOT_REQUESTED·UNCHECKED·NONE으로 시작하고 공개 전환 트랜잭션에서 후보 검사를 확인한다.
제공 콘텐츠는 스펙 FR-025의 15세 이용가에 가까운 간접 연출 기준을 따른다.
초기 생성 실연의 품질 도구는 quality_reviewer 권한으로 장면·외형·수위를 확인해 ACCEPTED로 표시한다.
검사 전 결과는 검토용으로 제공하고 플레이 화면은 기존 CG를 유지한다.
이 수동 확인은 초기 품질 판정의 계획 기본안이며 자동 판정 방식은 실측 후 구체화한다.
불확실 분류는 PRIVATE를 유지한다. cloud 저장 성공으로 공개 상태를 바꾸지 않는다.
기본 품질 도구는 운영 대시보드와 독립적으로 제공하고 reviewer 자격은 서버 운영 설정에서만 발급한다.
공용 응답은 표시 태그와 파일 규격·content 경로로 제한한다.
owner/session·참조 대화·prompt·실제 저장 경로는 소유자/검토자 전용 projection에서만 제공한다.
관리자는 기본적으로 메타데이터를 보고 원본 접근에는 필요 사유·권한·audit를 남긴다.
차단된 공용 자산은 이후 검색·조회·재사용에서 제외한다.

음성 복제 채택 시 제안 경로는 POST/GET /api/voices,
POST /api/voice-jobs, GET /api/voice-jobs/{id}, DELETE /api/voices/{id}다.
화자 동의·소유권·보관/삭제 범위 검증이 전제다.
등록·프로필·합성·삭제 상태를 기본 TTS 설정과 분리하고 실패 시 기본 음성/텍스트를 유지한다.
이 경로는 확장 설계이며 모델·인증·실제 구현 채택은 별도 판단한다.

## 제한·복구·호환

한도 초과는 429 QUEUE_LIMIT과 retry_after, workflow 입력 오류는 422 WORKFLOW_INPUT_INVALID다.
scope 삭제·버전 충돌은 409 OWNER_REVOKED/ASSET_VERSION_CONFLICT로 표시한다.
업로드 transient 오류만 자동 재시도하며 품질 거절·권한·workflow 오류는 담당자 조정이 필요하다.
설정값·검사 항목·manifest v1·인덱스 복원 규칙은 [상세 설계 D04~D08](../detailed-design.md)을 따른다.
v0.3의 privacy_level=PENDING_REVIEW는 PRIVATE+review_status=PENDING으로 가져온다.
