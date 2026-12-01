import { useEffect, useRef, useState } from 'react';
import type { GameSnapshot } from '../../types/game';
import type { SceneCatalog, SceneMediaSource } from './sceneMedia';

type State = { key: string; catalog: SceneCatalog | null; error: string; loading: boolean };
export function useSceneMedia(source: SceneMediaSource | undefined, snapshot: GameSnapshot | null, refreshPresentation?: () => Promise<void>) {
  const key = snapshot ? JSON.stringify([snapshot.session_id, snapshot.context_id, snapshot.state_version, snapshot.scene.scene_id, snapshot.scene.scene_revision]) : '';
  const [state, setState] = useState<State>({ key: '', catalog: null, error: '', loading: false });
  const refresh = useRef<() => void>(() => {});
  useEffect(() => {
    if (!source || !key) { refresh.current = () => {}; return; }
    let alive = true, running = false;
    const visible = () => document.visibilityState !== 'hidden';
    let controller: AbortController | undefined, timer: ReturnType<typeof setTimeout> | undefined;
    const pull = async () => {
      if (!alive || running || !visible()) return;
      running = true; controller = new AbortController();
      const signal = controller.signal;
      setState(current => ({ ...current, key, catalog: current.key === key ? current.catalog : null, error: '', loading: true }));
      try {
        if (refreshPresentation) await refreshPresentation();
        if (!alive || signal.aborted) return;
        const catalog = await source.load(signal);
        if (alive && !signal.aborted) setState({ key, catalog, error: '', loading: false });
      } catch {
        if (alive && !signal.aborted) setState({ key, catalog: null, error: '장면 이미지 정보를 확인하지 못해 기본 장면을 사용합니다. 대화는 계속할 수 있습니다.', loading: false });
      } finally {
        running = false;
        if (alive && visible()) timer = setTimeout(() => void pull(), signal.aborted ? 0 : 15_000);
      }
    };
    refresh.current = () => { clearTimeout(timer); void pull(); };
    const visibility = () => {
      clearTimeout(timer);
      if (document.visibilityState === 'hidden') {
        controller?.abort(); setState({ key, catalog: null, error: '', loading: false });
      } else if (!running) void pull();
    };
    document.addEventListener('visibilitychange', visibility);
    void pull();
    return () => { alive = false; clearTimeout(timer); controller?.abort(); document.removeEventListener('visibilitychange', visibility); };
  }, [source, key, refreshPresentation]);
  return { catalog: state.key === key ? state.catalog : null, error: state.key === key ? state.error : '', loading: state.key === key && state.loading,
    refresh: () => refresh.current() };
}
