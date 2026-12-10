import { z } from 'zod';
import { firebaseRequest, firebaseImage } from './firebaseAuth';

const owner = z.object({ asset_version: z.number().int(), quality_status: z.string(), visibility: z.string(),
  share_approved: z.boolean(), reuse_scope: z.string(), sync_status: z.string(), label: z.string(),
  generation: z.object({ workflow_id: z.string(), workflow_version: z.string(), parameters: z.record(z.string(), z.unknown()), template_sha256: z.string() }).nullable(),
  imported_generation: z.object({ run_id: z.string(), workflow_sha256: z.string(), image_sha256: z.string(), model_hashes: z.record(z.string(),z.string()), parameters: z.record(z.string(),z.unknown()) }).nullable().optional() });
const asset = z.object({ asset_id: z.string(), purpose: z.string(), width: z.number(), height: z.number(), style_id: z.string(),
  content_path: z.string().nullable().optional(), owner: owner.optional(), version: z.number().optional(), quality_status: z.string().optional(),
  lifecycle: z.string().optional(), visibility: z.string().optional(), owner_status: z.string().optional(), context_id: z.string().nullable().optional() });
const page = z.object({ assets: z.array(asset), next_after: z.string().nullable() });
const auditPage = z.object({ events: z.array(z.object({ access_id: z.number(), asset_id: z.string(), asset_version: z.number(), actor_id: z.string(), created_at: z.number() })), next_after: z.number().nullable() });
export type FirebaseAsset = z.infer<typeof asset>;
export type FirebaseAudit = z.infer<typeof auditPage>;
export type CatalogFilter = { query: string; purpose: string; quality: string; lifecycle: string };
export const emptyFilter: CatalogFilter = { query: '', purpose: '', quality: '', lifecycle: '' };
export async function loadCatalog(administrator: boolean, after: string, filter: CatalogFilter, signal?: AbortSignal) {
  const parameters = new URLSearchParams({ limit: '30' });
  if (after) parameters.set('after', after);
  if (administrator) for (const [key, value] of Object.entries(filter)) if (value) parameters.set(key, value);
  return page.parse(await (await firebaseRequest((administrator ? '/api/admin/media/assets' : '/api/assets') + '?' + parameters, 'GET', undefined, { signal })).json());
}
export async function loadAudit(after = 0, signal?: AbortSignal) {
  return auditPage.parse(await (await firebaseRequest('/api/admin/media/audit?limit=30&after=' + after, 'GET', undefined, { signal })).json());
}
export async function loadAssetImage(administrator: boolean, id: string, signal?: AbortSignal) {
  return firebaseImage((administrator ? '/api/admin/media/assets/' : '/api/assets/') + encodeURIComponent(id) + '/content', signal);
}
