import { afterEach, beforeEach, expect, it, vi } from 'vitest';
const runtime=vi.hoisted(() => ({ user: {uid:'owner'} as {uid:string}|null, request:vi.fn() }));
vi.mock('../src/services/firebaseAuth',() => ({firebaseAuth:()=>({currentUser:runtime.user}),firebaseRequest:runtime.request}));
import { createFirebaseVoiceClient } from '../src/services/voice/serverVoice';
import type { ServerVoiceProfile } from '../src/services/voice/serverVoice';
const profile:ServerVoiceProfile={profile_id:'profile',sample_id:'local_1',version:1,status:'REGISTERED',consent_version:'server-voice-v1',consent_at:1,seconds:5};
const context={sessionId:'session',contextId:'context',messageId:'message',speaker:'PLAYER' as const};
const job={job_id:'job',status:'SUCCEEDED',profile_id:'profile',profile_version:1,session_id:'session',context_id:'context',message_id:'message'};
beforeEach(()=>{runtime.user={uid:'owner'};runtime.request.mockReset();});
afterEach(()=>vi.restoreAllMocks());
it('does not automatically send the local sample and includes separate consent only on explicit registration',async()=>{
  const client=createFirebaseVoiceClient('owner');expect(runtime.request).not.toHaveBeenCalled();
  runtime.request.mockResolvedValue(Response.json(profile));
  await client.register('register_one','local_1',0,new Blob(['WAV']),'참조 문장',new AbortController().signal);
  expect(runtime.request.mock.calls[0][2]).toMatchObject({request_id:'register_one',sample_id:'local_1',expected_revision:0,server_storage_and_synthesis_consent:true,consent_version:'server-voice-v1'});
});
it('gets authenticated WAV only for the exact confirmed development context',async()=>{
  const client=createFirebaseVoiceClient('owner');runtime.request.mockResolvedValueOnce(Response.json(job))
    .mockResolvedValueOnce(new Response('RIFF',{headers:{'Content-Type':'audio/wav'}}));
  expect((await client.synthesize(profile,'새 대사',context,new AbortController().signal)).type).toBe('audio/wav');
  expect(runtime.request.mock.calls[0][2]).toMatchObject({source:'DEVELOPMENT_CONFIRMED',session_id:'session',context_id:'context',message_id:'message'});
  expect(runtime.request.mock.calls[1][0]).toBe('/api/voice/jobs/job/content');
});
it('fences a cancelled request before dispatch and persists its cancellation intent',async()=>{
  const client=createFirebaseVoiceClient('owner');runtime.request.mockResolvedValue(Response.json({status:'CANCELLED'}));
  const abort=new AbortController();abort.abort();
  await expect(client.synthesize(profile,'이전 대사',context,abort.signal)).rejects.toBeDefined();
  expect(runtime.request.mock.calls.map(call=>call[0])).toEqual(['/api/voice/requests/cancel']);
});
it('rejects a replaced Firebase identity even if the UID is the same',async()=>{
  const client=createFirebaseVoiceClient('owner');runtime.user={uid:'owner'};
  await expect(client.current()).rejects.toMatchObject({code:'UNAUTHORIZED'});expect(runtime.request).not.toHaveBeenCalled();
});
it('never fetches audio for a mismatched late context and cancels that immutable request',async()=>{
  const client=createFirebaseVoiceClient('owner');runtime.request.mockResolvedValueOnce(Response.json({...job,context_id:'old_context'}))
    .mockResolvedValueOnce(Response.json({status:'CANCELLED'}));
  await expect(client.synthesize(profile,'새 대사',context,new AbortController().signal)).rejects.toThrow('VOICE_CONTEXT_CHANGED');
  expect(runtime.request.mock.calls.map(call=>call[0])).toEqual(['/api/voice/synthesis','/api/voice/requests/cancel']);
});
