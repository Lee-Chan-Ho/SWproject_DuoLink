import { useEffect, useState, useSyncExternalStore } from 'react';
import type { GameStore } from '../../state/gameStore';
import { VoicePreferencesStore } from '../../state/voicePreferences';
import { BrowserSpeechDriver } from './browserSpeech';
import { TtsController } from './TtsController';
import { CloningSpeechDriver, type SynthesisClient } from './CloningSpeechDriver';
import type { ServerVoiceProfile } from './serverVoice';

export function useGameVoice<Profile extends { profile_id: string; version: number; sessionId?: string } = ServerVoiceProfile>(store?: GameStore, scopedStorage?: Storage, cloneClient?: SynthesisClient<Profile>, cloneProfile?: Profile | null, cloneEnabled = false, heroineEnabled = false) {
  const [runtime] = useState(() => {
    let storage = scopedStorage;
    try { storage ??= window.localStorage; } catch { /* Preferences remain available for this page. */ }
    const browser = new BrowserSpeechDriver(), driver = cloneClient ? new CloningSpeechDriver(browser, cloneClient) : browser;
    const preferences = new VoicePreferencesStore(storage, store ? 'standard' : 'final-story');
    return { preferences, controller: new TtsController(driver), driver };
  });
  useEffect(() => {
    if (runtime.driver instanceof CloningSpeechDriver) {
      runtime.driver.configure(cloneProfile ?? null, cloneEnabled, heroineEnabled);
      runtime.controller.refreshVoices();
    }
  }, [runtime, cloneProfile?.profile_id, cloneProfile?.version, cloneProfile?.sessionId, cloneEnabled, heroineEnabled]);
  useEffect(() => {
    if (runtime.driver instanceof CloningSpeechDriver) runtime.controller.stopSpeaker('PLAYER');
  }, [runtime, cloneProfile?.profile_id, cloneProfile?.version, cloneProfile?.sessionId, cloneEnabled]);
  useEffect(() => {
    const { preferences, controller } = runtime;
    controller.updateSettings(preferences.getSnapshot());
    const disconnectVoices = controller.connect();
    const disconnectPreferences = preferences.subscribe(() => controller.updateSettings(preferences.getSnapshot()));
    let disconnectGame: (() => void) | undefined;
    if (store) {
      let previous = store.getSnapshot();
      const consume = (historical: boolean) => {
        const snapshot = store.getSnapshot().snapshot;
        controller.consume(snapshot ? snapshot.session_id + '|' + snapshot.context_id : '', snapshot?.messages ?? [], historical);
      };
      consume(true);
      disconnectGame = store.subscribe(() => {
        consume(previous.phase === 'resuming'); previous = store.getSnapshot();
      });
    }
    const pageHide = () => controller.stop(); window.addEventListener('pagehide', pageHide);
    return () => { disconnectGame?.(); disconnectPreferences(); disconnectVoices(); controller.stop(); window.removeEventListener('pagehide', pageHide); };
  }, [runtime, store]);
  const state = useSyncExternalStore(runtime.controller.subscribe, runtime.controller.getSnapshot);
  return { ...runtime, state };
}
