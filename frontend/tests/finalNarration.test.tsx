// @vitest-environment jsdom
import {afterEach,expect,it,vi} from 'vitest';
import {cleanup,render,screen,fireEvent,within} from '@testing-library/react';
import {FinalGamePage} from '../src/pages/FinalGamePage';
import {FinalBackendApi,type FinalView} from '../src/services/game/finalBackend';
import {timelinePageSchema} from '../src/types/finalTimeline';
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
it('renders persisted narration in sequence without a character speaker and restores it on resume',async()=>{
 const api=new FinalBackendApi(vi.fn(),sessionStorage);
 const timeline=timelinePageSchema.parse({session_id:'n',state_version:3,next_before:null,entries:[
  {order:100,turn_id:'turn',kind:'PLAYER',content:'같이 수정해요.'},
  {order:101,turn_id:'turn',kind:'NARRATION',content:'두 사람은 자료를 함께 손보았다.'},
  {order:200,turn_id:'turn',kind:'CHARACTER',content:'훨씬 읽기 편해졌어요.'},
 ]});
 const view=viewFixture('n',3,7);
 view.timeline=timeline;
 view.state.scene.location_id='loc_library';
 view.final.scene_mapping.location_id='loc_library';
 view.final.chapter=2;view.final.chapter_title='함께하는 팀 프로젝트';view.final.location_name='도서관';
 view.page=backendPageSchema.parse({messages:[
  {message_id:1,turn_id:'turn',created_at:'2026-09-09T00:00:00Z',speaker:'PLAYER',character_id:null,content:timeline.entries[0].content},
  {message_id:2,turn_id:'turn',created_at:'2026-09-09T00:00:00Z',speaker:'CHARACTER',character_id:'character_01',content:timeline.entries[2].content},
 ],next_before_id:null});
 mockSceneServices(api);
 vi.spyOn(api,'savedSessionId').mockReturnValue('n');vi.spyOn(api,'selectSession').mockImplementation(()=>{});vi.spyOn(api,'pendingRequest').mockReturnValue(null);vi.spyOn(api,'finalView').mockResolvedValue(view);
 const mount=()=>render(<FinalGamePage api={api}/>);
 let ui=mount();fireEvent.click(screen.getByRole('button',{name:'이 탭의 이야기 이어하기'}));
 const current=await screen.findByLabelText('현재 턴의 대화와 상황');
 const rows=Array.from(current.querySelectorAll('article'));
 expect(rows).toHaveLength(3);
 expect(rows.map(row=>row.querySelector('p')?.textContent)).toEqual(timeline.entries.map(entry=>entry.content));
 for(const entry of timeline.entries)expect(within(current).getAllByText(entry.content)).toHaveLength(1);
 expect(within(current).getByLabelText('상황 묘사').querySelector('.final-speaker')).toBeNull();
 expect(rows[0].querySelector('.final-speaker')?.textContent).toBe('나');
 expect(rows[2].querySelector('.final-speaker')?.textContent).toBe('한서윤');
 fireEvent.click(screen.getByRole('button',{name:'챕터 2'}));
 fireEvent.click(screen.getByRole('button',{name:'LOG · 대화 기록'}));
 const log=within(screen.getByRole('dialog'));
 await log.findByText(timeline.entries[1].content);
 expect(log.getAllByLabelText('상황 묘사')).toHaveLength(1);
 expect(log.getAllByText(timeline.entries[1].content)).toHaveLength(1);
 const logRows=Array.from(log.getByLabelText('대화 기록 목록').querySelectorAll('li'));
 expect(logRows.map(row=>row.querySelector('p')?.textContent).filter(text=>timeline.entries.some(entry=>entry.content===text)))
  .toEqual(timeline.entries.map(entry=>entry.content));
 ui.unmount();ui=mount();fireEvent.click(screen.getByRole('button',{name:'이 탭의 이야기 이어하기'}));
 const restored=await screen.findByLabelText('현재 턴의 대화와 상황');
 expect(within(restored).getAllByText(timeline.entries[1].content)).toHaveLength(1);
 expect(Array.from(restored.querySelectorAll('article')).map(row=>row.querySelector('p')?.textContent))
  .toEqual(timeline.entries.map(entry=>entry.content));
});
it('keeps narration out of the legacy speaker contract and rejects unknown timeline fields',()=>{
 expect(timelinePageSchema.safeParse({session_id:'n',state_version:1,next_before:null,entries:[{order:1,turn_id:'x',kind:'NARRATION',content:'scene',character_id:'character_01'}]}).success).toBe(false);
});
