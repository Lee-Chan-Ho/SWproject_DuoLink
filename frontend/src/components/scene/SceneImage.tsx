import { useEffect, useState } from 'react';
import { createPortal } from 'react-dom';
import type { CompositionElement, SceneComposition, SemanticScene } from '../../types/scene';
import { sceneDisplayKey, selectSceneAssets, type AssetScope, type SceneAsset } from '../../services/media/assetSelector';
import { loadSceneImage } from '../../services/media/imageLoader';
import type { SceneImageResolver, SceneFallback } from '../../services/media/sceneMedia';

type Loader = typeof loadSceneImage;
type Presentation = { key: string; asset: SceneAsset | null; src?: string; phase: 'loading' | 'ready' | 'fallback'; replaced: boolean };
export function SceneImage({ scene, composition, assets, scope, target, statusHost, loadImage = loadSceneImage, resolveImage, fallbackCatalog }: {
  scene: SemanticScene; composition: SceneComposition; assets: readonly SceneAsset[]; scope: AssetScope; target?: CompositionElement; statusHost?: HTMLElement | null; loadImage?: Loader; resolveImage?: SceneImageResolver; fallbackCatalog?: SceneFallback;
}) {
  // Only this element's intent participates: independent patches must not restart every layer.
  const candidates = [...selectSceneAssets(scene, composition, assets, scope, target),
    ...(fallbackCatalog ? selectSceneAssets(scene, composition, fallbackCatalog.assets, fallbackCatalog.scope, target) : [])];
  const key = sceneDisplayKey(scene, target ? { ...composition, elements: [target], composition_revision: 0, pending_job_ids: [] } : composition, scope) + JSON.stringify(candidates);
  const [presentation, setPresentation] = useState<Presentation | null>(null);
  const [retry, setRetry] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    let release: (() => void) | undefined;
    setPresentation({ key, asset: null, phase: 'loading', replaced: false });
    void (async () => {
      for (const [index, asset] of candidates.entries()) {
        let prepared: Awaited<ReturnType<SceneImageResolver>> | undefined;
        try {
          prepared = resolveImage ? await resolveImage(asset, controller.signal) : { src: asset.url, release: () => {} };
          if (controller.signal.aborted) { prepared.release(); return; }
          await loadImage(prepared.src, controller.signal);
          if (controller.signal.aborted) { prepared.release(); return; }
          release = prepared.release;
          setPresentation({ key, asset, src: prepared.src, phase: 'ready', replaced: index > 0 || asset.isDefault });
          return;
        } catch { prepared?.release(); if (controller.signal.aborted) return; }
      }
      if (!controller.signal.aborted) setPresentation({ key, asset: null, phase: 'fallback', replaced: true });
    })();
    return () => { controller.abort(); release?.(); };
    // key contains the complete semantic context, revision, access scope and catalog.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, retry, loadImage, resolveImage]);
  const current = presentation?.key === key ? presentation : null;
  const asset = current?.asset;
  const pending = composition.pending_job_ids.length > 0;
  const background = !target || target.layer === 'BACKGROUND';
  const status = !background && current?.phase === 'ready' ? null : <div className={background ? 'scene-media-status' : 'layer-media-status'} role={background ? 'status' : undefined} aria-live="polite">
      {!current || current.phase === 'loading' ? '장면 이미지를 불러오고 있어요. 대화는 계속할 수 있습니다.'
        : current.phase === 'fallback' ? background ? '장면 이미지를 표시하지 못해 기본 장면을 사용합니다. 대화는 계속할 수 있습니다.' : '일부 이미지를 표시하지 못했어요. 대화는 계속할 수 있습니다.'
        : current.replaced ? '사용 가능한 대체 장면을 표시하고 있습니다.'
        : scope.styleId === 'development-concept' ? '개발용 배경 시안' : '장면 이미지'}
      {background && pending && <span>새 장면 이미지 준비 중 · 등록된 작업의 완료를 기다리고 있습니다.</span>}
      {current?.phase === 'fallback' && <button className="secondary-button" onClick={() => setRetry(value => value + 1)}>{background ? '장면 다시 불러오기' : '레이어 다시 불러오기'}</button>}
    </div>;
  return <div className={background ? 'scene-visual' : 'element-visual'} data-element-id={target?.element_id} data-render-mode={composition.render_mode}>
    {asset ? <img className="scene-image" src={current?.src ?? asset.url} alt={asset.alt}
      onError={() => setPresentation({ key, asset: null, phase: 'fallback', replaced: true })} />
      : background ? <div className="scene-neutral" role="img" aria-label="이미지 대신 표시하는 기본 장면" /> : null}
    {statusHost ? createPortal(status, statusHost) : target ? null : status}
  </div>;
}
