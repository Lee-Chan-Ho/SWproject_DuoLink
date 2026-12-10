export interface VoiceOption { id: string; name: string; lang: string; local: boolean }
export interface SpeechContext { messageId: string; sessionId: string; contextId: string; speaker: 'PLAYER' | 'CHARACTER' }
export interface SpeechCallbacks { start(notice?: string): void; end(): void; error(code: string, notice?: string): void }
export interface SpeechDriver {
  readonly supported: boolean;
  voices(): VoiceOption[];
  onVoicesChanged(listener: () => void): () => void;
  readonly startTimeoutMs?: number;
  prepareTimeoutMs?(context: SpeechContext): number;
  setVolume?(volume: number): void;
  speak(text: string, voice: VoiceOption, callbacks: SpeechCallbacks, context?: SpeechContext): void;
  cancel(): void;
}
export class BrowserSpeechDriver implements SpeechDriver {
  readonly supported = typeof window !== 'undefined' && 'speechSynthesis' in window && typeof SpeechSynthesisUtterance !== 'undefined';
  private utterance: SpeechSynthesisUtterance | null = null;
  private volume = 1;
  setVolume(volume: number) {
    this.volume = volume;
    if (this.utterance) this.utterance.volume = volume;
  }
  voices() {
    try { return this.supported ? window.speechSynthesis.getVoices().map(voice => ({ id: voice.voiceURI, name: voice.name, lang: voice.lang, local: voice.localService })) : []; }
    catch { return []; }
  }
  onVoicesChanged(listener: () => void) {
    if (!this.supported) return () => {};
    window.speechSynthesis.addEventListener('voiceschanged', listener);
    return () => window.speechSynthesis.removeEventListener('voiceschanged', listener);
  }
  speak(text: string, voice: VoiceOption, callbacks: { start(): void; end(): void; error(code: string): void }) {
    const selected = window.speechSynthesis.getVoices().find(item => item.voiceURI === voice.id);
    if (!selected) { callbacks.error('voice-unavailable'); return; }
    const utterance = new SpeechSynthesisUtterance(text);
    utterance.voice = selected; utterance.lang = 'ko-KR'; utterance.rate = 1; utterance.volume = this.volume;
    utterance.onstart = callbacks.start;
    utterance.onend = () => { if (this.utterance === utterance) this.utterance = null; callbacks.end(); };
    utterance.onerror = event => { if (this.utterance === utterance) this.utterance = null; callbacks.error(event.error); };
    this.utterance = utterance; window.speechSynthesis.speak(utterance);
  }
  cancel() { if (this.supported) window.speechSynthesis.cancel(); this.utterance = null; }
}
