# 승인 장면과 렌더링 계약

**버전** 0.2.0 제안 · **갱신일** 2026-11-24

게임 상태는 B가 승인하고 A는 그 의미에 맞는 자산·배치를 선택한다.
이 필드명은 B 합의 전의 계약 초안이다.

## B가 제공하는 의미 정보

session_id, state_version, scene_id, scene_revision, location_id, time_of_day,
등장 인물별 character_id·appearance_id·emotion·outfit_id·pose,
event_id 또는 ending_id, generation_allowed를 제공한다.
미정 사건·결말과 비적용 변형은 null로 표현한다.
주인공 참조는 서버가 확인한 owner_scope에 속해야 한다.

## 렌더링 결과 예시

```json
{
  "schema_version": "1.1",
  "context_id": "ctx_demo_state4",
  "composition_id": "cmp_demo_1",
  "composition_revision": 1,
  "session_id": "session_demo",
  "state_version": 4,
  "scene_id": "scene_demo",
  "scene_revision": 2,
  "render_mode": "LAYERED",
  "logical_size": {"width": 1920, "height": 1080},
  "elements": [
    {
      "element_id": "background",
      "asset_id": "asset_bg_demo",
      "layer": "BACKGROUND",
      "anchor": "center",
      "x": 0.5,
      "y": 0.5,
      "scale": 1.0,
      "reference_height": 1080,
      "z_index": 0,
      "visible": true
    },
    {
      "element_id": "character_demo",
      "asset_id": "asset_character_demo",
      "layer": "CHARACTER",
      "anchor": "bottom_center",
      "x": 0.5,
      "y": 1.0,
      "scale": 1.0,
      "reference_height": 900,
      "z_index": 200,
      "visible": true
    }
  ],
  "full_cg_asset_id": null,
  "pending_job_ids": [],
  "fallback_used": false
}
```

asset ID와 900 논리 높이는 검증용 예시다.
배경은 컨테이너를 채우고 캐릭터 높이는 reference_height×scale을 컨테이너 높이에 환산한다.
논리 높이는 생성 파일 해상도와 별도다.
기본 z 대역은 0 배경, 100 후방, 200 인물, 300 전경, 400 화면 효과다.
UI는 별도 500 이상 컨테이너에 두며 이미지가 입력 조작을 가리지 못하게 한다.
같은 레이어에서는 z_index와 element_id의 안정 정렬을 사용한다.

## 유효성·전환

- LAYERED는 full_cg_asset_id가 null이며 필요한 배경과 독립 sprite를 참조한다.
- FULL_CG는 full_cg_asset_id 하나를 표시하고 일반 elements는 빈 배열로 둔다. 대사·입력 UI는 유지한다.
- x/y는 초기 0~1 정규화 범위, scale과 reference_height는 양의 유한수다.
- 숨김은 visible=false로 표현하며 데이터의 임의 실행 코드·CSS 문자열은 받지 않는다.
- 표정 교체는 같은 인물 element_id의 asset_id만 변경한다.
- 장소 변경은 새 scene_revision을 수신하고 승인된 변경 범위에 맞춰 배경을 선택한다.
- 이미지를 preload/decode한 뒤 현재 키가 일치할 때 적용한다. 요소 누락은 해당 fallback 또는 기본 장면을 제공한다.
- 파일 권한과 composition 권한은 각각 확인한다. composition의 참조만으로 다운로드 권한을 부여하지 않는다.

## 개정과 저장

state_version은 B 게임 상태, scene_revision은 승인 장면, composition_revision은 확정 문맥의 표시 개정이다.
context_id/key가 정확히 같은 문맥에서만 composition_revision이 증가한 결과를 채택한다.
오래된 state 응답이 새로운 턴을 덮어쓰지 않도록 state_version도 비교한다.
로그아웃·계정 전환에서는 auth_epoch를 증가시키고 이전 fetch·blob URL·TTS 큐를 폐기한다.

기본 snapshot은 불변이다. 비동기 생성 결과를 반영한 새 composition은 별도 ID로 만든다.
PresentationHead는 B가 커밋한 context별로 독립 관리한다.
이어하기는 B가 보관한 snapshot에서 시작하고 같은 context의 유효한 최신 head가 있으면 적용한다.
다른 state_version이나 scene_revision의 head를 가져오지 않는다.
두 요소 동시 완료 시 최신 head에 기대 intent가 같은 요소의 patch만 병합한다.
자세한 역순·동시 갱신 규칙은 [상세 설계 D02](../detailed-design.md)를 따른다.

## 품질 확인

캐릭터는 decode 가능한 PNG RGBA, 실제 투명 영역, 비어 있지 않은 인물,
기준 외형·의상·표정, 가장자리·앵커 정합을 확인한다.
투명/밝은/어두운 배경에서 확인하고 자동 검사 결과와 수동 품질 판정을 분리 기록한다.
일반 배경은 인물·게임 UI가 없는지 검토한다.
기본 검토 도구의 승인 결과가 ACCEPTED인 파일만 플레이 화면에 제공한다.
공유 승인은 품질 승인과 별도이며 미승인·거절 원본 미리보기는 검토 권한 경로로만 제공한다.
1920×1080·1366×768은 초기 브라우저 시험 뷰포트이며 생성 해상도 요구가 아니다.
