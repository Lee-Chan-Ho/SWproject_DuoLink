import { z } from 'zod';

const assetSchema = z.object({ asset_id: z.string(), version: z.number().int().positive(), purpose: z.string(), width: z.number(), height: z.number(), mode: z.string(), transparent: z.number(), quality_status: z.string(), context_id: z.string().nullable() });
export type ReviewAsset = z.infer<typeof assetSchema>;
export type Decision = { review_id: string; asset_id: string; expected_asset_version: number; action: 'QUALITY'; decision: 'APPROVE' | 'REJECT'; reason: string; checks: Record<string, boolean> };
export type Regeneration = { request_id: string; asset_id: string; expected_asset_version: number; reason: string };
export type ReviewClient = Pick<ReviewApi, 'connect' | 'decide' | 'regenerate' | 'logout'> & {
  list: (signal?: AbortSignal) => Promise<ReviewAsset[]>;
  content: (asset: ReviewAsset, signal?: AbortSignal) => string | Promise<string>;
};
export class ReviewError extends Error {
  constructor(public code: string, public uncertain = false) { super(code); }
}
export class ReviewApi {
  private csrf = '';
  private async request(path: string, method = 'GET', body?: unknown): Promise<unknown> {
    let response: Response;
    try {
      response = await fetch('/api/reviewer/' + path, { method, credentials: 'same-origin', cache: 'no-store',
        headers: { ...(body ? { 'Content-Type': 'application/json' } : {}), ...(method !== 'GET' ? { 'X-Review-CSRF': this.csrf } : {}) },
        body: body ? JSON.stringify(body) : undefined });
    } catch { throw new ReviewError('CONNECTION_UNKNOWN', method !== 'GET'); }
    if (!response.ok) {
      const error = await response.json().catch(() => ({}));
      throw new ReviewError(error.code ?? 'REVIEW_REQUEST_FAILED', method !== 'GET' && response.status >= 500);
    }
    try { return await response.json(); }
    catch { throw new ReviewError('RESPONSE_UNKNOWN', method !== 'GET'); }
  }
  async connect(grant?: string) {
    const value = z.object({ csrf: z.string(), mode: z.literal('LOCAL_OPERATOR') }).parse(await this.request('session', grant ? 'POST' : 'GET', grant ? { grant } : undefined));
    this.csrf = value.csrf;
  }
  async list() { return z.array(assetSchema).parse(await this.request('pending')); }
  content(asset: ReviewAsset) { return '/api/reviewer/assets/' + encodeURIComponent(asset.asset_id) + '/content?v=' + asset.version; }
  async decide(body: Decision) { return z.object({ asset_version: z.number(), quality_status: z.string(), presentation: z.string() }).parse(await this.request('decisions', 'POST', body)); }
  async regenerate(body: Regeneration) { return z.object({ request_id: z.string(), status: z.literal('AWAITING_CONTEXT_COMMIT'), generation_started: z.literal(false) }).parse(await this.request('regeneration', 'POST', body)); }
  async logout() { await this.request('session', 'DELETE'); this.csrf = ''; }
}
