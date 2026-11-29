import { z } from 'zod';
import { identifier, semanticSceneSchema } from '../../types/scene';
import { firebaseAuth, firebaseRequest, firebaseImage } from '../firebaseAuth';
import { ReviewError } from '../review';
import type { SceneAsset } from './assetSelector';
import type { SceneMediaSource } from './sceneMedia';

const rules = semanticSceneSchema.omit({ session_id: true, state_version: true, scene_id: true, scene_revision: true, generation_allowed: true });
const entry = z.object({ asset_id: identifier, version: z.number().int().positive(), style_id: identifier,
  purpose: z.enum(['BACKGROUND', 'CHARACTER', 'CHARACTER_VARIANT', 'EVENT']), visibility: z.enum(['PRIVATE', 'PUBLIC']), own: z.boolean(),
  quality_status: z.literal('ACCEPTED'), scene_rules: rules, content_path: z.string(),
  rendering_tags: z.object({ mode: z.string(), transparent: z.boolean() }) });
const pageSchema = z.object({ principal_id: z.string(), auth_epoch: z.number().int().nonnegative(), style_id: identifier,
  assets: z.array(entry).max(100), next_after: identifier.nullable() });

export function createFirebaseSceneMedia(principalId: string, styleId = 'experimental_photoreal_v1'): SceneMediaSource {
  const checkIdentity = () => { if (firebaseAuth().currentUser?.uid !== principalId) throw new ReviewError('UNAUTHORIZED'); };
  return {
    principalId, styleId,
    async load(signal) {
      checkIdentity();
      const controller = new AbortController();
      let timedOut = false;
      const abort = () => controller.abort();
      const timer = setTimeout(() => { timedOut = true; controller.abort(); }, 30_000);
      signal.addEventListener('abort', abort, { once: true });
      if (signal.aborted) abort();
      try {
        const assets: SceneAsset[] = [], cursors = new Set<string>();
        let after = '', authEpoch: number | null = null;
        for (let count = 0; count < 10; count++) {
          const query = new URLSearchParams({ style_id: styleId, limit: '100', ...(after ? { after } : {}) });
          const page = pageSchema.parse(await (await firebaseRequest('/api/assets/scene-catalog?' + query, 'GET', undefined, { signal: controller.signal })).json());
          checkIdentity();
          if (page.principal_id !== principalId || page.style_id !== styleId || authEpoch !== null && authEpoch !== page.auth_epoch) throw new ReviewError('SESSION_REVOKED');
          authEpoch = page.auth_epoch;
          for (const item of page.assets) {
            if (item.style_id !== styleId || item.content_path !== '/api/assets/' + item.asset_id + '/content' || item.visibility === 'PRIVATE' && !item.own) throw new ReviewError('INVALID_SCENE_CATALOG');
            const character = item.purpose.startsWith('CHARACTER');
            if (character && (!item.rendering_tags.transparent || item.scene_rules.characters.length !== 1)) throw new ReviewError('INVALID_SCENE_CATALOG');
            const metadata = item.scene_rules;
            assets.push({ assetId: item.asset_id, version: item.version, source: 'LOCAL', kind: character ? 'CHARACTER' : item.purpose === 'EVENT' ? 'FULL_CG' : 'BACKGROUND',
              url: item.content_path, alt: character ? '승인된 캐릭터 이미지' : item.purpose === 'EVENT' ? '승인된 이벤트 이미지' : '승인된 배경 이미지',
              styleId, lifecycle: 'ACTIVE', quality: 'APPROVED', visibility: item.visibility, ownerId: item.own ? principalId : null, reuseApproved: true,
              access: { allowed: true, principalId, authEpoch }, locationId: metadata.location_id, timeOfDay: metadata.time_of_day,
              eventId: metadata.event_id, endingId: metadata.ending_id, characters: metadata.characters.map(c => ({ characterId: c.character_id, appearanceId: c.appearance_id, emotion: c.emotion, outfitId: c.outfit_id, pose: c.pose })), isDefault: false });
          }
          if (!page.next_after) return { assets, scope: { principalId, authEpoch, styleId } };
          if (cursors.has(page.next_after)) throw new ReviewError('INVALID_SCENE_CATALOG');
          cursors.add(page.next_after); after = page.next_after;
        }
        throw new ReviewError('SCENE_CATALOG_LIMIT');
      } catch (error) { if (timedOut) throw new ReviewError('REQUEST_TIMEOUT'); throw error; }
      finally { clearTimeout(timer); signal.removeEventListener('abort', abort); }
    },
    async resolve(asset, signal) {
      checkIdentity();
      // Development fallbacks keep their own style/scope and their public URL.
      if (asset.url.startsWith('/media/')) return { src: asset.url, release: () => {} };
      if (asset.url !== '/api/assets/' + asset.assetId + '/content' || asset.access.principalId !== principalId) throw new ReviewError('INVALID_SCENE_CATALOG');
      const src = await firebaseImage(asset.url + '?expected_version=' + asset.version, signal);
      if (signal.aborted || firebaseAuth().currentUser?.uid !== principalId) { URL.revokeObjectURL(src); throw new ReviewError('REQUEST_CANCELLED'); }
      return { src, release: () => URL.revokeObjectURL(src) };
    },
  };
}
