// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import fixture from '../../contracts/fixtures/game-snapshot.json';
import { snapshotSchema } from '../src/types/game';
import { selectSceneAssets, type SceneAsset } from '../src/services/media/assetSelector';
import { currentDevelopmentSetting, developmentScope as scope, developmentSceneAssets } from '../src/services/media/sceneCatalog';
import { SceneView } from '../src/components/scene/SceneView';
import { GamePage } from '../src/pages/GamePage';
import { GameStore } from '../src/state/gameStore';
import { MockGameApi } from '../src/services/game/mock';

afterEach(() => { cleanup(); vi.restoreAllMocks(); });
const snapshot = snapshotSchema.parse(fixture);
const { scene, composition } = snapshot;
const asset = (overrides: Partial<SceneAsset> = {}): SceneAsset => ({ ...structuredClone(developmentSceneAssets[0]), ...overrides });
const ids = (assets: SceneAsset[]) => selectSceneAssets(scene, composition, assets, scope).map(item => item.assetId);

describe('scene asset eligibility and order', () => {
  it('starts at school and keeps the prepared office background out of school scenes', () => {
    expect(currentDevelopmentSetting).toBe('school');
    expect(selectSceneAssets(scene, composition, developmentSceneAssets, scope).map(item => item.assetId)).toEqual(['fixture_background']);
    const office = { ...scene, location_id: 'office_open_plan' };
    expect(selectSceneAssets(office, composition, developmentSceneAssets, scope).map(item => item.assetId)).toEqual(['fixture_office_background']);
  });
  it('selects an eligible designated asset before local and cloud candidates, regardless of input order', () => {
    expect(ids([asset({ assetId: 'cloud', source: 'CLOUD' }), asset({ assetId: 'local' }), asset({ source: 'CLOUD' })]))
      .toEqual(['fixture_background', 'local', 'cloud']);
  });
  it('rejects inappropriate designated candidates before falling back to local then cloud', () => {
    expect(ids([asset({ quality: 'REVIEW_PENDING' }), asset({ assetId: 'cloud', source: 'CLOUD' }), asset({ assetId: 'local' })]))
      .toEqual(['local', 'cloud']);
  });
  it('does not reuse a different event, ending, place, time or style even when marked default', () => {
    for (const override of [{ eventId: 'other_event' }, { endingId: 'other_ending' }, { locationId: 'other_place' },
      { timeOfDay: 'night' }, { styleId: 'other_style' }]) expect(ids([asset({ ...override, isDefault: true })])).toEqual([]);
  });
  it('rejects denied, stale-scope, unapproved public, private other-owner, deleted and blocked assets', () => {
    const denied: Partial<SceneAsset>[] = [
      { access: { allowed: false, principalId: null, authEpoch: 0 } },
      { access: { allowed: true, principalId: null, authEpoch: 1 } },
      { reuseApproved: false }, { visibility: 'PRIVATE', ownerId: 'someone' }, { lifecycle: 'DELETED' },
      { lifecycle: 'BLOCKED' }, { quality: 'REJECTED' },
    ];
    for (const override of denied) expect(ids([asset(override)])).toEqual([]);
    const privateScope = { ...scope, principalId: 'me' };
    const privateAsset = asset({ visibility: 'PRIVATE', ownerId: 'me', reuseApproved: false, url: '/api/assets/owned/content',
      access: { allowed: true, principalId: 'me', authEpoch: 0 } });
    expect(selectSceneAssets(scene, composition, [privateAsset], privateScope)).toHaveLength(1);
    expect(selectSceneAssets(scene, composition, [privateAsset], { ...privateScope, principalId: 'other' })).toHaveLength(0);
  });
  it('enforces FULL_CG cast/appearance and ranks current-event CG before generic in the same source', () => {
    const full = { ...composition, render_mode: 'FULL_CG' as const, full_cg_asset_id: 'absent', elements: [] };
    const current = { ...scene, event_id: 'meeting' };
    const person = { characterId: 'character_main', appearanceId: 'appearance_fixture', emotion: 'calm', outfitId: 'outfit_fixture', pose: 'standing' };
    const base = asset({ kind: 'FULL_CG', assetId: 'generic', characters: [person] });
    const candidates = [base, { ...base, assetId: 'event', eventId: 'meeting' },
      { ...base, assetId: 'wrong_appearance', characters: [{ ...person, appearanceId: 'different' }] },
      { ...base, assetId: 'wrong_emotion', characters: [{ ...person, emotion: 'angry' }] },
      { ...base, assetId: 'wrong_cast', characters: [{ ...person, characterId: 'someone_else' }] }];
    expect(selectSceneAssets(current, full, candidates, scope).map(item => item.assetId)).toEqual(['event', 'generic']);
    expect(selectSceneAssets(current, full, [{ ...base, characters: [] }], scope)).toHaveLength(0);
  });
  it('rejects unsafe paths and mixed semantic/composition revisions', () => {
    for (const url of ['https://foreign.test/image.png', '//foreign/image.png', '/media/../secret', '/media/a.png?token=secret', '/media/%2e%2e/x'])
      expect(ids([asset({ url })])).toEqual([]);
    expect(selectSceneAssets(scene, { ...composition, scene_revision: 99 }, [asset()], scope)).toEqual([]);
  });
});

describe('scene image presentation', () => {
  it('switches from background to FULL_CG without leaving the earlier image behind', async () => {
    const load = vi.fn().mockResolvedValue(undefined);
    const props = { scene, composition, assets: [asset()], scope, loadImage: load };
    const view = render(<SceneView {...props} />); await screen.findByAltText(asset().alt);
    const full = { ...composition, render_mode: 'FULL_CG' as const, full_cg_asset_id: 'event', elements: [], composition_revision: 2 };
    const cg = asset({ assetId: 'event', kind: 'FULL_CG', eventId: 'meeting', url: '/media/event.png', alt: '만남 CG',
      characters: [{ characterId: 'character_main', appearanceId: 'appearance_fixture', emotion: null, outfitId: null, pose: null }] });
    view.rerender(<SceneView {...props} scene={{ ...scene, event_id: 'meeting' }} composition={full} assets={[asset(), cg]} />);
    await screen.findByAltText('만남 CG');
    expect(screen.getAllByRole('img')).toHaveLength(1);
    expect(screen.queryByAltText(asset().alt)).toBeNull();
  });
  it('falls back to a compatible candidate when designated decode fails', async () => {
    const load = vi.fn().mockRejectedValueOnce(new Error('decode failed')).mockResolvedValue(undefined);
    render(<SceneView scene={scene} composition={composition} assets={[asset(), asset({ assetId: 'backup', url: '/media/backup.png', alt: '대체 배경' })]} scope={scope} loadImage={load} />);
    expect(await screen.findByAltText('대체 배경')).toBeTruthy();
    expect(screen.getByRole('status').textContent).toContain('대체 장면');
    expect(load).toHaveBeenCalledTimes(2);
  });
  it('shows a neutral fallback, generation wait and retry without modifying game state', async () => {
    const load = vi.fn().mockRejectedValue(new Error('missing'));
    render(<SceneView scene={scene} composition={{ ...composition, pending_job_ids: ['job1'] }} assets={[asset()]} scope={scope} loadImage={load} />);
    await screen.findByRole('button', { name: '장면 다시 불러오기' });
    expect(screen.getByRole('status').textContent).toContain('등록된 작업');
    expect(screen.getByRole('img').getAttribute('aria-label')).toContain('기본 장면');
    load.mockResolvedValue(undefined);
    fireEvent.click(screen.getByRole('button', { name: '장면 다시 불러오기' }));
    await screen.findByAltText(asset().alt);
  });
  it('rejects late decoded images after a context/revision change and clears the old image immediately', async () => {
    let resolveOld!: () => void;
    const load = vi.fn().mockImplementationOnce(() => new Promise<void>(resolve => { resolveOld = resolve; }))
      .mockResolvedValue(undefined);
    const props = { scene, composition, assets: [asset()], scope, loadImage: load };
    const view = render(<SceneView {...props} />);
    const nextScene = { ...scene, scene_revision: 2, location_id: 'library' };
    const nextComposition = { ...composition, context_id: 'next', scene_revision: 2, composition_revision: 2 };
    view.rerender(<SceneView {...props} scene={nextScene} composition={nextComposition} assets={[asset({ locationId: 'library', url: '/media/library.png', alt: '도서관' })]} />);
    expect(screen.queryByAltText(asset().alt)).toBeNull();
    await screen.findByAltText('도서관'); resolveOld();
    await waitFor(() => expect(screen.queryByAltText(asset().alt)).toBeNull());
    expect(screen.getByAltText('도서관')).toBeTruthy();
  });
  it('removes a previously visible image when authorization scope changes', async () => {
    const load = vi.fn().mockResolvedValue(undefined);
    const props = { scene, composition, assets: [asset()], scope, loadImage: load };
    const view = render(<SceneView {...props} />); await screen.findByAltText(asset().alt);
    view.rerender(<SceneView {...props} scope={{ ...scope, authEpoch: 1 }} />);
    expect(screen.queryByAltText(asset().alt)).toBeNull();
    await screen.findByRole('button', { name: '장면 다시 불러오기' });
    expect(load).toHaveBeenCalledTimes(1);
  });
  it('keeps dialogue and the draft usable when every scene image is unavailable', async () => {
    const store = new GameStore(new MockGameApi()); await store.start(); store.setDraft('계속할 대사');
    const before = store.getSnapshot();
    render(<GamePage store={store} mode="http" />);
    await screen.findByRole('button', { name: '장면 다시 불러오기' });
    expect((screen.getByLabelText('당신의 대사') as HTMLTextAreaElement).value).toBe('계속할 대사');
    expect(screen.getByRole('button', { name: /대사 보내기/ }).hasAttribute('disabled')).toBe(false);
    expect(store.getSnapshot()).toBe(before);
  });
});
