import type { AssetScope, SceneAsset } from './assetSelector';

export type SceneCatalog = { assets: readonly SceneAsset[]; scope: AssetScope };
export type SceneFallback = SceneCatalog;
export type PreparedSceneImage = { src: string; release: () => void };
export type SceneImageResolver = (asset: SceneAsset, signal: AbortSignal) => Promise<PreparedSceneImage>;
export interface SceneMediaSource {
  principalId: string;
  styleId: string;
  load: (signal: AbortSignal) => Promise<SceneCatalog>;
  resolve: SceneImageResolver;
}
