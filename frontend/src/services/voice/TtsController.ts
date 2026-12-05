import type { GameMessage } from '../../types/game';
import { defaultVoicePreferences, type VoicePreferences } from '../../state/voicePreferences';
import type { SpeechDriver, VoiceOption } from './browserSpeech';
type Speaker = GameMessage['speaker'];
type Item = { id: string; messageId: string; text: string; speaker: Speaker; context: string };
export interface VoiceState { notice: string | null; voiceName: string | null; speaking: Speaker | null; queued: number }
export class TtsController {
  private settings: VoicePreferences = { ...defaultVoicePreferences };
  private context = '';
  private seen = new Set<string>();
  private queue: Item[] = [];
  private current: Item | null = null;
  private suspended = false;
  private generation = 0;
  private timer: ReturnType<typeof setTimeout> | undefined;
  private listeners = new Set<() => void>();
  private state: VoiceState = { notice: null, voiceName: null, speaking: null, queued: 0 };
  constructor(private readonly driver: SpeechDriver) { this.refreshVoices(); }
  getSnapshot = () => this.state;
  subscribe = (listener: () => void) => { this.listeners.add(listener); return () => { this.listeners.delete(listener); }; };
  private publish(notice = this.state.notice) {
    this.state = { notice, voiceName: this.voice()?.name ?? null, speaking: this.current?.speaker ?? null, queued: this.queue.length };
    this.listeners.forEach(listener => listener());
  }
  private voice(): VoiceOption | undefined { return this.driver.voices().find(voice => /^ko(?:-|_|$)/i.test(voice.lang) && voice.local); }
  refreshVoices = () => this.publish(!this.driver.supported ? '이 브라우저는 음성 읽기를 지원하지 않습니다. 텍스트로 계속할 수 있습니다.'
    : !this.voice() ? '기기에 설치된 한국어 음성을 찾지 못했어요. 운영체제의 한국어 음성을 설치한 뒤 다시 확인해 주세요.' : null);
  connect() { this.refreshVoices(); return this.driver.onVoicesChanged(this.refreshVoices); }
  private enabled(speaker: Speaker) { return !this.suspended && this.settings.master_enabled && (speaker === 'PLAYER' ? this.settings.player_enabled : this.settings.npc_enabled); }
  setSuspended = (value: boolean) => {
    if (this.suspended === value) return;
    this.suspended = value;
    if (value) this.stop(); else { this.publish(); this.pump(); }
  };
  updateSettings(settings: VoicePreferences) {
    this.settings = { ...settings }; this.queue = this.queue.filter(item => this.enabled(item.speaker));
    if (this.current && !this.enabled(this.current.speaker)) this.cancelCurrent();
    this.publish(); this.pump();
  }
  consume(context: string, messages: readonly GameMessage[], historical = false) {
    if (context !== this.context) { this.stop(); this.context = context; }
    for (const message of messages) {
      const id = this.context.split('|')[0] + ':' + message.message_id;
      if (this.seen.has(id)) continue;
      this.seen.add(id);
      if (!historical && this.enabled(message.speaker)) this.queue.push({ id, messageId: message.message_id, context, speaker: message.speaker, text: message.content });
    }
    // Bound this in-memory dedupe index; historical messages are never fed from LOG.
    if (this.seen.size > 10000) this.seen = new Set([...this.seen].slice(-5000));
    this.publish(); this.pump();
  }
  replay(context: string, message: GameMessage) {
    if (!this.enabled(message.speaker)) return;
    this.consume(context, [message], true);
    const id = 'manual:' + message.message_id;
    if (this.current?.messageId === message.message_id || this.queue.some(item => item.messageId === message.message_id)) return;
    this.queue.push({ id, messageId: message.message_id, text: message.content, speaker: message.speaker, context });
    this.publish(); this.pump();
  }
  preview = () => {
    if (!this.enabled('CHARACTER')) { this.publish('미리듣기는 전체 음성과 NPC 음성을 켠 뒤 사용할 수 있습니다.'); return; }
    if (this.current?.id.startsWith('preview_') || this.queue.some(item => item.id.startsWith('preview_'))) return;
    this.queue.push({ id: 'preview_' + this.generation + '_' + Date.now(), messageId: 'preview', text: '안녕하세요. 듀오링크 한국어 음성 확인입니다.', speaker: 'CHARACTER', context: this.context });
    this.publish(); this.pump();
  };
  private cancelCurrent() {
    this.generation++; clearTimeout(this.timer); this.current = null;
    try { this.driver.cancel(); } catch { /* Text remains usable even when the browser voice engine fails. */ }
  }
  stop = () => { this.queue = []; this.cancelCurrent(); this.publish(); };
  stopSpeaker = (speaker: Speaker) => {
    this.queue = this.queue.filter(item => item.speaker !== speaker);
    if (this.current?.speaker === speaker) this.cancelCurrent();
    this.publish(); this.pump();
  };
  private pump() {
    if (this.current || !this.queue.length) return;
    const voice = this.voice();
    if (!voice) { this.queue = []; this.refreshVoices(); return; }
    const item = this.queue.shift()!;
    if (item.context !== this.context || !this.enabled(item.speaker)) { this.pump(); return; }
    const generation = this.generation; this.current = item; this.publish(null);
    const valid = () => this.generation === generation && this.current === item;
    const finish = (error?: string) => {
      if (!valid()) return;
      clearTimeout(this.timer); this.current = null;
      if (error) {
        this.queue = []; this.generation++;
        try { this.driver.cancel(); } catch { /* Failure is surfaced below. */ }
        this.publish(error === 'not-allowed' ? '음성 재생이 차단됐어요. 음성 설정에서 한국어 미리듣기를 눌러 확인해 주세요.' : '음성을 재생하지 못했어요. 텍스트로 계속하거나 음성 설정에서 다시 확인해 주세요.');
      } else { this.publish(); this.pump(); }
    };
    const speechContext = { messageId: item.messageId, sessionId: item.context.split('|')[0], contextId: item.context.split('|')[1] ?? '', speaker: item.speaker };
    this.timer = setTimeout(() => finish('start-timeout'), this.driver.prepareTimeoutMs?.(speechContext) ?? this.driver.startTimeoutMs ?? 10000);
    try {
      this.driver.speak(item.text, voice, { start: () => {
        if (!valid()) return;
        clearTimeout(this.timer); this.timer = setTimeout(() => finish('speech-timeout'), 180000);
      }, end: () => finish(), error: code => finish(code) }, speechContext);
    } catch { finish('speech-failed'); }
  }
}
