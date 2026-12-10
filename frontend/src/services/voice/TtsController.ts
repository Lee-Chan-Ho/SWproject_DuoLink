import type { GameMessage } from '../../types/game';
import { defaultVoicePreferences, dialogueVolume, type VoicePreferences } from '../../state/voicePreferences';
import type { SpeechDriver, VoiceOption } from './browserSpeech';
type Speaker = GameMessage['speaker'];
type Item = { messageId: string; text: string; speaker: Speaker; context: string };
export interface VoiceState { notice: string | null; voiceName: string | null; speaking: Speaker | null; playing: boolean; queued: number; preparingMessageId: string | null; playbackBlocked: boolean }
export class TtsController {
  private settings: VoicePreferences = { ...defaultVoicePreferences };
  private context = '';
  private seen = new Set<string>();
  private queue: Item[] = [];
  private current: Item | null = null;
  private blocked: Item | null = null;
  private playing = false;
  private suspended = false;
  private generation = 0;
  private timer: ReturnType<typeof setTimeout> | undefined;
  private listeners = new Set<() => void>();
  private state: VoiceState = { notice: null, voiceName: null, speaking: null, playing: false, queued: 0, preparingMessageId: null, playbackBlocked: false };
  constructor(private readonly driver: SpeechDriver) { this.refreshVoices(); }
  getSnapshot = () => this.state;
  subscribe = (listener: () => void) => { this.listeners.add(listener); return () => { this.listeners.delete(listener); }; };
  private publish(notice = this.state.notice) {
    this.state = { notice, voiceName: this.voice()?.name ?? null, speaking: this.current?.speaker ?? null,
      playing: this.playing, queued: this.queue.length, preparingMessageId: this.playing ? null : this.current?.messageId ?? null,
      playbackBlocked: this.blocked !== null };
    this.listeners.forEach(listener => listener());
  }
  private voice(): VoiceOption | undefined { return this.driver.voices().find(voice => /^ko(?:-|_|$)/i.test(voice.lang) && voice.local); }
  refreshVoices = () => this.publish(!this.driver.supported ? '이 브라우저는 음성 읽기를 지원하지 않습니다. 텍스트로 계속할 수 있습니다.'
    : !this.voice() ? '기기에 설치된 한국어 음성을 찾지 못했어요. 운영체제의 한국어 음성을 설치한 뒤 다시 확인해 주세요.' : null);
  connect() { this.refreshVoices(); return this.driver.onVoicesChanged(this.refreshVoices); }
  private enabled(speaker: Speaker) { return !this.suspended && dialogueVolume(this.settings, speaker) > 0; }
  setSuspended = (value: boolean) => {
    if (this.suspended === value) return;
    this.suspended = value;
    if (value) this.stop(); else { this.publish(); this.pump(); }
  };
  updateSettings(settings: VoicePreferences) {
    const speaker = this.current?.speaker;
    const previousVolume = speaker ? dialogueVolume(this.settings, speaker) : 0;
    this.settings = { ...settings }; this.queue = this.queue.filter(item => this.enabled(item.speaker));
    if (this.blocked && !this.enabled(this.blocked.speaker)) this.blocked = null;
    if (speaker) {
      const volume = dialogueVolume(this.settings, speaker);
      if (!this.enabled(speaker)) this.cancelCurrent();
      else if (volume !== previousVolume) this.driver.setVolume?.(volume);
    }
    this.publish(); this.pump();
  }
  consume(context: string, messages: readonly GameMessage[], historical = false) {
    if (context !== this.context) { this.stop(); this.context = context; }
    for (const message of messages) {
      const id = this.context.split('|')[0] + ':' + message.message_id;
      if (this.seen.has(id)) continue;
      this.seen.add(id);
      if (!historical && this.enabled(message.speaker)) this.queue.push({ messageId: message.message_id, context, speaker: message.speaker, text: message.content });
    }
    // Bound this in-memory dedupe index; historical messages are never fed from LOG.
    if (this.seen.size > 10000) this.seen = new Set([...this.seen].slice(-5000));
    this.publish(); this.pump();
  }
  replay(context: string, message: GameMessage) {
    if (!this.enabled(message.speaker)) return;
    this.consume(context, [message], true);
    if (this.current?.messageId === message.message_id || this.queue.some(item => item.messageId === message.message_id)) return;
    this.queue.push({ messageId: message.message_id, text: message.content, speaker: message.speaker, context });
    this.publish(); this.pump();
  }
  preview = () => this.enqueuePreview('preview', '안녕하세요. 듀오링크 한국어 음성 확인입니다.');
  previewNpc = () => this.enqueuePreview('npc-preview', '안녕하세요. 한서윤이에요. 우리 이야기, 같이 시작해 볼까요?');
  previewPlayer = () => this.enqueuePreview('player-preview', '안녕하세요. 이 목소리로 듀오링크에서 이야기할게요.', 'PLAYER');
  retryBlocked = () => {
    const item = this.blocked;
    if (!item || this.current || !this.enabled(item.speaker)) return;
    this.queue.unshift(item);
    this.pump();
  };
  private enqueuePreview(messageId: string, text: string, speaker: Speaker = 'CHARACTER') {
    if (!this.enabled(speaker)) {
      const label = speaker === 'PLAYER' ? '플레이어' : 'NPC';
      this.publish(`미리듣기는 마스터·${label} 음량을 올리고 ${label} 음성을 켠 뒤 사용할 수 있습니다.`);
      return;
    }
    if (this.current?.messageId === messageId || this.queue.some(item => item.messageId === messageId)) return;
    this.queue.push({ messageId, text, speaker, context: this.context });
    this.publish(); this.pump();
  }
  private cancelCurrent() {
    this.generation++; clearTimeout(this.timer); this.current = null; this.playing = false;
    try { this.driver.cancel(); } catch { /* Text remains usable even when the browser voice engine fails. */ }
  }
  stop = () => { this.queue = []; this.blocked = null; this.cancelCurrent(); this.publish(); };
  stopSpeaker = (speaker: Speaker) => {
    this.queue = this.queue.filter(item => item.speaker !== speaker);
    if (this.blocked?.speaker === speaker) this.blocked = null;
    if (this.current?.speaker === speaker) this.cancelCurrent();
    this.publish(); this.pump();
  };
  private pump() {
    if (this.current || !this.queue.length) return;
    const voice = this.voice();
    if (!voice) { this.queue = []; this.refreshVoices(); return; }
    const item = this.queue.shift()!;
    if (item.context !== this.context || !this.enabled(item.speaker)) { this.pump(); return; }
    this.blocked = null;
    const generation = this.generation; this.current = item; this.publish(null);
    const valid = () => this.generation === generation && this.current === item;
    const finish = (error?: string, notice?: string) => {
      if (!valid()) return;
      clearTimeout(this.timer); this.current = null; this.playing = false;
      if (error) {
        this.queue = []; this.generation++;
        if (error === 'not-allowed') this.blocked = item;
        try { this.driver.cancel(); } catch { /* Failure is surfaced below. */ }
        this.publish(notice ?? (error === 'not-allowed' ? '브라우저가 자동재생을 차단했어요.'
          : error === 'heroine-playback-failed' ? '한서윤 V2 음성을 재생하지 못했어요. 로컬 음성 서버를 확인해 주세요.'
          : '음성을 재생하지 못했어요. 텍스트로 계속하거나 음성 설정에서 다시 확인해 주세요.'));
      } else { this.publish(); this.pump(); }
    };
    const speechContext = { messageId: item.messageId, sessionId: item.context.split('|')[0], contextId: item.context.split('|')[1] ?? '', speaker: item.speaker };
    this.timer = setTimeout(() => finish('start-timeout'), this.driver.prepareTimeoutMs?.(speechContext) ?? this.driver.startTimeoutMs ?? 10000);
    try {
      this.driver.setVolume?.(dialogueVolume(this.settings, item.speaker));
      this.driver.speak(item.text, voice, { start: notice => {
        if (!valid()) return;
        clearTimeout(this.timer); this.timer = setTimeout(() => finish('speech-timeout'), 180000);
        this.playing = true;
        this.publish(notice);
      }, end: () => finish(), error: (code, notice) => finish(code, notice) }, speechContext);
    } catch { finish('speech-failed'); }
  }
}
