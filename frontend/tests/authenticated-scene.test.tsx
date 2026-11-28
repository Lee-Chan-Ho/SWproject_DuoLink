// @vitest-environment jsdom
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { act, cleanup, render, screen, waitFor } from '@testing-library/react';
import fixture from '../../contracts/fixtures/game-snapshot.json';
import { snapshotSchema } from '../src/types/game';
import { firebaseImage, firebaseRequest } from '../src/services/firebaseAuth';
import { createFirebaseSceneMedia } from '../src/services/media/firebaseSceneMedia';
import { SceneImage } from '../src/components/scene/SceneImage';
import { developmentSceneAssets, developmentScope } from '../src/services/media/sceneCatalog';
const identity = vi.hoisted(() => ({ uid: 'owner' }));
vi.mock('../src/services/firebaseAuth', () => ({ firebaseAuth: () => ({ currentUser: identity }), firebaseRequest: vi.fn(), firebaseImage: vi.fn() }));
const request = vi.mocked(firebaseRequest), image = vi.mocked(firebaseImage), snapshot = snapshotSchema.parse(fixture);
const rules = { location_id: snapshot.scene.location_id, time_of_day: snapshot.scene.time_of_day, characters: [], event_id: null, ending_id: null };
const entry = (id: string) => ({ asset_id: id, version: 2, style_id: 'experimental_photoreal_v1', purpose: 'BACKGROUND', visibility: 'PRIVATE', own: true,
  quality_status: 'ACCEPTED', scene_rules: rules, content_path: '/api/assets/' + id + '/content', rendering_tags: { mode: 'RGB', transparent: false } });
const page = (assets: ReturnType<typeof entry>[], overrides = {}) => ({ assets, next_after: null, principal_id: 'owner', auth_epoch: 3, style_id: 'experimental_photoreal_v1', ...overrides });
const response = (value: unknown) => new Response(JSON.stringify(value));
beforeEach(() => { vi.resetAllMocks(); identity.uid = 'owner'; vi.stubGlobal('URL', { revokeObjectURL: vi.fn() }); });
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

it('loads all bounded pages with the server scope and pins original downloads to the catalog version', async () => {
  request.mockResolvedValueOnce(response(page([entry('first')], { next_after: 'first' }))).mockResolvedValueOnce(response(page([entry('second')])));
  image.mockResolvedValue('blob:verified');
  const source = createFirebaseSceneMedia('owner'), controller = new AbortController(), catalog = await source.load(controller.signal);
  expect(catalog.assets.map(item => item.assetId)).toEqual(['first', 'second']);
  expect(catalog.scope).toEqual({ principalId: 'owner', authEpoch: 3, styleId: 'experimental_photoreal_v1' });
  expect(request.mock.calls[1]![0]).toContain('after=first');
  const loaded = await source.resolve(catalog.assets[0]!, controller.signal);
  expect(image).toHaveBeenCalledWith('/api/assets/first/content?expected_version=2', controller.signal);
  loaded.release(); expect(URL.revokeObjectURL).toHaveBeenCalledWith('blob:verified');
});

it.each(['other_identity', 'epoch_change', 'private_other', 'repeated_cursor'])('rejects unsafe catalog state: %s', async kind => {
  const first = page([entry('first')], kind === 'other_identity' ? { principal_id: 'other' } : kind === 'epoch_change' || kind === 'repeated_cursor' ? { next_after: 'first' } : {});
  if (kind === 'private_other') first.assets[0]!.own = false;
  request.mockResolvedValueOnce(response(first)).mockResolvedValueOnce(response(page([], kind === 'epoch_change' ? { auth_epoch: 4 } : { next_after: 'first' })));
  await expect(createFirebaseSceneMedia('owner').load(new AbortController().signal)).rejects.toBeTruthy();
});

it('revokes an original arriving after the current account changed', async () => {
  request.mockResolvedValue(response(page([entry('first')])));
  const source = createFirebaseSceneMedia('owner'), controller = new AbortController(), catalog = await source.load(controller.signal);
  image.mockImplementation(async () => { identity.uid = 'other'; return 'blob:old-account'; });
  await expect(source.resolve(catalog.assets[0]!, controller.signal)).rejects.toMatchObject({ code: 'REQUEST_CANCELLED' });
  expect(URL.revokeObjectURL).toHaveBeenCalledWith('blob:old-account');
});

it('renders the authenticated blob and frees it when leaving the scene', async () => {
  request.mockResolvedValue(response(page([entry('first')]))); image.mockResolvedValue('blob:verified');
  const source = createFirebaseSceneMedia('owner'), catalog = await source.load(new AbortController().signal);
  const view = render(<SceneImage scene={snapshot.scene} composition={snapshot.composition} assets={catalog.assets} scope={catalog.scope} resolveImage={source.resolve} loadImage={async () => {}} />);
  expect((await screen.findByAltText('승인된 배경 이미지')).getAttribute('src')).toBe('blob:verified');
  view.unmount(); expect(URL.revokeObjectURL).toHaveBeenCalledWith('blob:verified');
});

it('uses the explicit development fallback after a denied original without changing its style or requesting it with a bearer', async () => {
  request.mockResolvedValue(response(page([entry('first')]))); image.mockRejectedValue(new Error('denied'));
  const source = createFirebaseSceneMedia('owner'), catalog = await source.load(new AbortController().signal);
  render(<SceneImage scene={snapshot.scene} composition={snapshot.composition} assets={catalog.assets} scope={catalog.scope} resolveImage={source.resolve}
    fallbackCatalog={{ assets: developmentSceneAssets, scope: developmentScope }} loadImage={async () => {}} />);
  await waitFor(() => expect(screen.getByRole('img').getAttribute('src')).toContain('/media/backgrounds/school-'));
  expect(image).toHaveBeenCalledOnce(); expect(developmentSceneAssets[0]!.styleId).toBe('development-concept');
});

it('disposes a late decoded image instead of displaying it in a newer scene', async () => {
  request.mockResolvedValue(response(page([entry('first')])));
  const source = createFirebaseSceneMedia('owner'), catalog = await source.load(new AbortController().signal);
  let finish!: () => void;
  const release = vi.fn(), resolver = vi.fn(async () => ({ src: 'blob:old-scene', release }));
  const loader = vi.fn(() => new Promise<void>(resolve => { finish = resolve; }));
  const view = render(<SceneImage scene={snapshot.scene} composition={snapshot.composition} assets={catalog.assets} scope={catalog.scope} resolveImage={resolver} loadImage={loader} />);
  await waitFor(() => expect(loader).toHaveBeenCalledOnce());
  view.rerender(<SceneImage scene={{ ...snapshot.scene, location_id: 'other_location' }} composition={snapshot.composition} assets={catalog.assets} scope={catalog.scope} resolveImage={resolver} loadImage={loader} />);
  await act(async () => finish());
  expect(screen.queryByAltText('승인된 배경 이미지')).toBeNull(); expect(release).toHaveBeenCalledOnce();
});
