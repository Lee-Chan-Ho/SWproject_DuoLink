import { useEffect, useRef, useState } from 'react';
import type { VoiceProfile } from './voiceProfile';
import { recordingToWav, type ServerVoiceProfile, type VoiceClient } from './serverVoice';

export function useServerVoice(client?: VoiceClient) {
  const [profile, setProfile] = useState<ServerVoiceProfile | null>(null), [busy, setBusy] = useState(false);
  const [engineConfigured, setEngine] = useState(false), [blocked, setBlocked] = useState(false), [error, setError] = useState('');
  const generation = useRef(0), active = useRef<AbortController | null>(null), lock = useRef(false);
  const serverRevision = useRef<number | null>(null);
  const retry = useRef<{ sample: number; text: string; request: string; wav: Blob; revision: number } | null>(null);
  useEffect(() => {
    const revision = ++generation.current, controller = new AbortController();
    active.current?.abort(); active.current = controller; retry.current = null; lock.current = false;
    serverRevision.current = null;
    setProfile(null); setEngine(false); setBlocked(false); setError('');
    if (client) {
      setBusy(true);
      client.current(controller.signal).then(status => {
        if (generation.current === revision) { setProfile(status.profile); setEngine(status.engine_configured); serverRevision.current = status.revision; }
      }).catch(() => { if (generation.current === revision) setError('서버 음성 기능이 준비되지 않았습니다. 녹음은 로컬에만 보관되며 기본 TTS를 사용할 수 있습니다.'); })
        .finally(() => { if (generation.current === revision) setBusy(false); });
    }
    return () => { generation.current++; controller.abort(); active.current?.abort(); };
  }, [client]);
  async function register(local: VoiceProfile, text: string) {
    if (!client || lock.current || busy) return;
    lock.current = true; const revision = generation.current, controller = new AbortController(); active.current = controller;
    setBusy(true); setBlocked(true); setError('');
    try {
      if (serverRevision.current === null) {
        const status = await client.current(controller.signal); serverRevision.current = status.revision;
        if (generation.current !== revision) return;
        setProfile(status.profile); setEngine(status.engine_configured);
      }
      if (!retry.current || retry.current.sample !== local.createdAt || retry.current.text !== text) {
        const wav = await recordingToWav(local.blob);
        controller.signal.throwIfAborted();
        retry.current = { sample: local.createdAt, text, wav, request: 'register_' + crypto.randomUUID().replaceAll('-', ''), revision: serverRevision.current! };
      }
      const result = await client.register(retry.current.request, 'local_' + local.createdAt, retry.current.revision, retry.current.wav, text, controller.signal);
      if (generation.current === revision) { setProfile(result); setBlocked(false); retry.current = null; serverRevision.current = result.version; }
    } catch (error) {
      if (generation.current === revision) {
        if ((error as { code?: string }).code === 'VOICE_REVISION_CONFLICT') { retry.current = null; serverRevision.current = null; }
        setError('서버 등록을 확인하지 못했습니다. 무음·과도한 음량·녹음 길이와 서버 연결을 확인해 주세요. 같은 녹음으로 다시 누르면 동일 요청을 확인합니다.');
      }
    }
    finally { if (generation.current === revision) { setBusy(false); lock.current = false; } }
  }
  async function remove() {
    if (!client || !profile || lock.current || busy) return;
    lock.current = true; const revision = generation.current;
    setBusy(true); setBlocked(true); setError('');
    try { await client.remove(profile); if (generation.current === revision) { setProfile(null); retry.current = null; serverRevision.current = null; } }
    catch { if (generation.current === revision) setError('서버 삭제를 확인하지 못했습니다. 음성 사용은 차단했습니다. 삭제를 다시 시도해 주세요.'); }
    finally { if (generation.current === revision) { setBusy(false); lock.current = false; } }
  }
  return { profile, busy, error, blocked, engineConfigured, available: Boolean(client), register, remove };
}
export type ServerVoiceControls = ReturnType<typeof useServerVoice>;
