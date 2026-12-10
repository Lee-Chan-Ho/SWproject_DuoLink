import type { SpeechCallbacks, SpeechContext, SpeechDriver, VoiceOption } from './browserSpeech';
import type { ServerVoiceProfile } from './serverVoice';

export interface SynthesisClient<Profile> {
  synthesize(profile: Profile, text: string, context: SpeechContext, signal: AbortSignal): Promise<Blob>;
  synthesizeHeroine?(context: SpeechContext, signal: AbortSignal): Promise<Blob>;
  synthesizeHeroinePreview?(context: SpeechContext, signal: AbortSignal): Promise<Blob>;
}

/** Both browser speech and cloned audio occupy the controller's ONE active item. */
export class CloningSpeechDriver<Profile = ServerVoiceProfile> implements SpeechDriver {
  prepareTimeoutMs(context: SpeechContext) {
    return this.heroineSynthesis(context) || (this.enabled && this.profile && context.speaker === 'PLAYER') ? 90_000 : 10_000;
  }
  private profile: Profile | null = null;
  private enabled = false;
  private heroineEnabled = false;
  private generation = 0;
  private pending: AbortController | null = null;
  private audio: HTMLAudioElement | null = null;
  private url: string | null = null;
  private blockedHeroine: { context: SpeechContext; blob: Blob } | null = null;
  private volume = 1;
  private timer: ReturnType<typeof setTimeout> | undefined;
  constructor(private readonly fallback: SpeechDriver, private readonly client: SynthesisClient<Profile>,
    private readonly createAudio = () => new Audio()) {}
  get supported() { return true; }
  configure(profile: Profile | null, enabled: boolean, heroineEnabled = false) {
    this.profile = profile;
    this.enabled = enabled;
    this.heroineEnabled = heroineEnabled;
  }
  private heroineSynthesis(context?: SpeechContext) {
    if (!this.heroineEnabled || context?.speaker !== 'CHARACTER') return;
    if (context.messageId === 'npc-preview') return this.client.synthesizeHeroinePreview;
    if (context.contextId && context.sessionId && context.messageId !== 'preview') return this.client.synthesizeHeroine;
  }
  voices() {
    const voices = [...this.fallback.voices()];
    if (this.enabled && this.profile) voices.push({ id: 'duolink-clone', name: '내 등록 음성', lang: 'ko-KR', local: true });
    if (this.heroineEnabled) voices.push({ id: 'duolink-heroine', name: '한서윤 음성', lang: 'ko-KR', local: true });
    return voices;
  }
  onVoicesChanged(listener: () => void) { return this.fallback.onVoicesChanged(listener); }
  setVolume(volume: number) {
    this.volume = volume;
    this.fallback.setVolume?.(volume);
    if (this.audio) this.audio.volume = volume;
  }
  private cleanAudio() {
    if (this.audio) { this.audio.onplaying = this.audio.onended = this.audio.onerror = null; this.audio.pause(); this.audio.removeAttribute('src'); this.audio.load(); this.audio = null; }
    if (this.url) { URL.revokeObjectURL(this.url); this.url = null; }
  }
  cancel() {
    this.generation++; clearTimeout(this.timer); this.pending?.abort(); this.pending = null;
    this.blockedHeroine = null;
    this.cleanAudio(); this.fallback.cancel();
  }
  speak(text: string, voice: VoiceOption, callbacks: SpeechCallbacks, context?: SpeechContext) {
    const generation = ++this.generation, profile = this.profile;
    const valid = () => this.generation === generation;
    const browser = (notice?: string) => {
      if (!valid()) return;
      clearTimeout(this.timer); this.cleanAudio();
      const selected = this.fallback.voices().find(item => /^ko(?:-|_|$)/i.test(item.lang) && item.local);
      if (!selected) { callbacks.error('voice-unavailable'); return; }
      this.fallback.speak(text, selected, { start: () => { if (valid()) callbacks.start(notice); }, end: () => { if (valid()) callbacks.end(); }, error: code => { if (valid()) callbacks.error(code); } }, context);
    };
    const heroine = this.heroineSynthesis(context);
    const player = this.enabled && profile && context?.speaker === 'PLAYER'
      && (context.messageId === 'player-preview' || (context.contextId && context.sessionId));
    if (!context || (!heroine && !player)) {
      if (context?.speaker === 'CHARACTER' && this.client.synthesizeHeroine && !this.heroineEnabled && context.messageId !== 'preview') {
        browser('한서윤 V2 실시간 합성이 연결되지 않아 기본 한국어 음성으로 재생해요.');
      } else if (voice.id === 'duolink-clone' || voice.id === 'duolink-heroine') browser();
      else this.fallback.speak(text, voice, callbacks, context);
      return;
    }
    const abort = new AbortController(); this.pending = abort;
    const retry = this.blockedHeroine;
    this.blockedHeroine = null;
    let generated: Blob | null = null;
    let settled = false, started = false;
    const fail = (cause?: unknown) => {
      if (!valid() || settled) return;
      settled = true; clearTimeout(this.timer); abort.abort(); this.pending = null;
      if (heroine) {
        if (cause instanceof Error && cause.name === 'HeroineVoiceUnavailable') { browser(cause.message); return; }
        const code = cause instanceof DOMException && cause.name === 'NotAllowedError' ? 'not-allowed' : 'heroine-playback-failed';
        this.cleanAudio();
        callbacks.error(code, cause instanceof Error && cause.name === 'HeroineVoiceError' ? cause.message : undefined);
        // Keep only a blocked clip so the next click can start playback synchronously without re-synthesizing.
        if (code === 'not-allowed' && generated) this.blockedHeroine = { context, blob: generated };
      } else if (started) { this.cleanAudio(); callbacks.error('voice-playback-failed'); }
      else browser();
    };
    this.timer = setTimeout(fail, 70_000);
    const play = (blob: Blob) => {
      if (!valid() || settled) return;
      generated = blob;
      const audio = this.createAudio(); this.audio = audio;
      audio.volume = this.volume;
      this.url = URL.createObjectURL(blob); audio.src = this.url;
      audio.onplaying = () => { if (!valid() || settled) return; started = true; clearTimeout(this.timer); callbacks.start(); };
      audio.onended = () => { if (!valid() || settled) return; settled = true; clearTimeout(this.timer); this.pending = null; this.cleanAudio(); callbacks.end(); };
      audio.onerror = fail;
      void audio.play().catch(fail);
    };
    if (heroine && retry?.context.messageId === context.messageId && retry.context.sessionId === context.sessionId
      && retry.context.contextId === context.contextId) {
      play(retry.blob);
      return;
    }
    const wav = heroine ? heroine(context, abort.signal) : this.client.synthesize(profile!, text, context, abort.signal);
    void wav.then(play).catch(fail);
  }
}
