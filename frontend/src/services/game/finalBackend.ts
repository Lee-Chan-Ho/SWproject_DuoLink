import { z } from 'zod';
import { BackendGameApi } from './backend';
import { finalSnapshotSchema,playerProfileSchema,profileResultSchema,type PlayerProfile } from '../../types/finalGame';
import { GameApiError } from './api';
import {timelinePageSchema} from '../../types/finalTimeline';
const profileRequestSchema = z.strictObject({
 request_id: z.string().regex(/^[A-Za-z0-9_-]{1,64}$/),
 expected_state_version: z.number().int().nonnegative(),
 profile: playerProfileSchema,
});

export const suggestionSchema=z.strictObject({
 state_version:z.number().int().nonnegative(),
 lines:z.array(z.string().trim().min(2).max(120)).length(3).refine(lines=>new Set(lines).size===3),
});
export class FinalBackendApi extends BackendGameApi {
 async suggestions(id:string,version:number,requestId:string,refresh=false) {
  const result=this.parse(suggestionSchema,await this.request(`/sessions/${id}/suggestions`,'POST',
   {request_id:requestId,expected_state_version:version,refresh},id));
  if(result.state_version!==version)throw new GameApiError('STATE_CONFLICT','추천 생성 중 상태가 바뀌었습니다.',true);
  return result.lines;
 }
 async createFinal(profile:PlayerProfile) {
  const created=await this.createSession('duolink_final',crypto.randomUUID(),playerProfileSchema.parse(profile));
  this.selectSession(created.session_id);return this.finalView(created.session_id);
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
 async timeline(id:string,before?:number){
  const value=this.parse(timelinePageSchema,await this.request(`/sessions/${id}/timeline${before===undefined?'':`?before=${before}`}`,'GET',undefined,id));
  if(value.session_id!==id)throw new GameApiError('CONTRACT_MISMATCH','기록을 확인하지 못했어요.',false);
  return value;
 }
 private profileKey(id: string) { return 'duolink.final-profile.pending.' + id; }

 pendingProfile(id: string) {
  try {
   const stored = sessionStorage.getItem(this.profileKey(id));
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
  try { sessionStorage.setItem(this.profileKey(id), JSON.stringify(body)); }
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
   if (sessionStorage.getItem(key) === JSON.stringify(body)) sessionStorage.removeItem(key);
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
