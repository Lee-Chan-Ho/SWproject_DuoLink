// @vitest-environment jsdom
import { afterEach, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { VoicePreferencesStore } from '../src/state/voicePreferences';
import { VoiceSettings } from '../src/components/voice/VoiceSettings';
import { TtsController } from '../src/services/voice/TtsController';
import { BrowserSpeechDriver } from '../src/services/voice/browserSpeech';
afterEach(() => { cleanup(); localStorage.clear(); vi.restoreAllMocks(); });
it('persists three independent settings and stop never changes preferences', () => {
  const preferences = new VoicePreferencesStore(localStorage), controller = new TtsController(new BrowserSpeechDriver());
  render(<VoiceSettings preferences={preferences} controller={controller} onClose={() => {}} />);
  fireEvent.click(screen.getByLabelText('전체 음성')); fireEvent.click(screen.getByLabelText('플레이어 음성'));
  const before = preferences.getSnapshot(); fireEvent.click(screen.getByRole('button', { name: '모든 음성 중지' }));
  expect(preferences.getSnapshot()).toBe(before);
  expect(new VoicePreferencesStore(localStorage).getSnapshot()).toEqual({ master_enabled: true, player_enabled: false, npc_enabled: true });
  fireEvent.click(screen.getByLabelText('전체 음성')); expect(preferences.getSnapshot().npc_enabled).toBe(true); controller.stop();
});
it('reports corrupt/blocked preference storage while controls remain usable', () => {
  localStorage.setItem('duolink.voice-preferences.v1','broken');
  const preferences = new VoicePreferencesStore(localStorage); expect(preferences.notice).toContain('읽지 못');
  vi.spyOn(Storage.prototype,'setItem').mockImplementation(() => { throw new Error('quota'); });
  preferences.set('player_enabled',false); expect(preferences.getSnapshot().player_enabled).toBe(false); expect(preferences.notice).toContain('저장하지 못');
});
