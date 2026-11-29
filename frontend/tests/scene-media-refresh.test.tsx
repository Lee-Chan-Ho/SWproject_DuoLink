// @vitest-environment jsdom
import { afterEach, expect, it, vi } from 'vitest';
import { act, cleanup, renderHook, waitFor } from '@testing-library/react';
import fixture from '../../contracts/fixtures/game-snapshot.json';
import { snapshotSchema } from '../src/types/game';
import { useSceneMedia } from '../src/services/media/useSceneMedia';
import type { SceneCatalog, SceneMediaSource } from '../src/services/media/sceneMedia';
const snapshot = snapshotSchema.parse(fixture);
const catalog = (styleId: string): SceneCatalog => ({ assets: [], scope: { principalId: 'owner', authEpoch: 0, styleId } });
const source = (load: SceneMediaSource['load']): SceneMediaSource => ({ principalId: 'owner', styleId: 'style', load, resolve: vi.fn() });
afterEach(() => { cleanup(); vi.restoreAllMocks(); vi.useRealTimers(); });

it('aborts an old context and never replaces the newer catalog with its late result', async () => {
  let finish!: (value: SceneCatalog) => void;
  const load = vi.fn<SceneMediaSource['load']>().mockImplementationOnce(() => new Promise(resolve => { finish = resolve; })).mockResolvedValue(catalog('new'));
  const media = source(load), refresh = vi.fn(async () => {});
  const view = renderHook(({ value }) => useSceneMedia(media, value, refresh), { initialProps: { value: snapshot } });
  await waitFor(() => expect(load).toHaveBeenCalledOnce());
  view.rerender({ value: { ...snapshot, context_id: 'new_context', state_version: 1 } });
  await waitFor(() => expect(view.result.current.catalog?.scope.styleId).toBe('new'));
  await act(async () => finish(catalog('old')));
  expect(view.result.current.catalog?.scope.styleId).toBe('new');
  expect(load.mock.calls[0]![0].aborted).toBe(true); expect(refresh).toHaveBeenCalledTimes(2);
});

it('does not overlap catalog pulls and pauses hidden views until visible again', async () => {
  vi.useFakeTimers();
  const visible = vi.spyOn(document, 'visibilityState', 'get').mockReturnValue('visible');
  let finish!: (value: SceneCatalog) => void;
  const load = vi.fn<SceneMediaSource['load']>().mockImplementationOnce(() => new Promise(resolve => { finish = resolve; })).mockResolvedValue(catalog('new'));
  const media = source(load), view = renderHook(() => useSceneMedia(media, snapshot));
  await act(async () => vi.advanceTimersByTimeAsync(45_000)); expect(load).toHaveBeenCalledOnce();
  act(() => { visible.mockReturnValue('hidden'); document.dispatchEvent(new Event('visibilitychange')); });
  expect(load.mock.calls[0]![0].aborted).toBe(true);
  await act(async () => finish(catalog('old')));
  await act(async () => vi.advanceTimersByTimeAsync(45_000)); expect(load).toHaveBeenCalledOnce();
  await act(async () => { visible.mockReturnValue('visible'); document.dispatchEvent(new Event('visibilitychange')); });
  expect(load).toHaveBeenCalledTimes(2); expect(view.result.current.catalog?.scope.styleId).toBe('new');
  view.unmount(); expect(load.mock.calls[1]![0].aborted).toBe(true);
});
