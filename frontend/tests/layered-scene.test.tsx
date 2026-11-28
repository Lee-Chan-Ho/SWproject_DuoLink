// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from 'vitest';
import { cleanup, render, screen } from '@testing-library/react';
import fixture from '../../contracts/fixtures/game-snapshot.json';
import { snapshotSchema } from '../src/types/game';
import { PresentationStore, type ElementPatch } from '../src/state/presentationStore';
import { GameStore } from '../src/state/gameStore';
import { MockGameApi } from '../src/services/game/mock';
import { BrowserSessionArchive } from '../src/services/game/sessionArchive';
import { SceneView } from '../src/components/scene/SceneView';
import { layerStyle } from '../src/components/scene/LayeredScene';
import { developmentSceneAssets as assets, developmentScope as scope } from '../src/services/media/sceneCatalog';
const snapshot = snapshotSchema.parse(fixture);
function patch(elementId: string, store: PresentationStore): ElementPatch {
  const current = store.getSnapshot()!;
  const element = current.elements.find(item => item.element_id === elementId)!;
  return { context_id: current.context_id, session_id: current.session_id, state_version: current.state_version,
    scene_id: current.scene_id, scene_revision: current.scene_revision, expected_head_revision: current.composition_revision,
    element_id: elementId, expected_element: element, element: { ...element, asset_id: 'replacement_' + elementId } };
}
afterEach(() => { cleanup(); localStorage.clear(); });
describe('presentation head and independent patches', () => {
  it('rebases concurrent different-element results without losing either update; rejects stale same-element work', () => {
    const store = new PresentationStore(); store.activate(snapshot);
    const background = patch('background', store), character = patch('character_main', store);
    expect(store.patch(background)?.composition_revision).toBe(2);
    expect(store.patch(character)?.composition_revision).toBe(3);
    expect(store.getSnapshot()!.elements.map(item => item.asset_id)).toContain('replacement_background');
    expect(store.patch({ ...background, element: { ...background.element!, asset_id: 'old_result' } })).toBeNull();
  });
  it('rejects old-context results, invalid patches and attempts to remove the only background', () => {
    const store = new PresentationStore(); store.activate(snapshot); const old = patch('character_main', store);
    expect(store.patch({ ...patch('background', store), element: null })).toBeNull();
    expect(store.patch({ ...old, element: { ...old.element!, scale: NaN } })).toBeNull();
    store.activate({ ...snapshot, context_id: 'next', state_version: 1,
      scene: { ...snapshot.scene, state_version: 1 }, composition: { ...snapshot.composition, context_id: 'next', state_version: 1 } });
    expect(store.patch(old)).toBeNull(); expect(store.activate(snapshot).context_id).toBe('next');
  });
  it('does not regress a same-context head and rejects conflicting data at the same revision', () => {
    const store = new PresentationStore(); store.activate(snapshot); store.patch(patch('background', store));
    expect(store.activate(snapshot).composition_revision).toBe(2);
    expect(() => store.activate({ ...snapshot, composition: { ...snapshot.composition, composition_revision: 2 } })).toThrow();
  });
  it('persists the patched composition without changing dialogue or a draft', async () => {
    const api = new MockGameApi(0, undefined, 'mock', new BrowserSessionArchive('mock', localStorage));
    const store = new GameStore(api); await store.start(); store.setDraft('진행 중인 입력');
    const previous = store.getSnapshot(); expect(store.applyPresentationPatch(patch('character_main', store.presentation))).toBe(true);
    expect(store.getSnapshot().messages).toBe(previous.messages); expect(store.getSnapshot().draft).toBe('진행 중인 입력');
    const restored = new GameStore(new MockGameApi(0, undefined, 'mock', new BrowserSessionArchive('mock', localStorage)));
    await restored.resume(); expect(restored.getSnapshot().snapshot!.composition).toEqual(store.getSnapshot().snapshot!.composition);
  });
});
describe('logical layer presentation', () => {
  it('orders foreground above two independent characters and removes absent effects on the next composition', async () => {
    const extra = { ...snapshot.composition.elements[1], element_id: 'character_side', asset_id: 'side', z_index: 150, x: 0.2 };
    const foreground = { ...extra, element_id: 'desk', asset_id: 'desk', layer: 'FOREGROUND' as const, z_index: 400 };
    const nextScene = { ...snapshot.scene, characters: [...snapshot.scene.characters, { ...snapshot.scene.characters[0], character_id: 'character_side' }] };
    const side = { ...assets[1], assetId: 'side', alt: '두 번째 인물', characters: [{ ...assets[1].characters[0], characterId: 'character_side' }] };
    const desk = { ...assets[0], assetId: 'desk', kind: 'FOREGROUND' as const, alt: '전경 책상' };
    const props = { scene: nextScene, composition: { ...snapshot.composition, elements: [...snapshot.composition.elements, foreground, extra] }, assets: [...assets,side,desk], scope, loadImage: vi.fn().mockResolvedValue(undefined) };
    const view = render(<SceneView {...props} />); await screen.findByAltText('전경 책상'); await screen.findByAltText('두 번째 인물');
    const nodes = [...view.container.querySelectorAll<HTMLElement>('[data-layer-id]')];
    expect(nodes.map(node => node.dataset.layerId)).toEqual(['background','character_side','character_main','desk']);
    expect(nodes.at(-1)!.style.zIndex).toBe('400');
    view.rerender(<SceneView {...props} composition={{ ...props.composition, composition_revision: 2, elements: props.composition.elements.filter(item => item.layer !== 'FOREGROUND') }} />);
    expect(screen.queryByAltText('전경 책상')).toBeNull(); expect(screen.getByAltText('두 번째 인물')).toBeTruthy();
  });
  it('uses logical height, anchors and arbitrary z-order without making images interactive', () => {
    expect(layerStyle(snapshot.composition.elements[1])).toMatchObject({ left: 960, top: 1080, height: 900, zIndex: 200,
      transform: 'translate(-50%, -100%)', pointerEvents: 'none' });
  });
  it('loads visible layers independently and removes sprites on FULL_CG then restores layers', async () => {
    const load = vi.fn().mockResolvedValue(undefined);
    const props = { scene: snapshot.scene, composition: snapshot.composition, assets, scope, loadImage: load };
    const view = render(<SceneView {...props} />);
    await screen.findByAltText(assets[1].alt); expect(screen.getAllByRole('img')).toHaveLength(2);
    const full = { ...snapshot.composition, render_mode: 'FULL_CG' as const, elements: [], full_cg_asset_id: 'cg', composition_revision: 2 };
    const cg = { ...assets[0], assetId: 'cg', kind: 'FULL_CG' as const, isDefault: true, alt: '완성 CG' };
    view.rerender(<SceneView {...props} composition={full} assets={[...assets,cg]} />);
    await screen.findByAltText('완성 CG'); expect(screen.queryByAltText(assets[1].alt)).toBeNull();
    view.rerender(<SceneView {...props} />); await screen.findByAltText(assets[1].alt);
    expect(screen.queryByAltText('완성 CG')).toBeNull();
  });
  it('does not load hidden layers and does not reload a character when only background intent changes', async () => {
    const load = vi.fn().mockResolvedValue(undefined);
    const props = { scene: snapshot.scene, composition: snapshot.composition, assets, scope, loadImage: load };
    const view = render(<SceneView {...props} />); await screen.findByAltText(assets[1].alt);
    const next = { ...snapshot.composition, composition_revision: 2, elements: snapshot.composition.elements.map(item =>
      item.layer === 'BACKGROUND' ? { ...item, asset_id: 'absent' } : item) };
    view.rerender(<SceneView {...props} composition={next} />);
    expect(load.mock.calls.filter(call => call[0] === assets[1].url)).toHaveLength(1);
    view.rerender(<SceneView {...props} composition={{ ...next, elements: next.elements.map(item => ({ ...item, visible: item.layer === 'BACKGROUND' })) }} />);
    expect(screen.queryByAltText(assets[1].alt)).toBeNull();
  });
});
