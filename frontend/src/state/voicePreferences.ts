export interface VoicePreferences { master_volume: number; player_enabled: boolean; player_volume: number; npc_enabled: boolean; npc_volume: number }
export const defaultVoicePreferences: VoicePreferences = { master_volume: 0, player_enabled: true, player_volume: 100, npc_enabled: true, npc_volume: 100 };

export function dialogueVolume(settings: VoicePreferences, speaker: 'PLAYER' | 'CHARACTER') {
  const player = speaker === 'PLAYER';
  const enabled = player ? settings.player_enabled : settings.npc_enabled;
  const volume = player ? settings.player_volume : settings.npc_volume;
  return enabled ? settings.master_volume * volume / 10_000 : 0;
}

function isVolume(value: unknown): value is number {
  return typeof value === 'number' && Number.isInteger(value) && value >= 0 && value <= 100;
}
const standardKey = 'duolink.voice-preferences.v1';
export class VoicePreferencesStore {
  private value: VoicePreferences = { ...defaultVoicePreferences };
  private listeners = new Set<() => void>();
  notice: string | null = null;
  private readonly key: string;
  constructor(private readonly storage?: Storage, scope: 'standard' | 'final-story' = 'standard') {
    const finalStory = scope === 'final-story';
    this.key = finalStory ? 'duolink.final-story.voice-preferences.v1' : standardKey;
    if (finalStory) {
      this.value.master_volume = 100;
      this.value.player_enabled = false;
    }
    try {
      const saved = storage?.getItem(this.key);
      const raw = saved ?? (finalStory ? storage?.getItem(standardKey) : undefined);
      if (raw) {
        const value: unknown = JSON.parse(raw);
        if (!value || typeof value !== 'object') throw new Error('INVALID_VOICE_PREFERENCES');
        const {master_volume, master_enabled, player_enabled, player_volume = 100, npc_enabled, npc_volume = 100} = value as Record<string, unknown>;
        const volume = master_volume ?? (typeof master_enabled === 'boolean' ? (master_enabled ? 100 : 0) : undefined);
        if (!isVolume(volume) || !isVolume(player_volume) || !isVolume(npc_volume)
          || typeof player_enabled !== 'boolean' || typeof npc_enabled !== 'boolean') throw new Error('INVALID_VOICE_PREFERENCES');
        this.value = {master_volume: volume, player_enabled, player_volume, npc_enabled, npc_volume};
        // The previous default was on, so follow only explicit final-story player choices.
        if (finalStory && saved == null) this.value.player_enabled = false;
      }
      if (!storage) this.notice = '음성 설정을 저장할 수 없어 이번 화면에서만 적용됩니다.';
    } catch { this.notice = '저장된 음성 설정을 읽지 못해 기본 설정을 사용합니다.'; }
  }
  getSnapshot = () => this.value;
  subscribe = (listener: () => void) => { this.listeners.add(listener); return () => { this.listeners.delete(listener); }; };
  set<K extends keyof VoicePreferences>(key: K, value: VoicePreferences[K]) {
    this.value = { ...this.value, [key]: value };
    try { this.storage?.setItem(this.key, JSON.stringify(this.value)); if (this.storage) this.notice = null; }
    catch { this.notice = '음성 설정을 저장하지 못했어요. 현재 설정은 이번 화면에서 유지됩니다.'; }
    this.listeners.forEach(listener => listener());
  }
}
