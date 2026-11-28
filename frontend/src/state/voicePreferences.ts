export interface VoicePreferences { master_enabled: boolean; player_enabled: boolean; npc_enabled: boolean }
export const defaultVoicePreferences: VoicePreferences = { master_enabled: false, player_enabled: true, npc_enabled: true };
export class VoicePreferencesStore {
  private value: VoicePreferences = { ...defaultVoicePreferences };
  private listeners = new Set<() => void>();
  notice: string | null = null;
  private key = 'duolink.voice-preferences.v1';
  constructor(private readonly storage?: Storage) {
    try {
      const raw = storage?.getItem(this.key);
      if (raw) {
        const value: unknown = JSON.parse(raw);
        if (!value || typeof value !== 'object' || !Object.keys(defaultVoicePreferences).every(key => typeof (value as Record<string,unknown>)[key] === 'boolean'))
          throw new Error('INVALID_VOICE_PREFERENCES');
        this.value = Object.fromEntries(Object.keys(defaultVoicePreferences).map(key => [key, (value as Record<string,unknown>)[key]])) as unknown as VoicePreferences;
      }
      if (!storage) this.notice = '음성 설정을 저장할 수 없어 이번 화면에서만 적용됩니다.';
    } catch { this.notice = '저장된 음성 설정을 읽지 못해 기본 설정을 사용합니다.'; }
  }
  getSnapshot = () => this.value;
  subscribe = (listener: () => void) => { this.listeners.add(listener); return () => { this.listeners.delete(listener); }; };
  set(key: keyof VoicePreferences, value: boolean) {
    this.value = { ...this.value, [key]: value };
    try { this.storage?.setItem(this.key, JSON.stringify(this.value)); if (this.storage) this.notice = null; }
    catch { this.notice = '음성 설정을 저장하지 못했어요. 현재 설정은 이번 화면에서 유지됩니다.'; }
    this.listeners.forEach(listener => listener());
  }
}
