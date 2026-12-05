import type { SpeechCallbacks, SpeechContext, SpeechDriver, VoiceOption } from './browserSpeech';
import type { ServerVoiceProfile } from './serverVoice';

export interface SynthesisClient<Profile> {
  synthesize(profile: Profile, text: string, context: SpeechContext, signal: AbortSignal): Promise<Blob>;
}

/** Both browser speech and cloned audio occupy the controller's ONE active item. */
export class CloningSpeechDriver<Profile = ServerVoiceProfile> implements SpeechDriver {
  prepareTimeoutMs(context: SpeechContext) { return this.enabled && this.profile && context.speaker === 'PLAYER' ? 90_000 : 10_000; }
  private profile: Profile | null = null;
  private enabled = false;
  private generation = 0;
  private pending: AbortController | null = null;
  private audio: HTMLAudioElement | null = null;
  private url: string | null = null;
  private timer: ReturnType<typeof setTimeout> | undefined;
  constructor(private readonly fallback: SpeechDriver, private readonly client: SynthesisClient<Profile>,
    private readonly createAudio = () => new Audio()) {}
  get supported() { return true; }
  configure(profile: Profile | null, enabled: boolean) { this.profile = profile; this.enabled = enabled; }
  voices() {
    const voices = this.fallback.voices();
    return this.enabled && this.profile ? [...voices, { id: 'duolink-clone', name: '내 등록 음성', lang: 'ko-KR', local: true }] : voices;
  }
  onVoicesChanged(listener: () => void) { return this.fallback.onVoicesChanged(listener); }
  private cleanAudio() {
    if (this.audio) { this.audio.onplaying = this.audio.onended = this.audio.onerror = null; this.audio.pause(); this.audio.removeAttribute('src'); this.audio.load(); this.audio = null; }
    if (this.url) { URL.revokeObjectURL(this.url); this.url = null; }
  }
  cancel() {
    this.generation++; clearTimeout(this.timer); this.pending?.abort(); this.pending = null;
    this.cleanAudio(); this.fallback.cancel();
  }
  speak(text: string, voice: VoiceOption, callbacks: SpeechCallbacks, context?: SpeechContext) {
    const generation = ++this.generation, profile = this.profile;
    const valid = () => this.generation === generation;
    const browser = () => {
      if (!valid()) return;
      clearTimeout(this.timer); this.cleanAudio();
      const selected = this.fallback.voices().find(item => /^ko(?:-|_|$)/i.test(item.lang) && item.local);
      if (!this.fallback.supported || !selected) { callbacks.error('voice-unavailable'); return; }
      this.fallback.speak(text, selected, { start: () => { if (valid()) callbacks.start(); }, end: () => { if (valid()) callbacks.end(); }, error: code => { if (valid()) callbacks.error(code); } }, context);
    };
    if (!this.enabled || !profile || context?.speaker !== 'PLAYER' || !context.contextId || !context.sessionId) {
      // NPC and preview speech always retain the browser policy.
      if (voice.id !== 'duolink-clone') this.fallback.speak(text, voice, callbacks, context); else browser();
      return;
    }
    const abort = new AbortController(); this.pending = abort;
    let settled = false, started = false;
    const fail = () => {
      if (!valid() || settled) return;
      settled = true; clearTimeout(this.timer); abort.abort(); this.pending = null;
      if (started) { this.cleanAudio(); callbacks.error('voice-playback-failed'); } else browser();
    };
    this.timer = setTimeout(fail, 70_000);
    void this.client.synthesize(profile, text, context, abort.signal).then(blob => {
      if (!valid() || settled) return;
      const audio = this.createAudio(); this.audio = audio;
      this.url = URL.createObjectURL(blob); audio.src = this.url;
      audio.onplaying = () => { if (!valid() || settled) return; started = true; clearTimeout(this.timer); callbacks.start(); };
      audio.onended = () => { if (!valid() || settled) return; settled = true; clearTimeout(this.timer); this.pending = null; this.cleanAudio(); callbacks.end(); };
      audio.onerror = fail;
      void audio.play().catch(fail);
    }).catch(fail);
  }
}
