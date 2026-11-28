import { useEffect, useRef, useState } from 'react';
import { localVoiceProfiles, validVoiceProfile, type VoiceProfile, type VoiceProfilePersistence } from './voiceProfile';

export function useVoiceProfile(owner: string, persistence: VoiceProfilePersistence = localVoiceProfiles) {
  const [state, setState] = useState<{ owner: string; profile: VoiceProfile | null; busy: boolean; error: string }>({ owner, profile: null, busy: true, error: '' });
  const generation = useRef(0), lock = useRef(false);
  useEffect(() => {
    const revision = ++generation.current;
    lock.current = false; setState({ owner, profile: null, busy: true, error: '' });
    persistence.load(owner).then(profile => { if (generation.current === revision) setState({ owner, profile, busy: false, error: '' }); })
      .catch(() => { if (generation.current === revision) setState({ owner, profile: null, busy: false, error: '녹음 저장소를 열지 못했습니다. 브라우저 저장 공간을 확인해 주세요.' }); });
    return () => { generation.current++; };
  }, [owner, persistence]);
  async function change(profile: VoiceProfile | null, optimistic = false) {
    if (lock.current || state.owner !== owner || state.busy) return false;
    lock.current = true; const revision = generation.current, previous = state.profile;
    setState(current => ({ ...current, profile: profile ? optimistic ? profile : current.profile : null, busy: true, error: '' }));
    try {
      if (profile) { if (!validVoiceProfile(profile)) throw new Error('INVALID_VOICE_PROFILE'); await persistence.save(owner, profile); }
      else await persistence.remove(owner);
      if (revision === generation.current) setState({ owner, profile, busy: false, error: '' });
      return true;
    } catch {
      if (revision === generation.current) setState(current => ({ ...current, profile: optimistic ? previous : current.profile, busy: false, error: profile ? '녹음을 저장하지 못했습니다. 이 화면에서 다시 시도해 주세요.' : '녹음을 삭제하지 못했습니다. 삭제를 다시 시도해 주세요.' }));
      return false;
    } finally { if (revision === generation.current) lock.current = false; }
  }
  return {
    profile: state.owner === owner ? state.profile : null, busy: state.owner !== owner || state.busy, error: state.owner === owner ? state.error : '',
    save: (blob: Blob, duration: number) => change({ blob, duration, createdAt: Date.now(), consentVersion: 'local-voice-v1', useRequested: false }),
    remove: () => change(null),
    requestUse: (enabled: boolean) => state.owner === owner && state.profile ? change({ ...state.profile, useRequested: enabled }, true) : Promise.resolve(false),
  };
}
export type VoiceProfileControls = ReturnType<typeof useVoiceProfile>;
