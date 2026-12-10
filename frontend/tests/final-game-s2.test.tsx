// @vitest-environment jsdom
import {act,cleanup,fireEvent,render,screen,waitFor} from '@testing-library/react';
import {StrictMode,useState} from 'react';
import {afterEach,beforeEach,expect,it,vi} from 'vitest';
import {FinalGamePage} from '../src/pages/FinalGamePage';
import {FinalBackendApi,type FinalView,type FinalVoiceStatus} from '../src/services/game/finalBackend';
import {playerProfileSchema,finalSnapshotSchema} from '../src/types/finalGame';
import {BrowserSpeechDriver} from '../src/services/voice/browserSpeech';
import {localVoiceProfiles} from '../src/services/voice/voiceProfile';
import {backendSnapshot} from '../src/services/game/backendSnapshotMapper';
import {FinalStoryArtwork} from '../src/components/scene/FinalStoryArtwork';
import {PortalNavigation} from '../src/components/PortalNavigation';
const profile=playerProfileSchema.parse({name:'민준'});
function view(version=0,ending:'NORMAL'|'BAD'|'HAPPY'|null=null):FinalView {
 return {state:{session_id:'final_session',world_id:'duolink_final',scenario_version:1,scenario_digest:'a'.repeat(64),state_version:version,scene:{location_id:'loc_classroom',character_id:'character_01',emotion:'neutral',revision:0},story:{active_event_id:ending?null:'event_01_first_meeting',event_status:{event_01_first_meeting:ending?'COMPLETED':'ACTIVE'},event_results:{},ending_id:ending},relationships:{character_01:{affection:50,trust:50,status:'NEW'}},pending_actions:[]},page:{messages:[],next_before_id:null},final:finalSnapshotSchema.parse({session_id:'final_session',state_version:version,scenario_version:1,scenario_digest:'a'.repeat(64),profile,chapter:1,chapter_title:'우연한 첫 만남',location_name:'강의실',character_name:'한서윤',situation:'대학교 마지막 학기 교양 수업입니다.',opening_reply:'안녕하세요. 이번 교양 수업 3조 맞으세요?',day:0,ever_dated:false,known_profile:{},confirmed_facts:{},event_results:{},reward_receipts:[],future_records:[],relationship_attempts:[],promises:{},story_context:{},scene_mapping:{character_id:'character_01',appearance_id:'seoyoon_base_v1',outfit_id:'outfit_casual',emotion:'neutral',pose_id:null,location_id:'loc_classroom',time_of_day:'afternoon',event_id:'event_01_first_meeting',ending_id:ending,generation_allowed:false,cg_id:null,remote:false,asset_status:'UNAPPROVED_MAPPING_ONLY',context_id:'a'.repeat(64),state_version:version,scene_revision:0}})};
}
function apiWith(v=view()) {
 const api=new FinalBackendApi(vi.fn(),sessionStorage);vi.spyOn(api,'pendingRequest').mockReturnValue(null);vi.spyOn(api,'savedSessionId').mockReturnValue('final_session');vi.spyOn(api,'selectSession').mockImplementation(()=>{});vi.spyOn(api,'finalView').mockResolvedValue(v);vi.spyOn(api,'voiceStatus').mockResolvedValue({available:false});return api;
}
beforeEach(()=>{
 vi.spyOn(HTMLMediaElement.prototype,'play').mockResolvedValue(undefined);
 vi.spyOn(HTMLMediaElement.prototype,'pause').mockImplementation(()=>{});
});
afterEach(()=>{cleanup();sessionStorage.clear();localStorage.clear();vi.restoreAllMocks();});

it('refreshes the separate player and NPC model labels without changing the toggles',async()=>{
 const api=apiWith();
 let finishPlayer!: (status:FinalVoiceStatus)=>void;
 const check=vi.spyOn(api,'voiceStatus').mockResolvedValueOnce({available:false})
  .mockImplementationOnce(()=>new Promise(resolve=>{finishPlayer=resolve;}))
  .mockResolvedValueOnce({available:false,heroine_available:true,heroine_mode:'v2'});
 vi.spyOn(BrowserSpeechDriver.prototype,'voices').mockReturnValue([{id:'ko',name:'Microsoft Heami',lang:'ko-KR',local:true}]);
 vi.spyOn(localVoiceProfiles,'load').mockImplementation(async owner=>owner.endsWith(':greeting') ? {
  blob:new Blob(['sample']),duration:6,createdAt:123,consentVersion:'local-voice-v1',useRequested:true,
 } : null);
 sessionStorage.setItem('duolink.final-voice-selection.final_session',JSON.stringify({profile_id:'greeting',version:123}));
 render(<FinalGamePage api={api} storage={sessionStorage} accountSave screen="voice"/>);
 const playerRefresh=screen.getByRole<HTMLButtonElement>('button',{name:'플레이어 음성 모델 새로고침'});
 const npcRefresh=screen.getByRole<HTMLButtonElement>('button',{name:'NPC 음성 모델 새로고침'});
 await waitFor(()=>expect(playerRefresh.disabled).toBe(false));
 expect(screen.getAllByText(/Microsoft Heami/)).toHaveLength(2);
 fireEvent.click(playerRefresh);
 expect(playerRefresh.disabled).toBe(true);
 expect(npcRefresh.disabled).toBe(false);
 await act(async()=>finishPlayer({available:true,player_model:'v1',heroine_available:true}));
 expect(await screen.findByText(/내 복제 음성 \(Qwen3-TTS V1\)/)).toBeTruthy();
 expect(screen.getByText(/Microsoft Heami/)).toBeTruthy();
 expect(screen.queryByText(/Qwen3-TTS V2/)).toBeNull();
 fireEvent.click(npcRefresh);
 expect(await screen.findByText(/한서윤 \(Qwen3-TTS V2\)/)).toBeTruthy();
 expect(screen.getByText(/Qwen3-TTS V1/)).toBeTruthy();
 expect(screen.getByLabelText<HTMLInputElement>('플레이어 음성').checked).toBe(false);
 expect(check).toHaveBeenCalledTimes(3);
});

it('opens only the game voice toggles from the account icon and preserves the current draft',async()=>{
 const api=apiWith();
 const account={id:'player',name:'민준',email:'player@example.invalid',role:'PLAYER' as const};
 function GameWithNavigation(){
   const [target,setTarget]=useState<HTMLElement|null>(null);
   return <>
     <PortalNavigation account={account} mode="firebase" path="/game" onNavigate={()=>{}} onLogout={()=>{}}
       accountMenu voiceTargetRef={setTarget}/>
     <FinalGamePage api={api} accountSave voiceTarget={target}/>
   </>;
 }
 render(<GameWithNavigation/>);
 fireEvent.click(screen.getByRole('button',{name:'내 이야기 이어하기'}));
 const draft=await screen.findByLabelText<HTMLTextAreaElement>('대화 입력');
 fireEvent.change(draft,{target:{value:'작성 중인 대사'}});
 fireEvent.click(screen.getByRole('button',{name:'사용자 메뉴'}));
 expect(screen.getByRole('navigation',{name:'사용자 메뉴'})).toBeTruthy();
 expect(screen.queryByRole('slider',{name:'마스터 음량'})).toBeNull();
 fireEvent.click(screen.getByRole('button',{name:'음성 설정'}));
 const master=screen.getByRole<HTMLInputElement>('slider',{name:'마스터 음량'});
 expect(master.value).toBe('100');
 expect(screen.getAllByRole('checkbox')).toHaveLength(2);
 expect(screen.queryByRole('button',{name:'한국어 미리듣기'})).toBeNull();
 fireEvent.change(master,{target:{value:'45'}});
 expect(master.value).toBe('45');
 fireEvent.keyDown(master,{key:'Escape'});
 expect(screen.queryByRole('slider',{name:'마스터 음량'})).toBeNull();
 expect(draft.value).toBe('작성 중인 대사');
 fireEvent.click(screen.getByRole('button',{name:'사용자 메뉴'}));
 fireEvent.click(screen.getByRole('button',{name:'음성 설정'}));
 expect(screen.getByRole<HTMLInputElement>('slider',{name:'마스터 음량'}).value).toBe('45');
});

it('keeps the fallback while generating and replaces it only with the current scene result',async()=>{
 const api=apiWith();
 const manifest=vi.spyOn(api,'artworkManifest')
   .mockResolvedValueOnce({slots:{background:'fallback'},pending:true})
   .mockResolvedValueOnce({slots:{background:'local:asset:1'}})
   .mockResolvedValueOnce({slots:{}});
 vi.spyOn(api,'artworkImage').mockResolvedValue(new Blob(['fixture'],{type:'image/png'}));
 vi.spyOn(URL,'createObjectURL').mockReturnValueOnce('blob:generated');
 const revoke=vi.spyOn(URL,'revokeObjectURL').mockImplementation(()=>{});
 vi.useFakeTimers();
 try {
   const {container,rerender}=render(<FinalStoryArtwork key="scene-one" api={api} session="final_session" context="scene-one" locationStill="/test-integrated.webp"/>);
   await act(async()=>{});
   expect(container.querySelector('img')?.getAttribute('src')).toBe('/test-integrated.webp');
   expect(screen.getByRole('status').textContent).toContain('만들고 있어요');
   await act(async()=>{await vi.advanceTimersByTimeAsync(2000);});
   expect(container.querySelector('img')?.getAttribute('src')).toBe('blob:generated');
   expect(screen.queryByRole('status')).toBeNull();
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
 const firstScene=view();
 firstScene.final.scene_mapping.event_id=null;
 firstScene.final.situation='저기... 혹시 이번 교양 수업 3조 맞으세요?';
 firstScene.final.opening_reply='아, 안녕하세요. 혹시 이번 교양 수업 3조 맞으세요? 저는 한서윤이에요. 같이 앉으실래요?';
 const api=apiWith(),create=vi.spyOn(api,'createFinal').mockResolvedValue(firstScene);
 const artworkManifest=vi.spyOn(api,'artworkManifest');
 render(<StrictMode><FinalGamePage api={api}/></StrictMode>);
 fireEvent.click(screen.getByRole('button',{name:'새 게임'}));
 fireEvent.click(screen.getByRole('button',{name:'우리의 마지막 학기 시작'}));expect(create).not.toHaveBeenCalled();expect(screen.getByRole('alert')).toBeTruthy();
 fireEvent.change(screen.getByLabelText('이름 (필수)'),{target:{value:'민준'}});fireEvent.click(screen.getByRole('button',{name:'우리의 마지막 학기 시작'}));await waitFor(()=>expect(create).toHaveBeenCalledWith(profile));
 const stage=await screen.findByRole('region',{name:'현재 장면'});
 const narration=screen.getByRole('region',{name:'내레이션'});
 expect(document.activeElement).toBe(narration);
 expect(stage.contains(narration)).toBe(true);
 expect(screen.getByRole('heading',{name:'강의실'})).toBeTruthy();
 expect(screen.getByText('2026년 9월, 대학 생활의 마지막 학기.')).toBeTruthy();
 expect(screen.getByText('당신과 그녀의 마지막 학기, 지금 시작됩니다.')).toBeTruthy();
 expect(screen.queryByRole('img',{name:'강의실에서 먼저 인사를 건네는 한서윤'})).toBeNull();
 expect(screen.queryByLabelText('대화 입력')).toBeNull();
 const audio=stage.querySelector('audio')!;
 expect(audio.getAttribute('src')).toBe('/media/audio/opening-narration.wav');
 await waitFor(()=>expect(HTMLMediaElement.prototype.play).toHaveBeenCalledTimes(1));
 expect(stage.querySelector('img')?.getAttribute('src')).toBe('/media/backgrounds/school-courtyard-v1.png');
 fireEvent.ended(audio);
 const still=screen.getByRole('img',{name:'강의실에서 먼저 인사를 건네는 한서윤'});
 expect(still.getAttribute('src')).toBe('/media/backgrounds/first-meeting-classroom-v2.webp');
 expect(still.getAttribute('data-entrance')).toBe('true');
 expect(stage.querySelector('.final-artwork-character')).toBeNull();
 expect(artworkManifest).not.toHaveBeenCalled();
 expect(screen.getByText(firstScene.final.opening_reply)).toBeTruthy();
 expect(screen.queryByText(firstScene.final.situation)).toBeNull();
 const dialogue=screen.getByRole('region',{name:'자유 대화'});
 const history=screen.getByRole('complementary',{name:'채팅 내역'});
 expect(stage.contains(dialogue)).toBe(true);
 expect(stage.contains(history)).toBe(true);
 expect(dialogue.contains(screen.getByLabelText('대화 입력'))).toBe(true);
 expect(history.contains(screen.getByText(firstScene.final.opening_reply))).toBe(true);
 expect(history.querySelector('textarea')).toBeNull();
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
 expect(document.body.textContent).not.toContain('event_01_first_meeting');expect(document.body.textContent).not.toContain('호감도');
 expect(screen.getByRole('img',{name:'강의실에서 먼저 인사를 건네는 한서윤'})).toBeTruthy();
 expect(screen.getByLabelText('대화 입력')).toBeTruthy();
 expect(screen.queryByRole('region',{name:'내레이션'})).toBeNull();
 expect(HTMLMediaElement.prototype.play).not.toHaveBeenCalled();
});
it.each(['NORMAL','BAD','HAPPY'] as const)('ended %s view keeps LOG/new game and replaces the input with ending actions',async ending=>{
 const api=apiWith(view(14,ending)),send=vi.spyOn(api,'sendTurn');render(<FinalGamePage api={api}/>);fireEvent.click(screen.getByRole('button',{name:'이 탭의 이야기 이어하기'}));await screen.findByText(/마지막 대사와 기록/);expect(screen.queryByLabelText('대화 입력')).toBeNull();expect(screen.queryByRole('button',{name:'대사 보내기'})).toBeNull();expect(send).not.toHaveBeenCalled();
 expect(screen.queryByRole('button',{name:'LOG · 대화 기록'})).toBeNull();
 fireEvent.click(screen.getByRole('button',{name:'챕터 1'}));
 expect(screen.getByRole('button',{name:'LOG · 대화 기록'})).toBeTruthy();
 expect(screen.getByRole('button',{name:'새 게임'})).toBeTruthy();
 expect(screen.getByRole('button',{name:'처음으로'})).toBeTruthy();
});
it('profile version does not imply twice as many LOG messages',async()=>{
 const saved=view(5);
 saved.final.scene_mapping.event_id=null;
 saved.final.situation='저기... 혹시 이번 교양 수업 3조 맞으세요?';
 const api=apiWith(saved);render(<FinalGamePage api={api}/>);fireEvent.click(screen.getByRole('button',{name:'이 탭의 이야기 이어하기'}));await screen.findByRole('heading',{name:'강의실'});expect(screen.queryByRole('alert')).toBeNull();expect(screen.getByText(saved.final.opening_reply)).toBeTruthy();expect(screen.queryByText(saved.final.situation)).toBeNull();
});
it('unconfirmed turn exposes exact replay instead of another new request',async()=>{
 const api=apiWith();vi.spyOn(api,'pendingRequest').mockReturnValue({request_id:'original',expected_state_version:0,message:'같이 카페 갈래요?'});render(<FinalGamePage api={api}/>);fireEvent.click(screen.getByRole('button',{name:'이 탭의 이야기 이어하기'}));await screen.findByRole('heading',{name:'강의실'});expect(screen.getByRole('button',{name:'이전 답변 확인'})).toBeTruthy();expect((screen.getByRole('button',{name:'대사 보내기'}) as HTMLButtonElement).disabled).toBe(true);
});
it('draft survives page remount independently of committed state',async()=>{
 const api=apiWith();const component=render(<FinalGamePage api={api}/>);fireEvent.click(screen.getByRole('button',{name:'이 탭의 이야기 이어하기'}));await screen.findByRole('heading',{name:'강의실'});fireEvent.change(screen.getByLabelText('대화 입력'),{target:{value:'입력 중인 이야기'}});component.unmount();render(<FinalGamePage api={api}/>);fireEvent.click(screen.getByRole('button',{name:'이 탭의 이야기 이어하기'}));await screen.findByRole('heading',{name:'강의실'});expect((screen.getByLabelText('대화 입력') as HTMLTextAreaElement).value).toBe('입력 중인 이야기');
});

it('returns a signed-in player to the start screen on a home request and keeps their save and draft',async()=>{
 const api=apiWith();
 const ui=render(<FinalGamePage api={api} accountSave homeRequest={0}/>);
 fireEvent.click(screen.getByRole('button',{name:'내 이야기 이어하기'}));
 const input=await screen.findByLabelText('대화 입력');
 fireEvent.change(input,{target:{value:'작성 중인 대사'}});
 ui.rerender(<FinalGamePage api={api} accountSave homeRequest={1}/>);
 const resume=await screen.findByRole('button',{name:'내 이야기 이어하기'});
 expect(screen.queryByLabelText('대화 입력')).toBeNull();
 fireEvent.click(resume);
 expect((await screen.findByLabelText<HTMLTextAreaElement>('대화 입력')).value).toBe('작성 중인 대사');
});

it('speaks the newly committed NPC reply without replaying existing messages or reading the muted player',async()=>{
 localStorage.setItem('duolink.voice-preferences.v1',JSON.stringify({master_enabled:true,player_enabled:true,npc_enabled:true}));
 const voice = {id:'ko-test',name:'Korean test',lang:'ko-KR',local:true};
 vi.spyOn(BrowserSpeechDriver.prototype,'voices').mockReturnValue([voice]);
 const speak=vi.spyOn(BrowserSpeechDriver.prototype,'speak').mockImplementation(()=>{});
 const old=view();
 old.page.messages=[{message_id:1,turn_id:'old',created_at:'now',speaker:'CHARACTER',character_id:'character_01',content:'이전 대사'}];
 const api=apiWith(old);
 vi.spyOn(api,'listMessages').mockResolvedValue({messages:backendSnapshot(old.state,old.page.messages).messages,next_before:null});
 vi.spyOn(api,'sendTurn').mockImplementation(async(_id,request)=>{
  const next=view(1);
  next.state.story.active_event_id='event_02_team_agreement';
  next.state.story.event_status={event_01_first_meeting:'COMPLETED',event_02_team_agreement:'ACTIVE'};
  next.page.messages=[...old.page.messages,
   {message_id:2,turn_id:request.request_id,created_at:'now',speaker:'PLAYER',character_id:null,content:request.message},
   {message_id:3,turn_id:request.request_id,created_at:'now',speaker:'CHARACTER',character_id:'character_01',content:'새 NPC 대사'}];
  vi.mocked(api.finalView).mockResolvedValue(next);
  return {status:'SUCCEEDED',request_id:request.request_id,result:backendSnapshot(next.state,next.page.messages)};
 });
 render(<FinalGamePage api={api}/>);
 fireEvent.click(screen.getByRole('button',{name:'메뉴'}));
 fireEvent.click(screen.getByRole('button',{name:'음성 설정'}));
 expect((screen.getByRole('slider',{name:'마스터 음량'}) as HTMLInputElement).value).toBe('100');
 expect((screen.getByRole('checkbox',{name:'플레이어 음성'}) as HTMLInputElement).checked).toBe(false);
 fireEvent.click(screen.getByRole('button',{name:'음성 설정 닫기'}));
 fireEvent.click(screen.getByRole('button',{name:'이 탭의 이야기 이어하기'}));
 await screen.findByText('이전 대사');
 expect(speak).not.toHaveBeenCalled();
 fireEvent.change(screen.getByLabelText('대화 입력'),{target:{value:'안녕하세요'}});
 fireEvent.click(screen.getByRole('button',{name:'대사 보내기'}));
 await screen.findByText('새 NPC 대사');
 expect(document.querySelector('img[src$="/classroom-team.webp"]')).toBeTruthy();
 await waitFor(()=>expect(speak.mock.calls.map(([text])=>text)).toEqual(['새 NPC 대사']));
 const preparing=screen.getByRole('status',{name:'한서윤 음성 준비 중'});
 expect(preparing.closest('li')?.textContent).toContain('새 NPC 대사');
 act(()=>speak.mock.calls[0][2].start());
 expect(screen.queryByRole('status',{name:'한서윤 음성 준비 중'})).toBeNull();
 act(()=>speak.mock.calls[0][2].end());
 const chapter=screen.getByRole('button',{name:'챕터 1'});
 expect(chapter.textContent).toContain('강의실');
 fireEvent.click(chapter);
 fireEvent.click(screen.getByRole('button',{name:'LOG · 대화 기록'}));
 await screen.findByText('이전 대사');
 fireEvent.keyDown(screen.getByRole('dialog',{name:'우리의 대화 기록'}),{key:'Escape'});
 expect(screen.queryByRole('dialog')).toBeNull();
 expect(document.activeElement).toBe(chapter);
 expect(screen.queryByRole('button',{name:'현재 장면 다시 불러오기'})).toBeNull();
 expect(speak).toHaveBeenCalledTimes(1);
});

it('keeps chat locked while the next confirmed NPC reply is synthesized and played',async()=>{
 vi.spyOn(BrowserSpeechDriver.prototype,'voices').mockReturnValue([]);
 const browserSpeech=vi.spyOn(BrowserSpeechDriver.prototype,'speak');
 vi.spyOn(URL,'createObjectURL').mockReturnValue('blob:greeting');
 vi.spyOn(URL,'revokeObjectURL').mockImplementation(()=>{});
 vi.spyOn(HTMLMediaElement.prototype,'load').mockImplementation(()=>{});
 const api=apiWith();
 vi.spyOn(api,'createFinal').mockResolvedValue(view());
 vi.spyOn(api,'voiceStatus').mockResolvedValue({available:true,heroine_available:true,heroine_mode:'v2'});
 const wav=new Blob(['fixture'],{type:'audio/wav'});
 let finishSynthesis!: (value: Blob) => void;
 const heroine=vi.spyOn(api,'heroineVoice').mockResolvedValueOnce(wav)
  .mockImplementationOnce(()=>new Promise(resolve=>{finishSynthesis=resolve;}));
 const send=vi.spyOn(api,'sendTurn').mockImplementation(async(_id,request)=>{
  const next=view(1);
  next.page.messages=[
   {message_id:1,turn_id:request.request_id,created_at:'now',speaker:'PLAYER',character_id:null,content:request.message},
   {message_id:2,turn_id:request.request_id,created_at:'now',speaker:'CHARACTER',character_id:'character_01',content:'새 대사예요.'},
  ];
  vi.mocked(api.finalView).mockResolvedValue(next);
  return {status:'SUCCEEDED',request_id:request.request_id,result:backendSnapshot(next.state,next.page.messages)};
 });
 render(<FinalGamePage api={api}/>);
 fireEvent.click(screen.getByRole('button',{name:'새 게임'}));
 fireEvent.change(screen.getByLabelText('이름 (필수)'),{target:{value:'민준'}});
 fireEvent.click(screen.getByRole('button',{name:'우리의 마지막 학기 시작'}));
 const narration=await screen.findByRole('region',{name:'내레이션'});
 expect(heroine).not.toHaveBeenCalled();
 fireEvent.ended(narration.querySelector('audio')!);
 await waitFor(()=>expect(heroine).toHaveBeenCalledOnce());
 expect(heroine).toHaveBeenCalledWith({messageId:'final_opening',speaker:'CHARACTER',sessionId:'final_session',contextId:'a'.repeat(64)},expect.any(AbortSignal));
 expect(screen.getByRole('status',{name:'첫인사 음성 준비 중'})).toBeTruthy();
 const audio = vi.mocked(HTMLMediaElement.prototype.play).mock.contexts.find(element=>(element as HTMLMediaElement).src==='blob:greeting') as HTMLAudioElement;
 fireEvent.playing(audio);
 expect(screen.queryByRole('status',{name:'첫인사 음성 준비 중'})).toBeNull();
 fireEvent.ended(audio);
 fireEvent.change(screen.getByLabelText('대화 입력'),{target:{value:'안녕하세요'}});
 fireEvent.click(screen.getByRole('button',{name:'대사 보내기'}));
 await screen.findByText('새 대사예요.');
 await waitFor(()=>expect(heroine).toHaveBeenCalledTimes(2));
 expect(heroine).toHaveBeenNthCalledWith(2,{messageId:'bmsg_2',speaker:'CHARACTER',sessionId:'final_session',contextId:'a'.repeat(64)},expect.any(AbortSignal));
 const input=screen.getByLabelText<HTMLTextAreaElement>('대화 입력');
 expect(input.readOnly).toBe(true);
 expect(screen.getByRole<HTMLButtonElement>('button',{name:'대사 보내기'}).disabled).toBe(true);
 fireEvent.keyDown(input,{key:'Enter'});
 expect(send).toHaveBeenCalledOnce();
 await act(async()=>finishSynthesis(wav));
 const replyAudio=vi.mocked(HTMLMediaElement.prototype.play).mock.contexts.at(-1) as HTMLAudioElement;
 expect(replyAudio).not.toBe(audio);
 fireEvent.playing(replyAudio);
 expect(input.readOnly).toBe(true);
 fireEvent.ended(replyAudio);
 expect(input.readOnly).toBe(false);
 expect(browserSpeech).not.toHaveBeenCalled();
});

it('keeps the selected NPC model label when its saved audio is available',async()=>{
 const api=apiWith();
 vi.mocked(api.voiceStatus).mockResolvedValue({available:false,heroine_available:true,heroine_mode:'saved'});
 render(<FinalGamePage api={api} accountSave screen="voice"/>);
 expect(await screen.findByText(/한서윤 \(Qwen3-TTS V2\)/)).toBeTruthy();
 expect(screen.queryByText(/한서윤 저장 음원/)).toBeNull();
});

it('retries a blocked greeting from the same audio without a second synthesis request',async()=>{
 const api=apiWith();
 vi.spyOn(api,'createFinal').mockResolvedValue(view());
 vi.spyOn(api,'voiceStatus').mockResolvedValue({available:true,heroine_available:true});
 const heroine=vi.spyOn(api,'heroineVoice').mockResolvedValue(new Blob(['fixture'],{type:'audio/wav'}));
 vi.spyOn(URL,'createObjectURL').mockReturnValue('blob:greeting');
 vi.spyOn(URL,'revokeObjectURL').mockImplementation(()=>{});
 vi.spyOn(HTMLMediaElement.prototype,'load').mockImplementation(()=>{});
 const play=vi.mocked(HTMLMediaElement.prototype.play);
 let greetingAttempts=0;
 play.mockImplementation(function(this:HTMLMediaElement){
  return this.src==='blob:greeting'&&++greetingAttempts===1
   ? Promise.reject(new DOMException('Autoplay blocked','NotAllowedError')):Promise.resolve();
 });
 render(<FinalGamePage api={api}/>);
 fireEvent.click(screen.getByRole('button',{name:'새 게임'}));
 fireEvent.change(screen.getByLabelText('이름 (필수)'),{target:{value:'민준'}});
 fireEvent.click(screen.getByRole('button',{name:'우리의 마지막 학기 시작'}));
 const narration=await screen.findByRole('region',{name:'내레이션'});
 fireEvent.ended(narration.querySelector('audio')!);
 const retry=await screen.findByRole('button',{name:'음성 재생'});
 expect(screen.queryByRole('status',{name:'첫인사 음성 준비 중'})).toBeNull();
 expect(screen.getByLabelText<HTMLTextAreaElement>('대화 입력').readOnly).toBe(false);
 const calls=play.mock.calls.length;
 fireEvent.click(retry);
 expect(play).toHaveBeenCalledTimes(calls+1);
 expect(heroine).toHaveBeenCalledOnce();
 expect(screen.queryByRole('button',{name:'음성 재생'})).toBeNull();
});

it('keeps saved mute and plays the pending greeting once when voice is enabled from settings',async()=>{
 localStorage.setItem('duolink.final-story.voice-preferences.v1', JSON.stringify({master_volume:0,player_enabled:false,npc_enabled:true}));
 vi.spyOn(BrowserSpeechDriver.prototype,'voices').mockReturnValue([{id:'ko-test',name:'Korean test',lang:'ko-KR',local:true}]);
 const speak=vi.spyOn(BrowserSpeechDriver.prototype,'speak').mockImplementation((_text,_voice,callbacks)=>callbacks.end());
 const api=apiWith();
 vi.spyOn(api,'createFinal').mockResolvedValue(view());
 render(<FinalGamePage api={api}/>);
 fireEvent.click(screen.getByRole('button',{name:'새 게임'}));
 fireEvent.change(screen.getByLabelText('이름 (필수)'),{target:{value:'민준'}});
 fireEvent.click(screen.getByRole('button',{name:'우리의 마지막 학기 시작'}));
 fireEvent.click(await screen.findByRole('button',{name:'내레이션 건너뛰기'}));
 expect(screen.getByLabelText<HTMLTextAreaElement>('대화 입력').readOnly).toBe(false);
 expect(screen.queryByRole('button',{name:'첫 인사 음성 켜기'})).toBeNull();
 expect(screen.queryByRole('button',{name:'첫 인사 듣기'})).toBeNull();
 expect(speak).not.toHaveBeenCalled();
 fireEvent.click(screen.getByRole('button',{name:'메뉴'}));
 fireEvent.click(screen.getByRole('button',{name:'음성 설정'}));
 fireEvent.change(screen.getByRole('slider',{name:'마스터 음량'}),{target:{value:'45'}});
 await waitFor(()=>expect(speak).toHaveBeenCalledTimes(1));
 fireEvent.click(screen.getByRole('checkbox',{name:'NPC 음성'}));
 fireEvent.click(screen.getByRole('checkbox',{name:'NPC 음성'}));
 fireEvent.click(screen.getByRole('button',{name:'음성 설정 닫기'}));
 expect(speak).toHaveBeenCalledTimes(1);
 expect(screen.queryByRole('button',{name:'첫 인사 듣기'})).toBeNull();
 expect(speak.mock.calls.map(([text])=>text)).toEqual([view().final.opening_reply]);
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
 const settings=screen.getByRole('button',{name:'플레이어 설정'});
 expect(settings.textContent).toBe('');
 fireEvent.click(settings);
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
