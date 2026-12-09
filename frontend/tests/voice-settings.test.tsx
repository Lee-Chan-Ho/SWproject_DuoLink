// @vitest-environment jsdom
import { afterEach, expect, it, vi } from 'vitest';
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react';
import { dialogueVolume, VoicePreferencesStore } from '../src/state/voicePreferences';
import { VoiceSettings, VoiceToggles } from '../src/components/voice/VoiceSettings';
import { TtsController } from '../src/services/voice/TtsController';
import type { SpeechCallbacks, SpeechDriver } from '../src/services/voice/browserSpeech';
afterEach(() => { cleanup(); localStorage.clear(); vi.restoreAllMocks(); });
it('enables stop only during playback and preserves the independent settings', () => {
  const speak = vi.fn<SpeechDriver['speak']>(), cancel = vi.fn();
  const preferences = new VoicePreferencesStore(localStorage);
  let voiceName = '한국어';
  const controller = new TtsController({ supported: true,
    voices: () => [{ id: 'ko', name: voiceName, lang: 'ko-KR', local: true }],
    onVoicesChanged: () => () => {}, speak, cancel });
  render(<VoiceSettings preferences={preferences} controller={controller} onClose={() => {}} />);
  const refresh = screen.getByRole('button', { name: '한국어 음성 목록 새로고침' });
  const voiceStatus = screen.getByRole('status');
  expect(voiceStatus.nextElementSibling).toBe(refresh);
  expect(refresh.textContent).toBe('');
  voiceName = 'Microsoft Heami - Korean (Korean)';
  fireEvent.click(refresh);
  expect(voiceStatus.textContent).toContain(voiceName);
  fireEvent.change(screen.getByLabelText('마스터 음량'), {target:{value:'55'}}); fireEvent.click(screen.getByLabelText('플레이어 음성'));
  const before = preferences.getSnapshot();
  act(() => controller.updateSettings(before));
  const stop = screen.getByRole<HTMLButtonElement>('button', { name: '모든 음성 중지' });
  const preview = screen.getByRole('button', { name: '한국어 미리듣기' });
  expect(preview.nextElementSibling).toBe(stop);
  expect(stop.disabled).toBe(true);
  fireEvent.click(preview);
  expect(stop.disabled).toBe(true);
  const playback: SpeechCallbacks = speak.mock.calls[0][2];
  act(() => playback.start());
  expect(stop.disabled).toBe(false);
  act(() => playback.end());
  expect(stop.disabled).toBe(true);
  fireEvent.click(preview);
  act(() => speak.mock.calls[1][2].start());
  fireEvent.click(stop);
  expect(cancel).toHaveBeenCalledOnce();
  expect(stop.disabled).toBe(true);
  expect(preferences.getSnapshot()).toBe(before);
  fireEvent.change(screen.getByLabelText('플레이어 음량'), {target:{value:'35'}});
  fireEvent.change(screen.getByLabelText('NPC 음량'), {target:{value:'70'}});
  expect(new VoicePreferencesStore(localStorage).getSnapshot()).toEqual({ master_volume: 55, player_enabled: false, player_volume: 35, npc_enabled: true, npc_volume: 70 });
  fireEvent.change(screen.getByLabelText('마스터 음량'), {target:{value:'0'}}); expect(preferences.getSnapshot().npc_enabled).toBe(true);
});
it('reports corrupt/blocked preference storage while controls remain usable', () => {
  localStorage.setItem('duolink.voice-preferences.v1','broken');
  const preferences = new VoicePreferencesStore(localStorage); expect(preferences.notice).toContain('읽지 못');
  vi.spyOn(Storage.prototype,'setItem').mockImplementation(() => { throw new Error('quota'); });
  preferences.set('player_enabled',false); expect(preferences.getSnapshot().player_enabled).toBe(false); expect(preferences.notice).toContain('저장하지 못');
});

it('applies the master gain without moving either speaker slider', () => {
  const preferences = new VoicePreferencesStore(localStorage);
  render(<VoiceToggles preferences={preferences} />);
  const master = screen.getByRole<HTMLInputElement>('slider', {name:'마스터 음량'});
  const player = screen.getByRole<HTMLInputElement>('slider', {name:'플레이어 음량'});
  const npc = screen.getByRole<HTMLInputElement>('slider', {name:'NPC 음량'});
  fireEvent.change(master, {target:{value:'100'}});
  fireEvent.change(player, {target:{value:'10'}});
  fireEvent.change(master, {target:{value:'50'}});
  expect(player.value).toBe('10');
  expect(npc.value).toBe('100');
  const settings = new VoicePreferencesStore(localStorage).getSnapshot();
  expect(dialogueVolume(settings, 'PLAYER')).toBe(0.05);
  expect(dialogueVolume(settings, 'CHARACTER')).toBe(0.5);
});
