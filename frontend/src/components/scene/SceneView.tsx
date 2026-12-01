import type { SceneComposition, SemanticScene } from '../../types/scene';
import type { AssetScope, SceneAsset } from '../../services/media/assetSelector';
import type { loadSceneImage } from '../../services/media/imageLoader';
import { LayeredScene } from './LayeredScene';
import { SceneImage } from './SceneImage';
import type { SceneImageResolver, SceneFallback } from '../../services/media/sceneMedia';

export function SceneView(props: {
  scene: SemanticScene; composition: SceneComposition; assets: readonly SceneAsset[]; scope: AssetScope; loadImage?: typeof loadSceneImage; resolveImage?: SceneImageResolver; fallbackCatalog?: SceneFallback;
}) {
  return props.composition.render_mode === 'FULL_CG'
    ? <SceneImage {...props} /> : <LayeredScene {...props} />;
}
