import { useEffect, useState, useSyncExternalStore } from 'react';
import type { GameStore } from '../../state/gameStore';
import { VoicePreferencesStore } from '../../state/voicePreferences';
import { BrowserSpeechDriver } from './browserSpeech';
import { TtsController } from './TtsController';

export function useGameVoice(store: GameStore, scopedStorage?: Storage) {
  const [runtime] = useState(() => {
    let storage = scopedStorage;
    try { storage ??= window.localStorage; } catch { /* Preferences remain available for this page. */ }
    return { preferences: new VoicePreferencesStore(storage), controller: new TtsController(new BrowserSpeechDriver()) };
  });
  useEffect(() => {
    const { preferences, controller } = runtime;
    controller.updateSettings(preferences.getSnapshot());
    const disconnectVoices = controller.connect();
    const disconnectPreferences = preferences.subscribe(() => controller.updateSettings(preferences.getSnapshot()));
    let previous = store.getSnapshot();
    const consume = (historical: boolean) => {
      const snapshot = store.getSnapshot().snapshot;
      controller.consume(snapshot ? snapshot.session_id + '|' + snapshot.context_id : '', snapshot?.messages ?? [], historical);
    };
    consume(true);
    const disconnectGame = store.subscribe(() => {
      consume(previous.phase === 'resuming'); previous = store.getSnapshot();
    });
    const pageHide = () => controller.stop(); window.addEventListener('pagehide', pageHide);
    return () => { disconnectGame(); disconnectPreferences(); disconnectVoices(); controller.stop(); window.removeEventListener('pagehide', pageHide); };
  }, [runtime, store]);
  const state = useSyncExternalStore(runtime.controller.subscribe, runtime.controller.getSnapshot);
  return { ...runtime, state };
}
