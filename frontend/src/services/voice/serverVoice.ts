import { z } from 'zod';
import { identifier } from '../../types/scene';
import { firebaseAuth, firebaseRequest } from '../firebaseAuth';
import { ReviewError } from '../review';
import type { SpeechContext } from './browserSpeech';

export const serverProfileSchema = z.object({ profile_id: identifier, sample_id: identifier, version: z.number().int().positive(), status: z.literal('REGISTERED'),
  consent_version: z.literal('server-voice-v1'), consent_at: z.number(), seconds: z.number().min(5).max(60) });
export type ServerVoiceProfile = z.infer<typeof serverProfileSchema>;
export interface ServerVoiceStatus { profile: ServerVoiceProfile | null; revision: number; engine_configured: boolean }
export interface VoiceClient {
  current(signal?: AbortSignal): Promise<ServerVoiceStatus>;
  register(requestId: string, sampleId: string, expectedRevision: number, wav: Blob, referenceText: string, signal: AbortSignal): Promise<ServerVoiceProfile>;
  remove(profile: ServerVoiceProfile): Promise<void>;
  synthesize(profile: ServerVoiceProfile, text: string, context: SpeechContext, signal: AbortSignal): Promise<Blob>;
}

function sleep(ms: number, signal: AbortSignal) {
  return new Promise<void>((resolve, reject) => {
    signal.throwIfAborted();
    const cancel = () => { clearTimeout(timer); signal.removeEventListener('abort', cancel); reject(new Error('VOICE_CANCELLED')); };
    const timer = setTimeout(() => { signal.removeEventListener('abort', cancel); resolve(); }, ms);
    signal.addEventListener('abort', cancel, { once: true });
  });
}

export function createFirebaseVoiceClient(uid: string): VoiceClient {
  const user = firebaseAuth().currentUser;
  const identity = () => { if (!user || user.uid !== uid || firebaseAuth().currentUser !== user) throw new ReviewError('UNAUTHORIZED'); };
  async function request(path: string, method: string, body?: unknown, signal?: AbortSignal) {
    identity(); const response = await firebaseRequest('/api/voice' + path, method, body, { user: user!, signal }); identity(); return response;
  }
  return {
    async current(signal) {
      return z.object({ profile: serverProfileSchema.nullable(), revision: z.number().int().nonnegative(), engine_configured: z.boolean() }).parse(await (await request('/profile', 'GET', undefined, signal)).json());
    },
    async register(requestId, sampleId, expectedRevision, wav, referenceText, signal) {
      if (wav.size > 10 * 1024 * 1024) throw new Error('VOICE_BYTES_LIMIT');
      const bytes = new Uint8Array(await wav.arrayBuffer()); signal.throwIfAborted();
      let binary = ''; for (let offset = 0; offset < bytes.length; offset += 16384) binary += String.fromCharCode(...bytes.subarray(offset, offset + 16384));
      return serverProfileSchema.parse(await (await request('/profile', 'POST', { request_id: requestId, sample_id: sampleId, expected_revision: expectedRevision, consent_version: 'server-voice-v1',
        server_storage_and_synthesis_consent: true, audio_base64: btoa(binary), reference_text: referenceText }, signal)).json());
    },
    async remove(profile) { await request('/profiles/' + profile.profile_id + '/delete', 'POST', { expected_version: profile.version }); },
    async synthesize(profile, text, context, signal) {
      const requestId = 'voice_' + crypto.randomUUID().replaceAll('-', '');
      let succeeded = false;
      const cancel = () => { void request('/requests/cancel', 'POST', { request_id: requestId }).catch(() => {}); };
      signal.addEventListener('abort', cancel, { once: true });
      try {
        signal.throwIfAborted();
        const schema = z.object({ job_id: identifier, status: z.enum(['QUEUED','RUNNING','SUCCEEDED','FAILED','CANCELLED','TIMED_OUT']),
          profile_id: identifier, profile_version: z.number(), session_id: identifier, context_id: identifier, message_id: identifier });
        const decode = (value: unknown) => {
          const result = schema.parse(value);
          if (result.profile_id !== profile.profile_id || result.profile_version !== profile.version || result.session_id !== context.sessionId || result.context_id !== context.contextId || result.message_id !== context.messageId) throw new Error('VOICE_CONTEXT_CHANGED');
          return result;
        };
        let job = decode(await (await request('/synthesis', 'POST', { request_id: requestId, profile_id: profile.profile_id, profile_version: profile.version,
          session_id: context.sessionId, context_id: context.contextId, message_id: context.messageId, text, source: 'DEVELOPMENT_CONFIRMED' }, signal)).json());
        const deadline = Date.now() + 85_000;
        while (job.status === 'QUEUED' || job.status === 'RUNNING') {
          if (Date.now() >= deadline) throw new Error('VOICE_TIMEOUT');
          await sleep(500, signal);
          const next = decode(await (await request('/jobs/' + job.job_id, 'GET', undefined, signal)).json());
          if (next.job_id !== job.job_id) throw new Error('VOICE_JOB_CHANGED'); job = next;
        }
        if (job.status !== 'SUCCEEDED') throw new Error('VOICE_SYNTHESIS_FAILED');
        const response = await request('/jobs/' + job.job_id + '/content', 'GET', undefined, signal);
        if (response.headers.get('Content-Type')?.split(';')[0] !== 'audio/wav') throw new Error('VOICE_CONTENT_INVALID');
        const blob = await response.blob(); signal.throwIfAborted(); identity();
        if (!blob.size || blob.size > 10 * 1024 * 1024) throw new Error('VOICE_BYTES_LIMIT');
        succeeded = true; return blob;
      } finally { signal.removeEventListener('abort', cancel); if (!succeeded) cancel(); }
    },
  };
}

/** Only called by an explicit server-registration click, never while loading IndexedDB. */
export async function recordingToWav(blob: Blob): Promise<Blob> {
  if (!blob.size || blob.size > 10 * 1024 * 1024) throw new Error('VOICE_BYTES_LIMIT');
  const context = new AudioContext();
  try {
    const decoded = await context.decodeAudioData(await blob.arrayBuffer());
    if (decoded.duration < 5 || decoded.duration > 60 || decoded.numberOfChannels > 2) throw new Error('VOICE_DURATION_LIMIT');
    const rate = 24000, frames = Math.floor(decoded.duration * rate);
    const offline = new OfflineAudioContext(1, frames, rate), source = offline.createBufferSource();
    source.buffer = decoded; source.connect(offline.destination); source.start();
    const samples = (await offline.startRendering()).getChannelData(0);
    const buffer = new ArrayBuffer(44 + samples.length * 2), view = new DataView(buffer);
    const ascii = (offset: number, text: string) => [...text].forEach((char, i) => view.setUint8(offset + i, char.charCodeAt(0)));
    ascii(0, 'RIFF'); view.setUint32(4, buffer.byteLength - 8, true); ascii(8, 'WAVE'); ascii(12, 'fmt '); view.setUint32(16, 16, true);
    view.setUint16(20, 1, true); view.setUint16(22, 1, true); view.setUint32(24, rate, true); view.setUint32(28, rate * 2, true);
    view.setUint16(32, 2, true); view.setUint16(34, 16, true); ascii(36, 'data'); view.setUint32(40, samples.length * 2, true);
    samples.forEach((sample, i) => view.setInt16(44 + i * 2, Math.round(Math.max(-1, Math.min(1, sample)) * (sample < 0 ? 32768 : 32767)), true));
    return new Blob([buffer], { type: 'audio/wav' });
  } finally { await context.close(); }
}
