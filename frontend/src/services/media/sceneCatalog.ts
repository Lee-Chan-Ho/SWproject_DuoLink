import type { AssetScope, SceneAsset } from './assetSelector';

export const developmentScope: AssetScope = { principalId: null, authEpoch: 0, styleId: 'development-concept' };
export const developmentBackgrounds = {
  school: { locationId: 'campus_courtyard', label: '학교', url: '/media/backgrounds/school-courtyard-v1.png', alt: '학교 중정 · 개발용 실사 배경 시안' },
  office: { locationId: 'office_open_plan', label: '직장 사무실', url: '/media/backgrounds/office-daylight-v1.png', alt: '직장 사무실 · 개발용 실사 배경 시안' },
} as const;
export const currentDevelopmentSetting = 'school' as const;
export const developmentSceneAssets: readonly SceneAsset[] = [{
  assetId: 'fixture_background', version: 2, source: 'LOCAL', kind: 'BACKGROUND',
  url: developmentBackgrounds.school.url, alt: developmentBackgrounds.school.alt,
  styleId: 'development-concept', lifecycle: 'ACTIVE', quality: 'APPROVED',
  visibility: 'PUBLIC', ownerId: null, reuseApproved: true,
  access: { allowed: true, principalId: null, authEpoch: 0 },
  locationId: 'campus_courtyard', timeOfDay: 'afternoon', eventId: null, endingId: null,
  characters: [], isDefault: false,
}, {
  assetId: 'fixture_character_main', version: 1, source: 'LOCAL', kind: 'CHARACTER',
  url: '/media/character-fixture.svg', alt: '개발용 인물 실루엣 · 최종 캐릭터 아님',
  styleId: 'development-concept', lifecycle: 'ACTIVE', quality: 'APPROVED',
  visibility: 'PUBLIC', ownerId: null, reuseApproved: true,
  access: { allowed: true, principalId: null, authEpoch: 0 },
  locationId: null, timeOfDay: null, eventId: null, endingId: null,
  characters: [{ characterId: 'character_main', appearanceId: 'appearance_fixture', emotion: null, outfitId: 'outfit_fixture', pose: 'standing' }], isDefault: true,
}, {
  assetId: 'fixture_office_background', version: 1, source: 'LOCAL', kind: 'BACKGROUND',
  url: developmentBackgrounds.office.url, alt: developmentBackgrounds.office.alt,
  styleId: 'development-concept', lifecycle: 'ACTIVE', quality: 'APPROVED',
  visibility: 'PUBLIC', ownerId: null, reuseApproved: true,
  access: { allowed: true, principalId: null, authEpoch: 0 },
  locationId: 'office_open_plan', timeOfDay: 'afternoon', eventId: null, endingId: null,
  characters: [], isDefault: false,
}];
// APPROVED here means reviewed for this isolated development preview, not final team/game approval.
// School is the current work setting; office is prepared for later approved scene mapping.
// ComfyUI experiment results remain REVIEW_PENDING; HTTP mode gets no fixture catalog.
