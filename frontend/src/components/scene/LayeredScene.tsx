import { useLayoutEffect, useRef, useState, type CSSProperties } from 'react';
import type { CompositionElement, SceneComposition, SemanticScene } from '../../types/scene';
import type { AssetScope, SceneAsset } from '../../services/media/assetSelector';
import type { loadSceneImage } from '../../services/media/imageLoader';
import { SceneImage } from './SceneImage';
import type { SceneImageResolver, SceneFallback } from '../../services/media/sceneMedia';

export function layerStyle(element: CompositionElement): CSSProperties {
  return { position: 'absolute', left: element.x * 1920, top: element.y * 1080,
    height: element.reference_height * element.scale, width: element.layer === 'BACKGROUND' ? 1920 * element.scale : 'max-content',
    transform: element.anchor === 'bottom_center' ? 'translate(-50%, -100%)' : 'translate(-50%, -50%)',
    zIndex: element.z_index, pointerEvents: 'none' };
}

export function LayeredScene(props: { scene: SemanticScene; composition: SceneComposition; assets: readonly SceneAsset[]; scope: AssetScope; loadImage?: typeof loadSceneImage; resolveImage?: SceneImageResolver; fallbackCatalog?: SceneFallback }) {
  const viewport = useRef<HTMLDivElement>(null);
  const [scale, setScale] = useState(1);
  const [statusHost, setStatusHost] = useState<HTMLDivElement | null>(null);
  useLayoutEffect(() => {
    const element = viewport.current;
    if (!element) return;
    const measure = () => { const rect = element.getBoundingClientRect(); if (rect.width && rect.height) setScale(Math.min(rect.width / 1920, rect.height / 1080)); };
    measure();
    const observer = typeof ResizeObserver === 'undefined' ? null : new ResizeObserver(measure);
    observer?.observe(element); window.addEventListener('resize', measure);
    return () => { observer?.disconnect(); window.removeEventListener('resize', measure); };
  }, []);
  const elements = props.composition.elements.filter(item => item.visible)
    .toSorted((a, b) => a.z_index - b.z_index || a.element_id.localeCompare(b.element_id));
  return <div className="layered-viewport" ref={viewport} data-render-mode="LAYERED">
    <div className="layered-canvas" data-logical-size="1920x1080" style={{ transform: `translate(-50%, -50%) scale(${scale})` }}>
      {elements.map(element => <div className={'scene-layer layer-' + element.layer.toLowerCase()} data-layer-id={element.element_id}
        key={element.element_id} style={layerStyle(element)}>
        <SceneImage {...props} target={element} statusHost={statusHost} />
      </div>)}
      <div className="dialogue-safe-area" aria-hidden="true" />
    </div>
    <div className="layer-status-host" ref={setStatusHost} />
  </div>;
}
