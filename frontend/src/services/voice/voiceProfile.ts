export interface VoiceProfile {
  blob: Blob;
  duration: number;
  createdAt: number;
  consentVersion: 'local-voice-v1';
  useRequested: boolean;
}
export interface VoiceProfilePersistence {
  load(owner: string): Promise<VoiceProfile | null>;
  save(owner: string, profile: VoiceProfile): Promise<void>;
  remove(owner: string): Promise<void>;
}
export const MIN_RECORDING_SECONDS = 5;
export const MAX_RECORDING_SECONDS = 60;
export const MAX_RECORDING_BYTES = 10 * 1024 * 1024;
export function validVoiceProfile(value: unknown): value is VoiceProfile {
  if (!value || typeof value !== 'object') return false;
  const item = value as VoiceProfile;
  return item.blob instanceof Blob && item.blob.size > 0 && item.blob.size <= MAX_RECORDING_BYTES
    && Number.isFinite(item.duration) && item.duration >= MIN_RECORDING_SECONDS && item.duration <= MAX_RECORDING_SECONDS + 1
    && Number.isFinite(item.createdAt) && item.consentVersion === 'local-voice-v1' && typeof item.useRequested === 'boolean';
}

async function database() {
  if (!globalThis.indexedDB) throw new Error('VOICE_STORAGE_UNAVAILABLE');
  return new Promise<IDBDatabase>((resolve, reject) => {
    const request = indexedDB.open('duolink-local-voice-v1', 1);
    let settled = false;
    request.onupgradeneeded = () => { if (!request.result.objectStoreNames.contains('profiles')) request.result.createObjectStore('profiles'); };
    request.onerror = () => { settled = true; reject(new Error('VOICE_STORAGE_UNAVAILABLE')); };
    request.onblocked = () => { settled = true; reject(new Error('VOICE_STORAGE_BLOCKED')); };
    request.onsuccess = () => { if (settled) request.result.close(); else { settled = true; resolve(request.result); } };
  });
}
async function transaction<T>(mode: IDBTransactionMode, operation: (store: IDBObjectStore) => IDBRequest<T>): Promise<T> {
  const db = await database();
  try {
    return await new Promise<T>((resolve, reject) => {
      const tx = db.transaction('profiles', mode);
      const request = operation(tx.objectStore('profiles'));
      tx.oncomplete = () => resolve(request.result);
      tx.onerror = tx.onabort = () => reject(new Error('VOICE_STORAGE_FAILED'));
    });
  } finally { db.close(); }
}
export const localVoiceProfiles: VoiceProfilePersistence = {
  async load(owner) {
    // Keep withdrawal fail-closed even if an earlier IndexedDB deletion failed.
    if (localStorage.getItem('duolink.voice-revoked.' + owner) === '1') {
      await transaction('readwrite', store => store.delete(owner)); localStorage.removeItem('duolink.voice-revoked.' + owner); return null;
    }
    const value: unknown = await transaction('readonly', store => store.get(owner)); return validVoiceProfile(value) ? value : null;
  },
  async save(owner, profile) {
    if (!validVoiceProfile(profile)) throw new Error('INVALID_VOICE_PROFILE');
    await transaction('readwrite', store => store.put(profile, owner)); localStorage.removeItem('duolink.voice-revoked.' + owner);
  },
  async remove(owner) {
    try { localStorage.setItem('duolink.voice-revoked.' + owner, '1'); } catch { /* load also fails closed if localStorage is unavailable. */ }
    await transaction('readwrite', store => store.delete(owner));
    try { localStorage.removeItem('duolink.voice-revoked.' + owner); } catch { /* A retained flag safely retries deletion on next load. */ }
  },
};
