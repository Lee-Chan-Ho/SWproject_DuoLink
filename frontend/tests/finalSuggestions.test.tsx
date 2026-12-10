// @vitest-environment jsdom
import {act,cleanup,fireEvent,render,screen,waitFor} from '@testing-library/react';
import {afterEach,expect,it,vi} from 'vitest';
import {FinalSuggestions} from '../src/components/FinalSuggestions';
import {FinalBackendApi,suggestionSchema} from '../src/services/game/finalBackend';
import type {FinalView} from '../src/services/game/finalBackend';
import {FinalGamePage} from '../src/pages/FinalGamePage';
import {GameApiError} from '../src/services/game/api';
import type {TurnRequest} from '../src/types/game';
import {BackendSessionStorage} from '../src/services/game/backendSessionStorage';
import {backendStateSchema,backendPageSchema} from '../src/types/backendGame';
import {finalSnapshotSchema} from '../src/types/finalGame';

function viewFixture(id:string,version=0,day=0):FinalView {
 const event='event_01_first_meeting';
 return {
  state:backendStateSchema.parse({session_id:id,state_version:version,world_id:'duolink_final',scenario_version:1,scenario_digest:'a'.repeat(64),
   scene:{location_id:'loc_classroom',character_id:'character_01',emotion:'neutral',revision:0},
   story:{active_event_id:event,event_status:{[event]:'ACTIVE'},event_results:{},ending_id:null},
   relationships:{character_01:{affection:50,trust:50,status:'NEW'}},pending_actions:[]}),
  page:backendPageSchema.parse({messages:[],next_before_id:null}),
  final:finalSnapshotSchema.parse({session_id:id,state_version:version,scenario_version:1,scenario_digest:'a'.repeat(64),profile:{name:'테스트'},
   chapter:1,chapter_title:'첫 만남',location_name:'강의실',character_name:'한서윤',situation:'수업입니다.',opening_reply:'반가워요.',day,
   ever_dated:false,known_profile:{},confirmed_facts:{},event_results:{},reward_receipts:[],future_records:[],relationship_attempts:[],promises:{},story_context:{},
   scene_mapping:{character_id:'character_01',appearance_id:'seoyoon_base_v1',outfit_id:'outfit_casual',emotion:'neutral',pose_id:null,
    location_id:'loc_classroom',time_of_day:'afternoon',event_id:event,ending_id:null,generation_allowed:false,cg_id:null,remote:false,
    asset_status:'UNAPPROVED_MAPPING_ONLY',context_id:'a'.repeat(64),state_version:version,scene_revision:0}}),
 };
}
function mockSceneServices(api:FinalBackendApi) {
 vi.spyOn(api,'voiceStatus').mockResolvedValue({available:false});
 vi.spyOn(api,'artworkManifest').mockResolvedValue({slots:{}});
 vi.spyOn(api,'artworkImage').mockResolvedValue(null);
 vi.spyOn(api,'pendingProfile').mockReturnValue(null);
}

afterEach(()=>{cleanup();sessionStorage.clear();vi.restoreAllMocks();});
const lines=['같이 자료를 살펴볼까요?','오늘 수업은 어땠어요?','요즘 어떤 음악을 들으세요?'];
function api(){const a=new FinalBackendApi(vi.fn(),sessionStorage);vi.spyOn(a,'suggestionAvailability').mockResolvedValue(true);vi.spyOn(a,'suggestions').mockResolvedValue(lines);return a;}
it('opens on demand, picks editable draft without sending or automatic calls',async()=>{
 const a=api(),choose=vi.fn(),send=vi.spyOn(a,'sendTurn');
 render(<FinalSuggestions api={a} sessionId="one" version={2} disabled={false} onChoose={choose}/>);
 expect(a.suggestions).not.toHaveBeenCalled();
 fireEvent.click(await screen.findByRole('button',{name:'추천대사'}));
 fireEvent.click(await screen.findByRole('button',{name:lines[0]}));
 expect(choose).toHaveBeenCalledWith(lines[0]);expect(send).not.toHaveBeenCalled();
 fireEvent.click(await screen.findByRole('button',{name:'추천대사'}));
 expect(a.suggestions).toHaveBeenCalledTimes(1);
 fireEvent.click(screen.getByRole('button',{name:'추천 대사 새로고침'}));
 await waitFor(()=>expect(a.suggestions).toHaveBeenCalledTimes(2));
 expect(vi.mocked(a.suggestions).mock.calls[1][3]).toBe(true);
});
it('invalidates late results on version/session changes',async()=>{
 const a=api();let done!:(lines:string[])=>void;
 vi.mocked(a.suggestions).mockImplementation(()=>new Promise(resolve=>{done=resolve;}));
 const {rerender}=render(<FinalSuggestions api={a} sessionId="one" version={2} disabled={false} onChoose={vi.fn()}/>);
 fireEvent.click(await screen.findByRole('button',{name:'추천대사'}));
 rerender(<FinalSuggestions api={a} sessionId="two" version={0} disabled={false} onChoose={vi.fn()}/>);
 done(lines);await Promise.resolve();expect(screen.queryByText(lines[0])).toBeNull();
 expect(screen.queryByLabelText('추천 대사 패널')).toBeNull();
});
it('prevents duplicate calls and supports Escape',async()=>{
 const a=api();let done!:(lines:string[])=>void;
 vi.mocked(a.suggestions).mockImplementation(()=>new Promise(resolve=>{done=resolve;}));
 render(<FinalSuggestions api={a} sessionId="one" version={2} disabled={false} onChoose={vi.fn()}/>);
 fireEvent.click(await screen.findByRole('button',{name:'추천대사'}));
 fireEvent.click(screen.getByRole('button',{name:'추천 대사 새로고침'}));
 expect(a.suggestions).toHaveBeenCalledTimes(1);done(lines);
 await screen.findByText(lines[0]);fireEvent.keyDown(screen.getByLabelText('추천 대사 패널'),{key:'Escape'});
 expect(screen.queryByLabelText('추천 대사 패널')).toBeNull();
});
it('retries failed requests with same identity and leaves free draft alone',async()=>{
 const a=api(),choose=vi.fn();vi.mocked(a.suggestions).mockRejectedValueOnce(new Error('offline'));
 render(<FinalSuggestions api={a} sessionId="one" version={2} disabled={false} onChoose={choose}/>);
 fireEvent.click(await screen.findByRole('button',{name:'추천대사'}));
 fireEvent.click(await screen.findByRole('button',{name:'동일 추천 요청 다시 확인'}));
 await screen.findByText(lines[0]);
 expect(vi.mocked(a.suggestions).mock.calls[0]).toEqual(vi.mocked(a.suggestions).mock.calls[1]);
 expect(choose).not.toHaveBeenCalled();
});
it.each([[],[lines[0]],Array(3).fill(lines[0]),['x',...lines.slice(1)]])('schema rejects invalid recommendations %j',value=>{
 expect(suggestionSchema.safeParse({lines:value,state_version:0}).success).toBe(false);
});

it('a terminal safety rejection releases the pending request for normal editing',async()=>{
 const a=api();let pending:TurnRequest|null=null;
 const view=viewFixture('one');
 mockSceneServices(a);
 vi.spyOn(a,'savedSessionId').mockReturnValue('one');vi.spyOn(a,'selectSession').mockImplementation(()=>{});
 vi.spyOn(a,'finalView').mockResolvedValue(view);vi.spyOn(a,'pendingRequest').mockImplementation(()=>pending);
 const clear=vi.spyOn(a,'discardPending').mockImplementation(()=>{pending=null;});
 vi.spyOn(a,'sendTurn').mockImplementation(async(_id,body)=>{pending=body;throw new GameApiError('CONTENT_REJECTED','',false,502);});
 render(<FinalGamePage api={a}/>);fireEvent.click(screen.getByRole('button',{name:'이 탭의 이야기 이어하기'}));
 await screen.findByRole('heading',{name:'강의실'});
 fireEvent.change(screen.getByLabelText('대화 입력'),{target:{value:'차단 시험 입력'}});
 fireEvent.click(screen.getByRole('button',{name:'대사 보내기'}));
 await screen.findByText('안전한 대화 범위에서 내용을 수정해 다시 보내 주세요.');
 expect(clear).toHaveBeenCalled();expect((screen.getByLabelText('대화 입력') as HTMLTextAreaElement).readOnly).toBe(false);
 fireEvent.change(screen.getByLabelText('대화 입력'),{target:{value:'다시 편하게 이야기해요.'}});
 expect((screen.getByLabelText('대화 입력') as HTMLTextAreaElement).value).toBe('다시 편하게 이야기해요.');
 expect(a.sendTurn).toHaveBeenCalledTimes(1);
});


it('waits for read-only availability, never posts automatically and does not query each new turn',async()=>{
 const a=api();let resolve!:(value:boolean)=>void;
 vi.mocked(a.suggestionAvailability).mockImplementation(()=>new Promise(done=>{resolve=done;}));
 const {rerender}=render(<FinalSuggestions api={a} sessionId="one" version={0} disabled={false} onChoose={vi.fn()}/>);
 expect(screen.queryByRole('button',{name:'추천대사'})).toBeNull();
 expect(a.suggestionAvailability).toHaveBeenCalledExactlyOnceWith('one');expect(a.suggestions).not.toHaveBeenCalled();
 await act(async()=>resolve(true));expect(await screen.findByRole('button',{name:'추천대사'})).toBeTruthy();
 rerender(<FinalSuggestions api={a} sessionId="one" version={1} disabled={false} onChoose={vi.fn()}/>);
 expect(a.suggestionAvailability).toHaveBeenCalledTimes(1);expect(a.suggestions).not.toHaveBeenCalled();
});

it.each(['false','failure'] as const)('keeps free chat usable when availability is %s',async outcome=>{
 const a=api();mockSceneServices(a);
 if(outcome==='false')vi.mocked(a.suggestionAvailability).mockResolvedValue(false);
 else vi.mocked(a.suggestionAvailability).mockRejectedValue(new Error('unavailable'));
 vi.spyOn(a,'savedSessionId').mockReturnValue('one');vi.spyOn(a,'selectSession').mockImplementation(()=>{});
 vi.spyOn(a,'finalView').mockResolvedValue(viewFixture('one'));vi.spyOn(a,'pendingRequest').mockReturnValue(null);
 render(<FinalGamePage api={a}/>);fireEvent.click(screen.getByRole('button',{name:'이 탭의 이야기 이어하기'}));
 const input=await screen.findByLabelText('대화 입력');
 await waitFor(()=>expect(a.suggestionAvailability).toHaveBeenCalledTimes(1));
 expect(screen.queryByRole('button',{name:'추천대사'})).toBeNull();expect(a.suggestions).not.toHaveBeenCalled();
 fireEvent.change(input,{target:{value:'추천 없이 편하게 이야기해요.'}});
 expect((input as HTMLTextAreaElement).value).toBe('추천 없이 편하게 이야기해요.');
 expect((input as HTMLTextAreaElement).readOnly).toBe(false);
});

it('discards an old account session availability response',async()=>{
 const a=api();let old!:(value:boolean)=>void;
 vi.mocked(a.suggestionAvailability).mockImplementation(id=>id==='one'?new Promise(done=>{old=done;}):Promise.resolve(false));
 const {rerender}=render(<FinalSuggestions api={a} sessionId="one" version={0} disabled={false} onChoose={vi.fn()}/>);
 rerender(<FinalSuggestions api={a} sessionId="two" version={0} disabled={false} onChoose={vi.fn()}/>);
 await waitFor(()=>expect(a.suggestionAvailability).toHaveBeenCalledTimes(2));
 await act(async()=>old(true));
 expect(screen.queryByRole('button',{name:'추천대사'})).toBeNull();expect(a.suggestions).not.toHaveBeenCalled();
});

it('discards availability from an old API runtime even with the same session id',async()=>{
 const a=api(),b=api();let old!:(value:boolean)=>void;
 vi.mocked(a.suggestionAvailability).mockImplementation(()=>new Promise(done=>{old=done;}));
 vi.mocked(b.suggestionAvailability).mockResolvedValue(false);
 const {rerender}=render(<FinalSuggestions api={a} sessionId="one" version={0} disabled={false} onChoose={vi.fn()}/>);
 rerender(<FinalSuggestions api={b} sessionId="one" version={0} disabled={false} onChoose={vi.fn()}/>);
 await waitFor(()=>expect(b.suggestionAvailability).toHaveBeenCalledExactlyOnceWith('one'));
 await act(async()=>old(true));
 expect(screen.queryByRole('button',{name:'추천대사'})).toBeNull();
 expect(a.suggestions).not.toHaveBeenCalled();expect(b.suggestions).not.toHaveBeenCalled();
});

it('discards late recommendations after the API runtime changes',async()=>{
 const a=api(),b=api();let old!:(value:string[])=>void;
 vi.mocked(a.suggestions).mockImplementation(()=>new Promise(done=>{old=done;}));
 const choose=vi.fn();const {rerender}=render(<FinalSuggestions api={a} sessionId="one" version={0} disabled={false} onChoose={choose}/>);
 fireEvent.click(await screen.findByRole('button',{name:'추천대사'}));
 rerender(<FinalSuggestions api={b} sessionId="one" version={0} disabled={false} onChoose={choose}/>);
 await screen.findByRole('button',{name:'추천대사'});await act(async()=>old(lines));
 expect(screen.queryByText(lines[0])).toBeNull();expect(screen.queryByLabelText('추천 대사 패널')).toBeNull();
 expect(b.suggestions).not.toHaveBeenCalled();expect(choose).not.toHaveBeenCalled();
});

it('keeps the existing disabled guard after availability succeeds',async()=>{
 const a=api();render(<FinalSuggestions api={a} sessionId="one" version={0} disabled={true} onChoose={vi.fn()}/>);
 const button=await screen.findByRole('button',{name:'추천대사'});
 expect((button as HTMLButtonElement).disabled).toBe(true);fireEvent.click(button);
 expect(a.suggestions).not.toHaveBeenCalled();
});

it('uses the authenticated strict availability adapter and rejects extra server fields',async()=>{
 new BackendSessionStorage(sessionStorage).create('one','synthetic-only-token');
 const fetcher=vi.fn().mockResolvedValueOnce(new Response(JSON.stringify({available:true}),{status:200}))
  .mockResolvedValueOnce(new Response(JSON.stringify({available:true,model:'not-public'}),{status:200}));
 const a=new FinalBackendApi(fetcher,sessionStorage);
 expect(await a.suggestionAvailability('one')).toBe(true);
 expect(fetcher.mock.calls[0][0]).toBe('/api/sessions/one/suggestions');
 expect(fetcher.mock.calls[0][1]).toMatchObject({method:'GET',headers:{Authorization:'Bearer synthetic-only-token'}});
 await expect(a.suggestionAvailability('one')).rejects.toMatchObject({code:'CONTRACT_MISMATCH'});
});

it('uses a finite 350-second recommendation POST timeout while GET profile LOG and turns keep their own budgets',async()=>{
 new BackendSessionStorage(sessionStorage).create('one','synthetic-only-token');
 const timeout=vi.spyOn(AbortSignal,'timeout').mockImplementation(()=>new AbortController().signal);
 const fetcher=vi.fn<typeof fetch>().mockImplementation(async(input,init)=>{
  const path=String(input);
  if(path.endsWith('/suggestions'))return new Response(JSON.stringify(init?.method==='POST'?{lines,state_version:0}:{available:true}),{status:200});
  if(path==='/api/health')return new Response(JSON.stringify({status:'ok',service:'duolink-backend',version:'fixture'}),{status:200});
  if(path.includes('/messages?'))return new Response(JSON.stringify({messages:[],next_before_id:null}),{status:200});
  return new Response(JSON.stringify({detail:{code:'SESSION_ENDED',message:'fixture'}}),{status:409});
 });
 const a=new FinalBackendApi(fetcher,sessionStorage,1234);
 await a.suggestions('one',0,'timeout_fixture');expect(timeout).toHaveBeenLastCalledWith(350_000);
 await a.suggestionAvailability('one');expect(timeout).toHaveBeenLastCalledWith(15_000);
 await a.health();expect(timeout).toHaveBeenLastCalledWith(15_000);
 await a.listMessages('one');expect(timeout).toHaveBeenLastCalledWith(15_000);
 await expect(a.updateProfile('one',viewFixture('one').final.profile!,0)).rejects.toMatchObject({code:'SESSION_ENDED'});
 expect(timeout).toHaveBeenLastCalledWith(15_000);
 const body={request_id:'timeout_turn',expected_state_version:0,message:'테스트 대화'};
 await expect(a.sendTurn('one',body)).rejects.toMatchObject({code:'SESSION_ENDED'});expect(timeout).toHaveBeenLastCalledWith(1234);
 const defaultApi=new FinalBackendApi(fetcher,sessionStorage);
 // Keep the same pending payload: this is a retry, not an unauthorized new request.
 await expect(defaultApi.sendTurn('one',body)).rejects.toMatchObject({code:'SESSION_ENDED'});
 expect(timeout).toHaveBeenLastCalledWith(370_000);
 expect(()=>new FinalBackendApi(fetcher,sessionStorage,370_001)).toThrow('Invalid turn timeout');
});
