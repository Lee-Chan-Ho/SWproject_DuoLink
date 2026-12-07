// @vitest-environment jsdom
import {act,cleanup,fireEvent,render,screen,waitFor} from '@testing-library/react';
import {StrictMode} from 'react';
import {afterEach,beforeEach,expect,it,vi} from 'vitest';
import {FinalGamePage} from '../src/pages/FinalGamePage';
import {FinalBackendApi,type FinalView} from '../src/services/game/finalBackend';
import {playerProfileSchema,finalSnapshotSchema} from '../src/types/finalGame';
import {BrowserSpeechDriver} from '../src/services/voice/browserSpeech';
import {backendSnapshot} from '../src/services/game/backendSnapshotMapper';
import {FinalStoryArtwork} from '../src/components/scene/FinalStoryArtwork';
const profile=playerProfileSchema.parse({name:'민준'});
function view(version=0,ending:'NORMAL'|'BAD'|'HAPPY'|null=null):FinalView {
 return {state:{session_id:'final_session',world_id:'duolink_final',scenario_version:1,scenario_digest:'a'.repeat(64),state_version:version,scene:{location_id:'loc_classroom',character_id:'character_01',emotion:'neutral',revision:0},story:{active_event_id:ending?null:'event_01_first_meeting',event_status:{event_01_first_meeting:ending?'COMPLETED':'ACTIVE'},event_results:{},ending_id:ending},relationships:{character_01:{affection:50,trust:50,status:'NEW'}},pending_actions:[]},page:{messages:[],next_before_id:null},final:finalSnapshotSchema.parse({session_id:'final_session',state_version:version,scenario_version:1,scenario_digest:'a'.repeat(64),profile,chapter:1,chapter_title:'우연한 첫 만남',location_name:'강의실',character_name:'한서윤',situation:'대학교 마지막 학기 교양 수업입니다.',opening_reply:'안녕하세요. 이번 교양 수업 3조 맞으세요?',day:0,ever_dated:false,known_profile:{},confirmed_facts:{},event_results:{},reward_receipts:[],future_records:[],relationship_attempts:[],promises:{},story_context:{},scene_mapping:{character_id:'character_01',appearance_id:'seoyoon_base_v1',outfit_id:'outfit_casual',emotion:'neutral',pose_id:null,location_id:'loc_classroom',time_of_day:'afternoon',event_id:'event_01_first_meeting',ending_id:ending,generation_allowed:false,cg_id:null,remote:false,asset_status:'UNAPPROVED_MAPPING_ONLY',context_id:'a'.repeat(64),state_version:version,scene_revision:0}})};
}
function apiWith(v=view()) {
 const api=new FinalBackendApi(vi.fn(),sessionStorage);vi.spyOn(api,'pendingRequest').mockReturnValue(null);vi.spyOn(api,'savedSessionId').mockReturnValue('final_session');vi.spyOn(api,'selectSession').mockImplementation(()=>{});vi.spyOn(api,'finalView').mockResolvedValue(v);return api;
}
beforeEach(()=>{
 vi.spyOn(HTMLMediaElement.prototype,'play').mockResolvedValue(undefined);
 vi.spyOn(HTMLMediaElement.prototype,'pause').mockImplementation(()=>{});
});
afterEach(()=>{cleanup();sessionStorage.clear();localStorage.clear();vi.restoreAllMocks();});

it('keeps the fallback while generating and replaces it only with the current scene result',async()=>{
 const api=apiWith();
 const manifest=vi.spyOn(api,'artworkManifest')
   .mockResolvedValueOnce({slots:{background:'fallback'},pending:true})
   .mockResolvedValueOnce({slots:{background:'local:asset:1'}})
   .mockResolvedValueOnce({slots:{}});
 vi.spyOn(api,'artworkImage').mockResolvedValue(new Blob(['fixture'],{type:'image/png'}));
 vi.spyOn(URL,'createObjectURL').mockReturnValueOnce('blob:fallback').mockReturnValueOnce('blob:generated');
 const revoke=vi.spyOn(URL,'revokeObjectURL').mockImplementation(()=>{});
 vi.useFakeTimers();
 try {
   const {container,rerender}=render(<FinalStoryArtwork key="scene-one" api={api} session="final_session" context="scene-one"/>);
   await act(async()=>{});
   expect(container.querySelector('img')?.getAttribute('src')).toBe('blob:fallback');
   expect(screen.getByRole('status').textContent).toContain('만들고 있어요');
   await act(async()=>{await vi.advanceTimersByTimeAsync(2000);});
   expect(container.querySelector('img')?.getAttribute('src')).toBe('blob:generated');
   expect(screen.queryByRole('status')).toBeNull();
   expect(revoke).toHaveBeenCalledWith('blob:fallback');
   rerender(<FinalStoryArtwork key="scene-two" api={api} session="final_session" context="scene-two"/>);
   await act(async()=>{await vi.advanceTimersByTimeAsync(4000);});
   expect(container.querySelector('img')).toBeNull();
   expect(revoke).toHaveBeenCalledWith('blob:generated');
   expect(manifest.mock.calls.map(([,context])=>context)).toEqual(['scene-one','scene-one','scene-two']);
 } finally { vi.useRealTimers(); }
});

it.each([{name:''},{name:'가'.repeat(31)},{name:'민준',age:17},{name:'민준',age:121},{name:'민준',major:'가'.repeat(101)},{name:'민준',career_goal:'가'.repeat(161)},{name:'민준',introduction:'가'.repeat(501)},{name:'민\n준'},{name:'민준',year:3},{name:'민준',semester:1}])('profile rejects invalid field limits %j',value=>expect(playerProfileSchema.safeParse(value).success).toBe(false));
it('profile defaults and optional values match backend',()=>{expect(playerProfileSchema.parse({name:'민준'})).toEqual(profile);expect(profile.age).toBe(23);expect(profile.year).toBe(4);expect(profile.semester).toBe(2);expect(profile.major).toBeNull();});
it('profile form requires name and submits final scenario profile',async()=>{
 const api=apiWith(),create=vi.spyOn(api,'createFinal').mockResolvedValue(view());render(<StrictMode><FinalGamePage api={api}/></StrictMode>);
 fireEvent.click(screen.getByRole('button',{name:'새 게임'}));
 fireEvent.click(screen.getByRole('button',{name:'우리의 마지막 학기 시작'}));expect(create).not.toHaveBeenCalled();expect(screen.getByRole('alert')).toBeTruthy();
 fireEvent.change(screen.getByLabelText('이름 (필수)'),{target:{value:'민준'}});fireEvent.click(screen.getByRole('button',{name:'우리의 마지막 학기 시작'}));await waitFor(()=>expect(create).toHaveBeenCalledWith(profile));
 const narration=await screen.findByRole('heading',{name:'오프닝'});
 expect(document.activeElement).toBe(narration);
 expect(screen.getByText('2026년 9월, 대학 생활의 마지막 학기.')).toBeTruthy();
 expect(screen.getByText('당신과 그녀의 마지막 학기, 지금 시작됩니다.')).toBeTruthy();
 expect(screen.queryByRole('heading',{name:'강의실'})).toBeNull();
 expect(document.querySelector('audio')?.getAttribute('src')).toBe('/media/audio/opening-narration.wav');
 await waitFor(()=>expect(HTMLMediaElement.prototype.play).toHaveBeenCalledTimes(1));
 fireEvent.click(screen.getByRole('button',{name:'첫 장면으로'}));
 expect(await screen.findByRole('heading',{name:'강의실'})).toBeTruthy();expect(screen.getByText(/이번 교양 수업 3조/)).toBeTruthy();
 expect(HTMLMediaElement.prototype.pause).toHaveBeenCalledTimes(1);
});

it('offers playback when the browser blocks opening narration autoplay',async()=>{
 vi.mocked(HTMLMediaElement.prototype.play).mockRejectedValueOnce(new DOMException('Autoplay blocked','NotAllowedError'));
 const api=apiWith();vi.spyOn(api,'createFinal').mockResolvedValue(view());render(<FinalGamePage api={api}/>);
 fireEvent.click(screen.getByRole('button',{name:'새 게임'}));
 fireEvent.change(screen.getByLabelText('이름 (필수)'),{target:{value:'민준'}});
 fireEvent.click(screen.getByRole('button',{name:'우리의 마지막 학기 시작'}));
 fireEvent.click(await screen.findByRole('button',{name:'내레이션 듣기'}));
 expect(HTMLMediaElement.prototype.play).toHaveBeenCalledTimes(2);
 fireEvent.play(document.querySelector('audio')!);
 expect(screen.queryByRole('button',{name:'내레이션 듣기'})).toBeNull();
});

it('offers continue only for a saved tab and keeps optional profile fields collapsed on entry',()=>{
 const api=apiWith();
 vi.mocked(api.savedSessionId).mockReturnValue(null);
 render(<FinalGamePage api={api}/>);
 expect(screen.queryByRole('button',{name:'이 탭의 이야기 이어하기'})).toBeNull();
 fireEvent.click(screen.getByRole('button',{name:'새 게임'}));
 expect(document.activeElement).toBe(screen.getByLabelText('이름 (필수)'));
 expect(screen.getByText('선택 정보').closest('details')?.open).toBe(false);
 fireEvent.keyDown(screen.getByLabelText('이름 (필수)'),{key:'Escape'});
 expect(screen.getByRole('button',{name:'새 게임'})).toBeTruthy();
});

it('opens the header menu and restores keyboard focus after Escape',()=>{
 render(<FinalGamePage api={apiWith()}/>);
 const menu=screen.getByRole('button',{name:'메뉴'});
 expect(screen.queryByRole('button',{name:'음성 설정'})).toBeNull();
 fireEvent.click(menu);
 const voice=screen.getByRole('button',{name:'음성 설정'});
 voice.focus();
 fireEvent.keyDown(voice,{key:'Escape'});
 expect(screen.queryByRole('button',{name:'음성 설정'})).toBeNull();
 expect(document.activeElement).toBe(menu);
});
it('final UI hides scores, internal event ids and future requirements',async()=>{
 const api=apiWith();render(<FinalGamePage api={api}/>);fireEvent.click(screen.getByRole('button',{name:'이 탭의 이야기 이어하기'}));await screen.findByRole('heading',{name:'강의실'});
 expect(document.body.textContent).not.toContain('event_01_first_meeting');expect(document.body.textContent).not.toContain('호감도');expect(document.querySelector('img')).toBeNull();expect(screen.getByLabelText('대화 입력')).toBeTruthy();
 expect(screen.queryByRole('heading',{name:'오프닝'})).toBeNull();
 expect(HTMLMediaElement.prototype.play).not.toHaveBeenCalled();
});
it.each(['NORMAL','BAD','HAPPY'] as const)('ended %s view keeps LOG/new game and replaces the input with ending actions',async ending=>{
 const api=apiWith(view(14,ending)),send=vi.spyOn(api,'sendTurn');render(<FinalGamePage api={api}/>);fireEvent.click(screen.getByRole('button',{name:'이 탭의 이야기 이어하기'}));await screen.findByText(/마지막 대사와 기록/);expect(screen.queryByLabelText('대화 입력')).toBeNull();expect(screen.queryByRole('button',{name:'대사 보내기'})).toBeNull();expect(send).not.toHaveBeenCalled();expect(screen.getByRole('button',{name:'LOG · 대화 기록'})).toBeTruthy();expect(screen.getByRole('button',{name:'처음으로'})).toBeTruthy();
});
it('profile version does not imply twice as many LOG messages',async()=>{
 const api=apiWith(view(5));render(<FinalGamePage api={api}/>);fireEvent.click(screen.getByRole('button',{name:'이 탭의 이야기 이어하기'}));await screen.findByRole('heading',{name:'강의실'});expect(screen.queryByRole('alert')).toBeNull();expect(screen.getByText(/이번 교양 수업 3조/)).toBeTruthy();
});
it('unconfirmed turn exposes exact replay instead of another new request',async()=>{
 const api=apiWith();vi.spyOn(api,'pendingRequest').mockReturnValue({request_id:'original',expected_state_version:0,message:'같이 카페 갈래요?'});render(<FinalGamePage api={api}/>);fireEvent.click(screen.getByRole('button',{name:'이 탭의 이야기 이어하기'}));await screen.findByRole('heading',{name:'강의실'});expect(screen.getByRole('button',{name:'이전 답변 확인'})).toBeTruthy();expect((screen.getByRole('button',{name:'대사 보내기'}) as HTMLButtonElement).disabled).toBe(true);
});
it('draft survives page remount independently of committed state',async()=>{
 const api=apiWith();const component=render(<FinalGamePage api={api}/>);fireEvent.click(screen.getByRole('button',{name:'이 탭의 이야기 이어하기'}));await screen.findByRole('heading',{name:'강의실'});fireEvent.change(screen.getByLabelText('대화 입력'),{target:{value:'입력 중인 이야기'}});component.unmount();render(<FinalGamePage api={api}/>);fireEvent.click(screen.getByRole('button',{name:'이 탭의 이야기 이어하기'}));await screen.findByRole('heading',{name:'강의실'});expect((screen.getByLabelText('대화 입력') as HTMLTextAreaElement).value).toBe('입력 중인 이야기');
});

it('speaks the newly committed NPC reply without replaying existing messages or reading the muted player',async()=>{
 localStorage.setItem('duolink.voice-preferences.v1',JSON.stringify({master_enabled:true,player_enabled:true,npc_enabled:true}));
 const voice = {id:'ko-test',name:'Korean test',lang:'ko-KR',local:true};
 vi.spyOn(BrowserSpeechDriver.prototype,'voices').mockReturnValue([voice]);
 const speak=vi.spyOn(BrowserSpeechDriver.prototype,'speak').mockImplementation((_text,_voice,callbacks)=>callbacks.end());
 const old=view();
 old.page.messages=[{message_id:1,turn_id:'old',created_at:'now',speaker:'CHARACTER',character_id:'character_01',content:'이전 대사'}];
 const api=apiWith(old);
 vi.spyOn(api,'listMessages').mockResolvedValue({messages:backendSnapshot(old.state,old.page.messages).messages,next_before:null});
 vi.spyOn(api,'sendTurn').mockImplementation(async(_id,request)=>{
  const next=view(1);
  next.page.messages=[...old.page.messages,
   {message_id:2,turn_id:request.request_id,created_at:'now',speaker:'PLAYER',character_id:null,content:request.message},
   {message_id:3,turn_id:request.request_id,created_at:'now',speaker:'CHARACTER',character_id:'character_01',content:'새 NPC 대사'}];
  vi.mocked(api.finalView).mockResolvedValue(next);
  return {status:'SUCCEEDED',request_id:request.request_id,result:backendSnapshot(next.state,next.page.messages)};
 });
 render(<FinalGamePage api={api}/>);
 fireEvent.click(screen.getByRole('button',{name:'메뉴'}));
 fireEvent.click(screen.getByRole('button',{name:'음성 설정'}));
 expect((screen.getByRole('checkbox',{name:'전체 음성'}) as HTMLInputElement).checked).toBe(true);
 expect((screen.getByRole('checkbox',{name:'플레이어 음성'}) as HTMLInputElement).checked).toBe(false);
 fireEvent.click(screen.getByRole('button',{name:'음성 설정 닫기'}));
 fireEvent.click(screen.getByRole('button',{name:'이 탭의 이야기 이어하기'}));
 await screen.findByText('이전 대사');
 expect(speak).not.toHaveBeenCalled();
 fireEvent.change(screen.getByLabelText('대화 입력'),{target:{value:'안녕하세요'}});
 fireEvent.click(screen.getByRole('button',{name:'대사 보내기'}));
 await screen.findByText('새 NPC 대사');
 await waitFor(()=>expect(speak.mock.calls.map(([text])=>text)).toEqual(['새 NPC 대사']));
 const log=screen.getByRole('button',{name:'LOG · 대화 기록'});
 log.focus();
 fireEvent.click(log);
 await screen.findByText('이전 대사');
 fireEvent.keyDown(screen.getByRole('dialog',{name:'우리의 대화 기록'}),{key:'Escape'});
 expect(screen.queryByRole('dialog')).toBeNull();
 expect(document.activeElement).toBe(log);
 expect(screen.queryByRole('button',{name:'현재 장면 다시 불러오기'})).toBeNull();
 expect(speak).toHaveBeenCalledTimes(1);
});

it('plays the greeting once when voice is enabled after starting, with explicit replay available',async()=>{
 vi.spyOn(BrowserSpeechDriver.prototype,'voices').mockReturnValue([{id:'ko-test',name:'Korean test',lang:'ko-KR',local:true}]);
 const speak=vi.spyOn(BrowserSpeechDriver.prototype,'speak').mockImplementation((_text,_voice,callbacks)=>callbacks.end());
 const api=apiWith();
 vi.spyOn(api,'createFinal').mockResolvedValue(view());
 render(<FinalGamePage api={api}/>);
 fireEvent.click(screen.getByRole('button',{name:'새 게임'}));
 fireEvent.change(screen.getByLabelText('이름 (필수)'),{target:{value:'민준'}});
 fireEvent.click(screen.getByRole('button',{name:'우리의 마지막 학기 시작'}));
 fireEvent.click(await screen.findByRole('button',{name:'첫 장면으로'}));
 fireEvent.click(await screen.findByRole('button',{name:'첫 인사 음성 켜기'}));
 expect(speak).not.toHaveBeenCalled();
 fireEvent.click(screen.getByRole('checkbox',{name:'전체 음성'}));
 await waitFor(()=>expect(speak).toHaveBeenCalledTimes(1));
 fireEvent.click(screen.getByRole('checkbox',{name:'NPC 음성'}));
 fireEvent.click(screen.getByRole('checkbox',{name:'NPC 음성'}));
 fireEvent.click(screen.getByRole('button',{name:'음성 설정 닫기'}));
 expect(speak).toHaveBeenCalledTimes(1);
 fireEvent.click(screen.getByRole('button',{name:'첫 인사 듣기'}));
 expect(speak.mock.calls.map(([text])=>text)).toEqual([view().final.opening_reply,view().final.opening_reply]);
});

it('actual client authenticates final/state/LOG with stable versions',async()=>{
 const v=view(3);const fetcher=vi.fn(async(input:RequestInfo|URL,init?:RequestInit)=>{
  const path=String(input);if(path==='/api/sessions')return Response.json({state:{...v.state,state_version:0},session_token:'test-capability'});
  expect((init?.headers as Record<string,string>).Authorization).toBe('Bearer test-capability');
  if(path.endsWith('/final'))return Response.json(v.final);if(path.includes('/messages'))return Response.json(v.page);return Response.json(v.state);
 });
 const api=new FinalBackendApi(fetcher,sessionStorage);await api.createSession('duolink_final','create_final',profile);const result=await api.finalView('final_session');expect(result.state.state_version).toBe(3);expect(result.page.messages).toHaveLength(0);
 const body=JSON.parse(String(fetcher.mock.calls[0][1]?.body));expect(body).toEqual({world_id:'duolink_final',profile});
});
it('client rejects inconsistent final version after bounded retries',async()=>{
 const v=view(3);const fetcher=vi.fn(async(input:RequestInfo|URL)=>{const path=String(input);if(path==='/api/sessions')return Response.json({state:{...v.state,state_version:0},session_token:'test-capability'});if(path.endsWith('/final'))return Response.json({...v.final,state_version:2});if(path.includes('/messages'))return Response.json(v.page);return Response.json(v.state);});
 const api=new FinalBackendApi(fetcher,sessionStorage);await api.createSession('duolink_final','create_final',profile);await expect(api.finalView('final_session')).rejects.toMatchObject({code:'CONCURRENT_STATE_READ'});
});

it('requires explicit profile recovery and keeps the edited draft separate', async () => {
 const api=apiWith(), update=vi.spyOn(api,'updateProfile').mockResolvedValue({state_version:2,profile});
 let pending:ReturnType<FinalBackendApi['pendingProfile']>={request_id:'original_profile',expected_state_version:0,profile};
 vi.spyOn(api,'pendingProfile').mockImplementation(()=>pending);
 vi.spyOn(api,'retryProfile').mockImplementation(async()=>{
  pending=null;
  vi.mocked(api.finalView).mockResolvedValue(view(1));
  return {state_version:1,profile};
 });
 render(<FinalGamePage api={api}/>);
 fireEvent.click(screen.getByRole('button',{name:'이 탭의 이야기 이어하기'}));
 await screen.findByRole('heading',{name:'강의실'});
 fireEvent.click(screen.getByRole('button',{name:'메뉴'}));
 fireEvent.click(screen.getByRole('button',{name:'플레이어 설정'}));
 fireEvent.change(screen.getByLabelText('이름 (필수)'),{target:{value:'새 이름'}});
 expect((screen.getByRole('button',{name:'설정 저장'}) as HTMLButtonElement).disabled).toBe(true);
 fireEvent.click(screen.getByRole('button',{name:'이전 설정 요청 다시 확인'}));
 await screen.findByText(/새 편집 내용은 아직 저장되지 않았습니다/);
 expect(update).not.toHaveBeenCalled();
 expect((screen.getByLabelText('이름 (필수)') as HTMLInputElement).value).toBe('새 이름');
 fireEvent.click(screen.getByRole('button',{name:'설정 저장'}));
 await waitFor(()=>expect(update).toHaveBeenCalledWith('final_session',{...profile,name:'새 이름'},1));
});

it('reposts an uncertain profile byte for byte after rebuilding the client', async () => {
 const bodies:string[]=[];
 const fetcher=vi.fn(async(input:RequestInfo|URL, init?:RequestInit)=>{
  if(String(input)==='/api/sessions')return Response.json({state:view().state,session_token:'test-capability'});
  const body=String(init?.body);
  bodies.push(body);
  if(bodies.length===1)throw new TypeError('connection lost');
  const parsed=JSON.parse(body);
  return Response.json({state_version:parsed.expected_state_version+1,profile:parsed.profile});
 });
 const id='final_session',api=new FinalBackendApi(fetcher,sessionStorage);
 await api.createSession('duolink_final','test_create',profile);
 await expect(api.updateProfile(id,profile,0)).rejects.toMatchObject({code:'NETWORK_UNCONFIRMED'});
 const resumed=new FinalBackendApi(fetcher,sessionStorage), edited={...profile,name:'새 이름'};
 await expect(resumed.updateProfile(id,edited,1)).rejects.toMatchObject({code:'PROFILE_RECOVERY_REQUIRED'});
 expect(bodies).toHaveLength(1);
 await resumed.retryProfile(id);
 expect(bodies[0]).toBe(bodies[1]);
 expect(resumed.pendingProfile(id)).toBeNull();
 await resumed.updateProfile(id,edited,1);
 expect(JSON.parse(bodies[2]).request_id).not.toBe(JSON.parse(bodies[0]).request_id);
 expect(JSON.parse(bodies[2]).profile).toEqual(edited);
});
