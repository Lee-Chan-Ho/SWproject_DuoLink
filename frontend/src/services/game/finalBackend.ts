import { z } from 'zod';
import {timelinePageSchema} from '../../types/finalTimeline';
import { BackendGameApi } from './backend';
import { finalSnapshotSchema,playerProfileSchema,profileResultSchema,type PlayerProfile } from '../../types/finalGame';
import { GameApiError } from './api';
import { recordingToWav } from '../voice/serverVoice';
import type { SpeechContext } from '../voice/browserSpeech';
const finalVoicePublicMessages = new Set([
 '같은 게임 화면에서만 음성을 요청할 수 있어요.',
 '한서윤 음성을 사용할 수 없어요.',
 '한서윤 V2 음성 생성 시간이 초과됐어요. 잠시 뒤 다시 시도해 주세요.',
 '로컬 서버에서 한서윤 V2 음성을 만들지 못했어요.',
 '같은 로컬 게임 화면에서만 음성 복제를 사용할 수 있어요.',
 '녹음 또는 대사 형식을 확인해 주세요.',
 '녹음 파일이 너무 커요.',
 '녹음이 너무 작거나 길이가 맞지 않습니다. 조용한 곳에서 5~60초 분량으로 다시 녹음해 주세요.',
 '다른 음성을 만들고 있어요. 잠시 뒤에 다시 시도해 주세요.',
 '로컬 음성 모델이 아직 연결되지 않았어요.',
 '로컬 음성 합성에 실패했어요. 잠시 뒤 다시 시도해 주세요.',
 '한서윤 음성 모델이 아직 연결되지 않았어요.',
 '한서윤 음성을 만들지 못했어요. 잠시 뒤 다시 시도해 주세요.',
 '현재 장면을 다시 확인해 주세요.',
 '현재 장면의 플레이어 대사를 찾을 수 없어요.',
 '현재 장면의 한서윤 대사를 찾을 수 없어요.',
]);
export type FinalVoiceSample = {profile_id: string; version: number; sessionId: string; blob: Blob; transcript: string};
const profileRequestSchema = z.strictObject({
 request_id: z.string().regex(/^[A-Za-z0-9_-]{1,64}$/),
 expected_state_version: z.number().int().nonnegative(),
 profile: playerProfileSchema,
});
const artworkSlots = ['background', 'character', 'cg', 'epilogue'] as const;
export type ArtworkSlot = typeof artworkSlots[number];
const artworkSchema = z.strictObject({
 slots: z.partialRecord(z.enum(artworkSlots), z.string()), pending: z.boolean().optional(),
});
const voiceStatusSchema = z.object({ available: z.boolean(), player_model: z.literal('v1').optional(),
 heroine_available: z.boolean().optional(), heroine_mode: z.enum(['v2','saved']).optional() });
export type FinalVoiceStatus = z.infer<typeof voiceStatusSchema>;

const suggestionAvailabilitySchema = z.strictObject({available: z.boolean()});

export const suggestionSchema = z.strictObject({
 state_version:z.number().int().nonnegative(),
 lines:z.array(z.string().trim().min(2).max(120)).length(3)
  .refine(lines=>new Set(lines).size===3),
});

/** Shared read-only validation for the API and optional Timeline LOG source. */
export function checkedTimelinePage(value:unknown,id:string,before?:number,version?:number) {
 if(before!==undefined&&(!Number.isSafeInteger(before)||before<0))
  throw new GameApiError('INVALID_CURSOR','기록 위치를 확인해 주세요.',false);
 const parsed=timelinePageSchema.safeParse(value);
 if(!parsed.success)throw new GameApiError('CONTRACT_MISMATCH','기록을 확인하지 못했어요.',false);
 const page=parsed.data;
 if(page.session_id!==id||!Number.isSafeInteger(page.state_version)||
    (version!==undefined&&page.state_version!==version))
  throw new GameApiError('CONTRACT_MISMATCH','기록을 확인하지 못했어요.',false);
 let previous=-1;
 for(const entry of page.entries) {
  if(!Number.isSafeInteger(entry.order)||entry.order<=previous||
     (before!==undefined&&entry.order>=before))
   throw new GameApiError('CONTRACT_MISMATCH','기록 순서를 확인하지 못했어요.',false);
  previous=entry.order;
 }
 // SQL returns ascending rows and uses the oldest returned order only if more exist.
 if(page.next_before!==null&&(!Number.isSafeInteger(page.next_before)||
    !page.entries.length||page.next_before!==page.entries[0].order||
    (before!==undefined&&page.next_before>=before)))
  throw new GameApiError('CONTRACT_MISMATCH','기록 위치를 확인하지 못했어요.',false);
 return page;
}

export class FinalBackendApi extends BackendGameApi {
 constructor(fetcher?: typeof fetch, private readonly scopedStorage?: Storage, turnTimeout?: number) {
  super(fetcher, scopedStorage, turnTimeout);
 }
 private get tabStorage() { return this.scopedStorage ?? sessionStorage; }

 async loadAccountSave() {
  const {session_id} = this.parse(z.strictObject({session_id: z.string().regex(/^[a-f0-9]{32}$/).nullable()}),
   await this.request('/account/game/latest'));
  if (!session_id) return;
  try { this.archive.read(session_id); }
  catch { this.archive.create(session_id, 'firebase-account'); }
  this.selectSession(session_id);
 }
 async voiceAvailable(id: string | null, signal: AbortSignal) {
  return (await this.voiceStatus(id, signal)).available;
 }

 async voiceStatus(id: string | null, signal: AbortSignal): Promise<FinalVoiceStatus> {
  const response = id ? await this.voiceRequest(id, {signal}) : await this.fetcher.call(globalThis, '/api/account/game/voice', {
   signal: AbortSignal.any([signal, AbortSignal.timeout(15_000)]), redirect: 'error', credentials: 'omit', cache: 'no-store',
  });
  if (!response.ok) throw new Error('음성 모델 연결을 확인하지 못했어요.');
  return this.parse(voiceStatusSchema, await response.json());
 }

 async heroineVoice(context: SpeechContext, signal: AbortSignal) {
  const response = await this.voiceRequest(context.sessionId, {
   method: 'POST', signal, headers: {'Content-Type': 'application/json'},
   body: JSON.stringify({speaker: 'CHARACTER', context_id: context.contextId, message_id: context.messageId}),
  });
  return this.voiceWav(response, true);
 }

 async heroineVoicePreview(signal: AbortSignal) {
  const response = await this.fetcher.call(globalThis, '/api/account/game/voice/npc-preview', {
   method: 'POST', headers: {'Content-Type': 'application/json'}, body: '{}',
   redirect: 'error', credentials: 'omit', cache: 'no-store', signal: AbortSignal.any([signal, AbortSignal.timeout(68_000)]),
  });
  return this.voiceWav(response, true);
 }

 async cloneVoice(sample: FinalVoiceSample, target: {preview: string} | SpeechContext, signal: AbortSignal) {
  if ('sessionId' in target && target.sessionId !== sample.sessionId) throw new Error('다른 세션의 녹음입니다.');
  const wav = await recordingToWav(sample.blob).catch(() => {
   throw new Error('녹음 파일을 읽지 못했어요. 5~60초 분량으로 다시 녹음해 주세요.');
  });
  const pcm = new Uint8Array(await wav.arrayBuffer());
  signal.throwIfAborted();
  const chunks = [];
  for (let offset = 0; offset < pcm.length; offset += 8192) {
   chunks.push(String.fromCharCode(...pcm.subarray(offset, offset + 8192)));
  }
  const speech = 'preview' in target ? target : {context_id: target.contextId, message_id: target.messageId};
  const init = {
   method: 'POST', signal, headers: {'Content-Type': 'application/json'},
   body: JSON.stringify({reference: btoa(chunks.join('')), transcript: sample.transcript, ...speech}),
  };
  const response = sample.sessionId ? await this.voiceRequest(sample.sessionId, init)
   : await this.fetcher.call(globalThis, '/api/account/game/voice/preview', {
    ...init, redirect: 'error', credentials: 'omit', cache: 'no-store', signal: AbortSignal.any([signal, AbortSignal.timeout(68_000)]),
   });
  return this.voiceWav(response);
 }

 private async voiceWav(response: Response, heroine = false) {
  if (!response.ok || response.headers.get('Content-Type') !== 'audio/wav') {
   const detail = await response.json().catch(() => null);
   const publicMessage = detail?.detail?.code === 'FINAL_VOICE' && typeof detail.detail.message === 'string'
    && finalVoicePublicMessages.has(detail.detail.message) ? detail.detail.message : undefined;
   if (heroine) {
    if ((response.status === 404 && detail?.detail?.code === 'FINAL_VOICE_CLIP_MISSING')
      || (response.status === 503 && detail?.detail?.code === 'FINAL_VOICE_V2_UNAVAILABLE')) {
     throw Object.assign(new Error('한서윤 V2 실시간 합성을 사용할 수 없어 기본 한국어 음성으로 재생해요.'), {name:'HeroineVoiceUnavailable'});
    }
    const message = publicMessage ?? (response.status === 401 ? '로그인 상태를 확인한 뒤 한서윤 V2 음성을 다시 재생해 주세요.'
     : response.status === 404 ? '현재 서버에서 한서윤 V2 음성 API를 찾지 못했어요.'
     : '한서윤 V2 음성을 서버에서 받지 못했어요. 로컬 음성 서버를 확인해 주세요.');
    const error = new Error(message);
    error.name = 'HeroineVoiceError';
    throw error;
   }
   throw new Error(publicMessage ?? '복제 음성을 만들지 못했어요. 다시 시도해 주세요.');
  }
  return response.blob();
 }

 private voiceRequest(id: string, init: RequestInit & {signal: AbortSignal}) {
  return this.fetcher.call(globalThis, `/api/sessions/${encodeURIComponent(id)}/final/voice`, {
   ...init, headers: {...init.headers, Authorization: 'Bearer ' + this.archive.read(id).session_token},
   redirect: 'error', credentials: 'omit', cache: 'no-store', signal: AbortSignal.any([init.signal, AbortSignal.timeout(68_000)]),
  });
 }

 private requestArtwork(id: string, context: string, signal: AbortSignal, slot?: ArtworkSlot) {
  const path = `/api/sessions/${encodeURIComponent(id)}/final/artwork/${encodeURIComponent(context)}`;
  return this.fetcher.call(globalThis, path + (slot ? `?slot=${slot}` : ''), {
   headers: {Authorization: 'Bearer ' + this.archive.read(id).session_token},
   redirect: 'error', credentials: 'omit', cache: 'no-store',
   signal: AbortSignal.any([signal, AbortSignal.timeout(15_000)]),
  });
 }

 async artworkManifest(id: string, context: string, signal: AbortSignal) {
  const response = await this.requestArtwork(id, context, signal);
  if (!response.ok) throw new Error('Artwork unavailable');
  return this.parse(artworkSchema, await response.json());
 }

 async artworkImage(id: string, context: string, signal: AbortSignal, slot: ArtworkSlot) {
  const response = await this.requestArtwork(id, context, signal, slot);
  if (response.ok && response.headers.get('Content-Type') === 'image/png') return response.blob();
  return null;
 }

 async createFinal(profile:PlayerProfile) {
  const created=await this.createSession('duolink_final',crypto.randomUUID(),playerProfileSchema.parse(profile));
  this.selectSession(created.session_id);return this.finalView(created.session_id);
 }
 async suggestionAvailability(id: string) {
  const result = this.parse(suggestionAvailabilitySchema,
   await this.request(`/sessions/${encodeURIComponent(id)}/suggestions`, 'GET', undefined, id));
  return result.available;
 }
 async suggestions(id:string,version:number,requestId:string,refresh=false) {
  const result=this.parse(suggestionSchema,await this.request(`/sessions/${encodeURIComponent(id)}/suggestions`,'POST',{
   request_id:requestId,expected_state_version:version,refresh,
  },id));
  if(result.state_version!==version)
   throw new GameApiError('STATE_CONFLICT','추천 생성 중 상태가 바뀌었습니다.',true);
  return result.lines;
 }
 async timeline(id:string,before?:number) {
  if(before!==undefined&&(!Number.isSafeInteger(before)||before<0))
   throw new GameApiError('INVALID_CURSOR','기록 위치를 확인해 주세요.',false);
  return checkedTimelinePage(await this.request(`/sessions/${encodeURIComponent(id)}/timeline${before===undefined?'':`?before=${before}`}`,'GET',undefined,id),id,before);
 }
 async finalView(id:string) {
  for(let n=0;n<3;n++) {
   const before=await this.state(id),final=this.parse(finalSnapshotSchema,await this.request(`/sessions/${id}/final`,'GET',undefined,id)),page=await this.page(id),after=await this.state(id);
   if(before.state_version!==after.state_version||final.state_version!==after.state_version)continue;
   if(JSON.stringify(before)!==JSON.stringify(after)||final.session_id!==id||final.scene_mapping.state_version!==after.state_version||final.scene_mapping.location_id!==after.scene.location_id)throw new GameApiError('CONTRACT_MISMATCH','상태를 확인하지 못했어요.',false);
   if(import.meta.env.VITE_STORY_NARRATION==='1') {
    const timeline=await this.timeline(id);
    if(timeline.state_version!==after.state_version)continue;
    return {state:after,final,page,timeline};
   }
   return {state:after,final,page};
  }
  throw new GameApiError('CONCURRENT_STATE_READ','상태가 변경 중입니다. 다시 확인해 주세요.',true);
 }
 async rawPage(id:string,before?:string){return this.page(id,before);}
 private profileKey(id: string) { return 'duolink.final-profile.pending.' + id; }

 pendingProfile(id: string) {
  try {
   const stored = this.tabStorage.getItem(this.profileKey(id));
   return stored === null ? null : profileRequestSchema.parse(JSON.parse(stored));
  } catch {
   throw new GameApiError('PENDING_SAVE_FAILED', '이전 설정 요청을 읽을 수 없습니다.', false);
  }
 }

 async updateProfile(id: string, profile: PlayerProfile, version: number) {
  if (this.pendingProfile(id)) {
   throw new GameApiError('PROFILE_RECOVERY_REQUIRED', '이전 설정 요청을 먼저 확인해 주세요.', true);
  }
  const body = profileRequestSchema.parse({
   request_id: crypto.randomUUID(), expected_state_version: version, profile,
  });
  try { this.tabStorage.setItem(this.profileKey(id), JSON.stringify(body)); }
  catch { throw new GameApiError('PENDING_SAVE_FAILED', '설정 요청을 저장하지 못했습니다.', false); }
  return this.submitProfile(id, body);
 }

 async retryProfile(id: string) {
  const pending = this.pendingProfile(id);
  if (!pending) {
   throw new GameApiError('PROFILE_RECOVERY_MISSING', '다시 확인할 설정 요청이 없습니다.', false);
  }
  return this.submitProfile(id, pending);
 }

 private async submitProfile(id: string, body: z.infer<typeof profileRequestSchema>) {
  const key = this.profileKey(id);
  const clear = () => {
   if (this.tabStorage.getItem(key) === JSON.stringify(body)) this.tabStorage.removeItem(key);
  };
  try {
   const result = this.parse(profileResultSchema, await this.request(`/sessions/${id}/profile`, 'POST', body, id));
   if (result.state_version !== body.expected_state_version + 1 ||
       Object.entries(body.profile).some(([k, v]) => Reflect.get(result.profile, k) !== v)) {
    throw new GameApiError('CONTRACT_MISMATCH', '설정 저장 결과를 확인하지 못했습니다.', false);
   }
   clear();
   return result;
  } catch (error) {
   if (error instanceof GameApiError &&
       ['STATE_CONFLICT', 'REQUEST_CONFLICT', 'SESSION_ENDED'].includes(error.code)) clear();
   throw error;
  }
 }
}
export type FinalView=Awaited<ReturnType<FinalBackendApi['finalView']>>;
