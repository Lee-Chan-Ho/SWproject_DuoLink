import type { CompositionElement, SceneComposition, SemanticScene } from '../../types/scene';

/** Internal display projection, not the B/cloud manifest or an authorization decision. */
export interface SceneAsset {
  assetId: string; version: number; source: 'LOCAL' | 'CLOUD';
  kind: CompositionElement['layer'] | 'FULL_CG'; url: string; alt: string; styleId: string;
  targetElementId?: string;
  lifecycle: 'ACTIVE' | 'DELETED' | 'BLOCKED'; quality: 'APPROVED' | 'REVIEW_PENDING' | 'REJECTED';
  visibility: 'PUBLIC' | 'PRIVATE'; ownerId: string | null; reuseApproved: boolean;
  access: { allowed: boolean; principalId: string | null; authEpoch: number };
  locationId: string | null; timeOfDay: string | null; eventId: string | null; endingId: string | null;
  characters: { characterId: string; appearanceId: string; emotion: string | null; outfitId: string | null; pose: string | null }[];
  isDefault: boolean;
}
export interface AssetScope { principalId: string | null; authEpoch: number; styleId: string }

// Cloud/private content must be served by an authorized same-origin endpoint, never arbitrary URLs.
export function safeAssetUrl(url: string) {
  return /^\/(media|api\/assets)\/[A-Za-z0-9_./-]+$/.test(url)
    && url.split('/').every(part => part !== '.' && part !== '..') && !url.includes('//');
}

function fitness(asset: SceneAsset, scene: SemanticScene, scope: AssetScope): number | null {
  if (!safeAssetUrl(asset.url) || asset.lifecycle !== 'ACTIVE' || asset.quality !== 'APPROVED'
    || asset.styleId !== scope.styleId || !asset.access.allowed
    || asset.access.principalId !== scope.principalId || asset.access.authEpoch !== scope.authEpoch
    || (asset.visibility === 'PRIVATE' ? !scope.principalId || asset.ownerId !== scope.principalId
      || !asset.url.startsWith('/api/assets/') : !asset.reuseApproved)) return null;
  // An event/ending-specific image is never a generic fallback for another event.
  if ((asset.eventId !== null && asset.eventId !== scene.event_id)
    || (asset.endingId !== null && asset.endingId !== scene.ending_id)
    || (asset.locationId !== null && asset.locationId !== scene.location_id)
    || (asset.timeOfDay !== null && asset.timeOfDay !== scene.time_of_day)) return null;
  if (asset.kind === 'BACKGROUND' && asset.characters.length) return null;
  if (asset.kind === 'CHARACTER' && asset.characters.length !== 1) return null;
  if (new Set(asset.characters.map(item => item.characterId)).size !== asset.characters.length) return null;
  if (asset.characters.some(character => {
    const current = scene.characters.find(item => item.character_id === character.characterId);
    return !current || current.appearance_id !== character.appearanceId
      || (character.emotion !== null && current.emotion !== character.emotion)
      || (character.outfitId !== null && current.outfit_id !== character.outfitId)
      || (character.pose !== null && current.pose !== character.pose);
  })) return null;
  if (!asset.isDefault && ((asset.locationId === null && ['BACKGROUND','FULL_CG'].includes(asset.kind))
    || (asset.kind === 'FULL_CG' && asset.characters.length !== scene.characters.length))) return null;
  // A default cannot smuggle a partial/wrong cast into a neutral fallback.
  if (asset.kind === 'FULL_CG' && asset.characters.length > 0 && asset.characters.length !== scene.characters.length) return null;
  return (asset.eventId !== null || asset.endingId !== null ? 100 : 0)
    + (asset.locationId !== null ? 20 : 0) + (asset.timeOfDay !== null ? 5 : 0)
    + asset.characters.reduce((sum, item) => sum + 10 + (item.emotion !== null ? 3 : 0), 0)
    - (asset.isDefault ? 1000 : 0);
}

/** Designated -> eligible local -> eligible cloud; fitness ranks only within that scope. */
export function selectSceneAssets(scene: SemanticScene, composition: SceneComposition, assets: readonly SceneAsset[], scope: AssetScope, target?: CompositionElement): SceneAsset[] {
  if (scene.session_id !== composition.session_id || scene.state_version !== composition.state_version
    || scene.scene_id !== composition.scene_id || scene.scene_revision !== composition.scene_revision) return [];
  const kind = target?.layer ?? (composition.render_mode === 'FULL_CG' ? 'FULL_CG' : 'BACKGROUND');
  const designated = target?.asset_id ?? (kind === 'FULL_CG' ? composition.full_cg_asset_id
    : composition.elements.find(item => item.layer === 'BACKGROUND' && item.visible)?.asset_id);
  const seen = new Set<string>();
  return assets.filter(asset => asset.kind === kind
    && (asset.kind !== 'CHARACTER' || (asset.targetElementId ?? asset.characters[0]?.characterId) === target?.element_id))
    .map(asset => ({ asset, score: fitness(asset, scene, scope) }))
    .filter((item): item is { asset: SceneAsset; score: number } => item.score !== null)
    .sort((a, b) => {
      const tier = (asset: SceneAsset) => asset.assetId === designated ? 0 : asset.source === 'LOCAL' ? 1 : 2;
      return tier(a.asset) - tier(b.asset) || b.score - a.score || b.asset.version - a.asset.version
        || a.asset.assetId.localeCompare(b.asset.assetId);
    }).map(item => item.asset).filter(asset => {
      const key = asset.assetId + ':' + asset.version;
      if (seen.has(key)) return false;
      seen.add(key); return true;
    }).slice(0, 8);
}

export function sceneDisplayKey(scene: SemanticScene, composition: SceneComposition, scope: AssetScope) {
  return JSON.stringify([scene, composition, scope]);
}
