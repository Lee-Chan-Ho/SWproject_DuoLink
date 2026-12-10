import { afterEach, describe, expect, it, vi } from 'vitest';
import { TtsController } from '../src/services/voice/TtsController';
import type { SpeechDriver, VoiceOption } from '../src/services/voice/browserSpeech';
import type { GameMessage } from '../src/types/game';
import type { VoicePreferences } from '../src/state/voicePreferences';
const all: VoicePreferences = { master_volume: 100, player_enabled: true, player_volume: 100, npc_enabled: true, npc_volume: 100 };
const messages: GameMessage[] = [
  { message_id: 'p1', sequence: 1, speaker: 'PLAYER', content: '플레이어 대사' },
  { message_id: 'n1', sequence: 2, speaker: 'CHARACTER', character_id: 'main', content: 'NPC 대사' },
];
type Callbacks = { start(): void; end(): void; error(code: string): void };
class Driver implements SpeechDriver {
  supported = true;
  available: VoiceOption[] = [{ id: 'ko', name: '한국어', lang: 'ko-KR', local: true }];
  calls: { text: string; callbacks: Callbacks }[] = [];
  cancel = vi.fn(); voices = () => this.available;
  onVoicesChanged = () => () => {};
  speak(text: string, _voice: VoiceOption, callbacks: Callbacks) { this.calls.push({ text, callbacks }); callbacks.start(); }
}
afterEach(() => { vi.useRealTimers(); });
function setup() { const driver = new Driver(), controller = new TtsController(driver); controller.updateSettings(all); return { driver, controller }; }
describe('required independent voice controls', () => {
  it('suspends speech during recording without changing preferences or replaying skipped dialogue', () => {
    const { controller, driver } = setup(); controller.consume('s|c', [messages[0]]);
    controller.setSuspended(true); expect(driver.cancel).toHaveBeenCalled();
    controller.consume('s|c', [messages[1]]); controller.setSuspended(false);
    expect(driver.calls).toHaveLength(1);
    controller.consume('s|c', [{ ...messages[0], message_id: 'new', content: '새 대사' }]);
    expect(driver.calls.map(call => call.text)).toEqual(['플레이어 대사', '새 대사']); controller.stop();
  });
  it('does not enqueue duplicate preview clicks', () => {
    const { controller, driver } = setup(); controller.preview(); controller.preview();
    expect(driver.calls).toHaveLength(1); expect(controller.getSnapshot().queued).toBe(0); controller.stop();
  });
  it('mutes only the speaker whose volume is zero', () => {
    const { controller, driver } = setup();
    controller.updateSettings({ ...all, player_volume: 0 });
    controller.consume('session|context', messages);
    expect(driver.calls.map(call => call.text)).toEqual(['NPC 대사']);
    controller.stop();
  });
  for (const master of [false,true]) for (const player of [false,true]) for (const npc of [false,true]) {
    it(`honors master=${master}, player=${player}, npc=${npc}`, () => {
      const { controller, driver } = setup(); controller.updateSettings({ master_volume: master ? 100 : 0, player_enabled: player, player_volume: 100, npc_enabled: npc, npc_volume: 100 });
      controller.consume('session|context', messages);
      // Complete the app queue one utterance at a time; browser has only one active item.
      for (let index = 0; index < driver.calls.length; index++) driver.calls[index].callbacks.end();
      expect(driver.calls.map(call => call.text)).toEqual(messages.filter(message => master && (message.speaker === 'PLAYER' ? player : npc)).map(message => message.content));
      controller.stop();
    });
  }
  it('cancels current PLAYER but keeps and starts the queued NPC; ignores the late PLAYER callback', () => {
    const { controller, driver } = setup(); controller.consume('s|c', messages); const old = driver.calls[0].callbacks;
    controller.updateSettings({ ...all, player_enabled: false });
    expect(driver.calls.map(call => call.text)).toEqual(['플레이어 대사','NPC 대사']);
    old.end(); old.error('interrupted'); expect(controller.getSnapshot().speaking).toBe('CHARACTER');
    driver.calls[1].callbacks.end(); expect(controller.getSnapshot().speaking).toBeNull(); controller.stop();
  });
  it('turning off queued NPC keeps the active PLAYER and does not call cancel', () => {
    const { controller, driver } = setup(); controller.consume('s|c', messages); driver.cancel.mockClear();
    controller.updateSettings({ ...all, npc_enabled: false }); expect(driver.cancel).not.toHaveBeenCalled();
    expect(controller.getSnapshot().speaking).toBe('PLAYER'); driver.calls[0].callbacks.end();
    expect(driver.calls).toHaveLength(1); controller.stop();
  });
  it('turning off active NPC continues a queued PLAYER', () => {
    const { controller, driver } = setup(); controller.consume('s|c', [messages[1], messages[0]]);
    controller.updateSettings({ ...all, npc_enabled: false }); expect(driver.calls[1].text).toBe('플레이어 대사'); controller.stop();
  });
  it('stop/master OFF discard current and queued speech, preserve dedupe, and never replay when enabled again', () => {
    const { controller, driver } = setup(); controller.consume('s|c', messages); controller.stop();
    controller.consume('s|c', messages); expect(driver.calls).toHaveLength(1);
    controller.updateSettings({ ...all, master_volume: 0 });
    const fresh = { ...messages[0], message_id: 'p2' }; controller.consume('s|c', [fresh]);
    controller.updateSettings(all); controller.consume('s|c', [fresh]); expect(driver.calls).toHaveLength(1);
    controller.consume('s|c', [{ ...fresh, message_id: 'p3' }]); expect(driver.calls).toHaveLength(2); controller.stop();
  });
  it('drops old-context queue on a scene/session change and never reads historical resume messages', () => {
    const { controller, driver } = setup(); controller.consume('s|old', messages); const old = driver.calls[0].callbacks;
    controller.consume('other|new', messages, true); old.end(); expect(driver.calls).toHaveLength(1);
    controller.consume('other|new', messages); expect(driver.calls).toHaveLength(1); controller.stop();
  });
  it('reports unsupported/missing local Korean voice without using foreign or remote voices', () => {
    const { controller, driver } = setup(); driver.available = [{ id: 'en', name: 'English', lang: 'en-US', local: true }, { id: 'remote', name: 'remote', lang: 'ko-KR', local: false }];
    controller.refreshVoices(); controller.consume('s|c', messages);
    expect(driver.calls).toHaveLength(0); expect(controller.getSnapshot().notice).toContain('한국어');
    driver.supported = false; controller.refreshVoices(); expect(controller.getSnapshot().notice).toContain('지원하지'); controller.stop();
  });
  it('reports browser denial without retrying automatically or blocking text', () => {
    const { controller, driver } = setup(); controller.consume('s|c', messages); driver.calls[0].callbacks.error('not-allowed');
    expect(controller.getSnapshot().notice).toContain('차단'); expect(driver.calls).toHaveLength(1); expect(controller.getSnapshot().queued).toBe(0); controller.stop();
  });
  it('does not remain stuck when the browser never emits onstart', async () => {
    vi.useFakeTimers(); const { controller, driver } = setup(); vi.spyOn(driver,'speak').mockImplementation(() => {});
    controller.consume('s|c', messages); await vi.advanceTimersByTimeAsync(10000);
    expect(controller.getSnapshot().speaking).toBeNull(); expect(controller.getSnapshot().notice).toContain('재생하지 못'); controller.stop();
  });
});
