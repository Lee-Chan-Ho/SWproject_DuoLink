# T042 파일 격리·복원 활성화 구현 · 2026-11-26

## 1. 참조 없는 파일의 단계적 격리

`OrphanFiles.scan`은 asset root의 attempts 아래 일반 파일만 조회해 후보/크기/hash/stat과 scan ID를 기록한다. 기본 유예 기간은 24시간이다. 등록된 자산은 차단/삭제 상태여도 보호하고, 미종료 generation attempt 경로와 새 파일도 제외한다. symlink/junction 및 root 밖 경로는 거부한다. scan 자체는 파일을 이동하지 않는다.

`quarantine(scan_id)`는 후보의 fingerprint/hash/현재 DB 참조를 다시 확인하고, MOVING ledger를 커밋한 뒤 root 안의 `.quarantine/{candidate_id}/image.png`로 단일 파일을 이동한다. 현재 자산 등록과 생성/복구 파일 쓰기는 같은 프로세스·프로세스 간 재진입 가능한 root 잠금을 공유한다. 파일 I/O와 SQL write transaction은 분리했다. 파일 삭제나 디렉터리 재귀 이동은 없다.

이동 직후 중단되면 `reconcile`이 원본/목적지의 존재와 hash를 대조해 ledger를 조정한다. 양쪽 존재/미존재/내용 충돌은 자동 채택하지 않는다. 격리 파일의 자동 삭제/보존 만료는 설정하지 않았다. 잠금 대기 초과는 재시도 가능한 상태이고, 생성 worker는 이미 얻은 history를 실패 처리하지 않고 RECONCILING으로 유지한다.

## 2. 백업 복원 후 접근 재개

백업은 SHA-256 확인 후 별도 staging에만 복원한다. staging은 원래 asset/scope snapshot과 backup SHA marker를 보존하되 모든 자산을 차단하고 작업을 취소한다. staging DB 자체를 현재 권한 원본으로 사용할 수 없다.

`activate_staged_asset`는 현재 권한 DB에 이미 존재하는 asset/scope만 대상으로 한다. principal/auth epoch/lifecycle epoch·asset version·콘텐츠와 의미/스타일을 대조하고 현재 삭제 journal/차단/품질 상태를 확인한다. 검증된 PNG만 새 불변 캐시 경로로 복사하고, I/O 이후 같은 조건을 재확인해 file_path만 연결한다. 현재 visibility·quality·reuse·소유권을 백업 값으로 덮어쓰지 않는다. 복원 중 권한 철회도 등록을 차단한다.

현재 신뢰할 identity/삭제 journal이 없거나 백업에만 존재하는 자산은 계속 격리한다. 완전한 DB 손실 상황에서 오래된 owner 문자열만으로 새 계정이나 권한을 만드는 기능은 의도적으로 제공하지 않는다. 실제 계정 원본/인증 계약은 별도 후속 통합 대상이다.

## 3. Manifest 인덱스와 감사

`rebuild_manifest_index`는 격리 manifest를 현재 자산과 기존 SYNCED attempt ledger에 정확히 대조하고 원격 manifest hash/version·이미지 hash/크기/version 확인 후 remote head를 복구한다. 현재 권한·version을 다시 확인하며 미확인 manifest/새 소유권은 자동 등록하지 않는다. 실제 provider는 T043에서 별도 확인한다.

`recovery_events`에 scan·이동 준비/결과/중단 조정·backup/staging·manifest 격리/인덱스·캐시 재연결/거부를 기록한다. 운영은 local CLI이고 공개 HTTP 권한을 새로 만들지 않았다.

## 실행 도구

worktree 루트에서 공통 `--database <현재 DB> --assets <현재 asset root>` 뒤에 명령을 붙인다.

```powershell
backend/.venv/Scripts/python.exe tools/recover_assets.py --database .local/app-dev/media.sqlite --assets .local/app-dev/assets scan
# 후보가 있을 때만, 출력 scan_id를 사용한다.
backend/.venv/Scripts/python.exe tools/recover_assets.py --database .local/app-dev/media.sqlite --assets .local/app-dev/assets quarantine --scan-id '<scan_id>'
backend/.venv/Scripts/python.exe tools/recover_assets.py --database .local/app-dev/media.sqlite --assets .local/app-dev/assets reconcile-files
backend/.venv/Scripts/python.exe tools/recover_assets.py --database .local/app-dev/media.sqlite --assets .local/app-dev/assets events
```

그 외 `backup --output`, `stage --backup --output --sha256`, `activate --stage --source-assets --asset-id`, `manifest-import --manifest`, `manifest-rebuild --quarantine-id`를 제공한다. 백업/복원 출력 파일을 덮어쓰지 않는다. manifest-rebuild에만 명시적인 S3 설정이 필요하다. CLI는 GPU worker를 실행하지 않는다.

## 실행 결과

변경 범위 18개 시험을 한 번에 실행해 9.04초에 통과했다. 신규 15개와 기존 캐시 복구/격리 backup/실제 생성 없는 worker 성공 경계 3개다. 스캔 후 새 참조/변조, 활성 attempt/등록 자산 보호, 파일 이동 직후 중단, 프로세스 간 잠금, 복원 중 삭제, principal/auth epoch/version/차단/소유자 삭제/미확인 asset 거부, 신뢰된 manifest만 head 복구를 포함한다. 전체 suite·GPU·클라우드 시험은 반복하지 않았다.

실제 CLI로 기존 격리 GPU run `d4959a0000644e6397cd488fb851c363`의 DB/asset root를 scan했다. scan ID `58df5f1a9d7f48c18dbbf1093c9a41ca`, 후보 0·건너뜀 0·이동 0이었다. 실제 자산 파일을 이동/삭제하거나 live 권한을 되살리는 작업은 하지 않았다. 테스트 안의 파일 이동/복원은 임시 fixture에만 적용했다. T042 로컬 구현은 완료했고 실제 클라우드 증거는 T043, 계정 인증 연결은 T041/계정 계약에서 계속 추적한다.
