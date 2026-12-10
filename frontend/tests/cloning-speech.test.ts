import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { CloningSpeechDriver } from '../src/services/voice/CloningSpeechDriver';
import { TtsController } from '../src/services/voice/TtsController';
import type { SpeechCallbacks, SpeechDriver, VoiceOption } from '../src/services/voice/browserSpeech';
import type { ServerVoiceProfile, VoiceClient } from '../src/services/voice/serverVoice';
import type { GameMessage } from '../src/types/game';

const profile: ServerVoiceProfile = { profile_id: 'profile_a', sample_id: 'local_1', version: 1, status: 'REGISTERED', consent_version: 'server-voice-v1', consent_at: 1, seconds: 5 };
const messages: GameMessage[] = [{ message_id: 'player', speaker: 'PLAYER', content: '내 대사', sequence: 1 }, { message_id: 'npc', speaker: 'CHARACTER', content: 'NPC 대사', sequence: 2 }];
class Browser implements SpeechDriver {
  supported = true; calls: { text: string; callbacks: SpeechCallbacks }[] = [];
  cancel = vi.fn(); voices = () => [{ id: 'ko', name: '한국어', lang: 'ko-KR', local: true }];
  setVolume = vi.fn();
  onVoicesChanged = () => () => {};
  speak(text: string, _voice: VoiceOption, callbacks: SpeechCallbacks) { this.calls.push({ text, callbacks }); callbacks.start(); }
}
function setup() {
  let resolve!: (blob: Blob) => void, reject!: (error: Error) => void;
  const promise = new Promise<Blob>((yes, no) => { resolve = yes; reject = no; });
  const synthesize = vi.fn((_profile, _text, _context, _signal) => promise);
  const synthesizeHeroine = vi.fn(async () => new Blob(['RIFF']));
  const synthesizeHeroinePreview = vi.fn(async () => new Blob(['RIFF']));
  const client = { synthesize, synthesizeHeroine, synthesizeHeroinePreview } as unknown as VoiceClient, browser = new Browser();
  const audio = { src: '', volume: 1, onplaying: null, onended: null, onerror: null, play: vi.fn(async () => {}), pause: vi.fn(), load: vi.fn(), removeAttribute: vi.fn() };
  const driver = new CloningSpeechDriver(browser, client, () => audio as unknown as HTMLAudioElement);
  driver.configure(profile, true);
  const controller = new TtsController(driver); controller.updateSettings({ master_volume: 100, player_enabled: true, player_volume: 100, npc_enabled: true, npc_volume: 100 });
  return { controller, driver, browser, synthesize, synthesizeHeroine, synthesizeHeroinePreview, audio, resolve, reject };
}
const flush = async () => { await Promise.resolve(); await Promise.resolve(); await Promise.resolve(); };
function fire(audio: ReturnType<typeof setup>['audio'], key: 'onplaying' | 'onended' | 'onerror') { (audio[key] as (() => void) | null)?.(); }
beforeEach(() => { vi.spyOn(URL, 'createObjectURL').mockReturnValue('blob:private-voice'); vi.spyOn(URL, 'revokeObjectURL').mockImplementation(() => {}); });
afterEach(() => { vi.restoreAllMocks(); vi.useRealTimers(); });

describe('cloning in the existing single TTS queue', () => {
  it('previews the player clone before a game and uses the browser fallback when unselected', async () => {
    const run = setup();
    run.controller.previewPlayer();
    expect(run.synthesize).toHaveBeenCalledWith(profile, expect.stringContaining('이 목소리로'),
      {messageId:'player-preview',sessionId:'',contextId:'',speaker:'PLAYER'}, expect.any(AbortSignal));
    expect(run.synthesizeHeroinePreview).not.toHaveBeenCalled();
    run.resolve(new Blob(['RIFF']));
    await flush();
    expect(run.audio.play).toHaveBeenCalledOnce();
    fire(run.audio,'onended');
    run.driver.configure(null, false);
    run.controller.previewPlayer();
    expect(run.browser.calls[0].text).toContain('이 목소리로');
    run.controller.stop();
  });
  it('previews the selected NPC voice without a game session and falls back when V2 is off', async () => {
    const run = setup(); run.driver.configure(profile, true, true);
    run.controller.previewNpc();
    await flush();
    expect(run.synthesizeHeroinePreview).toHaveBeenCalledWith({ messageId:'npc-preview', sessionId:'', contextId:'', speaker:'CHARACTER' }, expect.any(AbortSignal));
    expect(run.synthesizeHeroine).not.toHaveBeenCalled();
    expect(run.audio.play).toHaveBeenCalledOnce();
    fire(run.audio,'onended');
    run.driver.configure(profile, true, false);
    run.controller.previewNpc();
    expect(run.synthesizeHeroinePreview).toHaveBeenCalledOnce();
    expect(run.browser.calls[0].text).toContain('한서윤이에요');
    run.controller.stop();
  });
  it('reports a V2 synthesis failure without playing the browser voice', async () => {
    const run = setup(); run.driver.configure(profile, true, true);
    const failure = Object.assign(new Error('한서윤 음성을 만들지 못했어요. 잠시 뒤 다시 시도해 주세요.'), {name:'HeroineVoiceError'});
    run.synthesizeHeroinePreview.mockRejectedValueOnce(failure);
    run.synthesizeHeroine.mockRejectedValueOnce(failure);
    run.controller.previewNpc(); await flush();
    expect(run.controller.getSnapshot().notice).toBe(failure.message);
    run.controller.replay('session|context', {...messages[1], message_id:'final_opening'}); await flush();
    expect(run.synthesizeHeroine).toHaveBeenCalledOnce();
    expect(run.controller.getSnapshot().notice).toBe(failure.message);
    expect(run.browser.calls).toHaveLength(0);
    expect(run.audio.play).not.toHaveBeenCalled();
  });
  it('starts the same NPC preview immediately on the next click after autoplay is blocked', async () => {
    const run = setup(); run.driver.configure(profile, true, true);
    run.audio.play.mockRejectedValueOnce(new DOMException('Autoplay blocked', 'NotAllowedError'));
    run.controller.previewNpc(); await flush();
    expect(run.controller.getSnapshot().notice).toContain('재생을 차단');
    run.controller.previewNpc();
    expect(run.audio.play).toHaveBeenCalledTimes(2);
    expect(run.synthesizeHeroinePreview).toHaveBeenCalledOnce();
    run.controller.stop();
  });
  it('announces the browser voice fallback when the server confirms V2 cannot synthesize the line', async () => {
    const run = setup(); run.driver.configure(profile, true, true);
    const message = '한서윤 V2 실시간 합성을 사용할 수 없어 기본 한국어 음성으로 재생해요.';
    run.synthesizeHeroine.mockRejectedValueOnce(Object.assign(new Error(message), {name:'HeroineVoiceUnavailable'}));
    run.controller.consume('session|context', [messages[1]]);
    await flush();
    expect(run.browser.calls.map(call => call.text)).toEqual(['NPC 대사']);
    expect(run.controller.getSnapshot().notice).toBe(message);
    run.controller.stop();
  });
  it('routes heroine audio after player synthesis through the single queue', async () => {
    const run = setup(); run.driver.configure(profile, true, true);
    run.controller.updateSettings({ master_volume: 50, player_enabled: true, player_volume: 80, npc_enabled: true, npc_volume: 60 });
    run.controller.consume('session|context', messages);
    expect(run.browser.setVolume).toHaveBeenLastCalledWith(0.4);
    expect(run.synthesize).toHaveBeenCalledOnce();
    expect(run.synthesizeHeroine).not.toHaveBeenCalled();
    run.resolve(new Blob(['RIFF'])); await flush();
    expect(run.audio.volume).toBe(0.4);
    fire(run.audio, 'onplaying');
    run.controller.updateSettings({ master_volume: 50, player_enabled: true, player_volume: 70, npc_enabled: true, npc_volume: 60 });
    expect(run.audio.volume).toBe(0.35);
    fire(run.audio, 'onended'); await flush();
    expect(run.synthesizeHeroine).toHaveBeenCalledWith({ messageId: 'npc', sessionId: 'session', contextId: 'context', speaker: 'CHARACTER' }, expect.any(AbortSignal));
    expect(run.audio.play).toHaveBeenCalledTimes(2);
    expect(run.audio.volume).toBe(0.3);
    expect(run.browser.calls).toHaveLength(0); run.controller.stop();
  });
  it('waits for PLAYER cloned audio before NPC browser speech, then deduplicates the same messages', async () => {
    const run = setup(); run.controller.consume('session|context', messages);
    expect(run.synthesize).toHaveBeenCalledOnce(); expect(run.browser.calls).toHaveLength(0);
    expect(run.synthesize.mock.calls[0][2]).toMatchObject({ messageId: 'player', sessionId: 'session', contextId: 'context', speaker: 'PLAYER' });
    run.resolve(new Blob(['RIFF'])); await flush(); expect(run.audio.play).toHaveBeenCalledOnce();
    fire(run.audio, 'onplaying'); expect(run.browser.calls).toHaveLength(0);
    fire(run.audio, 'onended'); expect(run.browser.calls.map(call => call.text)).toEqual(['NPC 대사']);
    run.browser.calls[0].callbacks.end(); run.controller.consume('session|context', messages);
    expect(run.synthesize).toHaveBeenCalledOnce(); run.controller.stop();
  });
  it('falls back once before audio starts and retains queue ordering', async () => {
    const run = setup(); run.controller.consume('session|context', messages); run.reject(new Error('unavailable')); await flush();
    expect(run.browser.calls.map(call => call.text)).toEqual(['내 대사']);
    run.browser.calls[0].callbacks.end(); expect(run.browser.calls[1].text).toBe('NPC 대사'); run.controller.stop();
  });
  it('does not restart a line in browser speech after cloned audio has already started', async () => {
    const run = setup(); run.controller.consume('session|context', messages); run.resolve(new Blob(['RIFF'])); await flush();
    fire(run.audio, 'onplaying'); fire(run.audio, 'onerror');
    expect(run.browser.calls).toHaveLength(0); expect(run.controller.getSnapshot().notice).toBeTruthy(); run.controller.stop();
  });
  for (const master of [false, true]) for (const player of [false, true]) for (const npc of [false, true]) {
    it(`honors all required switches master=${master} player=${player} npc=${npc}`, async () => {
      const run = setup(); run.controller.updateSettings({ master_volume: master ? 100 : 0, player_enabled: player, player_volume: 100, npc_enabled: npc, npc_volume: 100 });
      run.controller.consume('session|context', messages);
      expect(run.synthesize).toHaveBeenCalledTimes(master && player ? 1 : 0);
      if (master && player) { run.resolve(new Blob(['RIFF'])); await flush(); fire(run.audio, 'onplaying'); fire(run.audio, 'onended'); }
      expect(run.browser.calls.map(call => call.text)).toEqual(master && npc ? ['NPC 대사'] : []); run.controller.stop();
    });
  }
  for (const action of ['stop','master_off','player_off','context','suspend','profile_delete'] as const) {
    it(`blocks late synthesis after ${action}`, async () => {
      const run = setup(); run.controller.consume('session|context', messages);
      const signal = run.synthesize.mock.calls[0][3] as AbortSignal;
      if (action === 'stop') run.controller.stop();
      if (action === 'master_off') run.controller.updateSettings({ master_volume: 0, player_enabled: true, player_volume: 100, npc_enabled: true, npc_volume: 100 });
      if (action === 'player_off') run.controller.updateSettings({ master_volume: 100, player_enabled: false, player_volume: 100, npc_enabled: true, npc_volume: 100 });
      if (action === 'context') run.controller.consume('session|next', []);
      if (action === 'suspend') run.controller.setSuspended(true);
      if (action === 'profile_delete') { run.driver.configure(null, false); run.controller.stopSpeaker('PLAYER'); }
      expect(signal.aborted).toBe(true);
      run.resolve(new Blob(['RIFF'])); await flush(); expect(run.audio.play).not.toHaveBeenCalled();
      expect(run.browser.calls.map(call => call.text)).toEqual(['player_off','profile_delete'].includes(action) ? ['NPC 대사'] : []);
      run.controller.stop();
    });
  }
  it('does not synthesize historical or disabled lines on re-enabling', () => {
    const run = setup(); run.controller.consume('session|context', messages, true);
    run.controller.consume('session|context', messages); expect(run.synthesize).not.toHaveBeenCalled(); run.controller.stop();
  });
  it('bounds synthesis waiting and cancels the server request before fallback', async () => {
    vi.useFakeTimers(); const run = setup(); run.controller.consume('session|context', [messages[0]]);
    const signal = run.synthesize.mock.calls[0][3] as AbortSignal;
    vi.advanceTimersByTime(70_000); expect(signal.aborted).toBe(true); expect(run.browser.calls).toHaveLength(1);
    run.resolve(new Blob(['RIFF'])); await flush(); expect(run.audio.play).not.toHaveBeenCalled(); run.controller.stop();
  });
});
