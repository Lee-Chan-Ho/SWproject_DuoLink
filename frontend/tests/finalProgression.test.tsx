// @vitest-environment jsdom
import {afterEach,expect,it,vi} from 'vitest';
import {cleanup,render,screen,fireEvent} from '@testing-library/react';
import {FinalGamePage,finalGameDate} from '../src/pages/FinalGamePage';
import {FinalBackendApi,type FinalView} from '../src/services/game/finalBackend';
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

afterEach(()=>{cleanup();vi.restoreAllMocks();sessionStorage.clear();});
it('renders the story date from game day without using the real current clock',()=>{
 expect(finalGameDate(0)).toBe('2026년 9월 2일');
 expect(finalGameDate(7)).toBe('2026년 9월 9일');
 expect(finalGameDate(30)).toBe('2026년 10월 2일');
});
it('shows authoritative date and situation without revealing score or a fabricated clock',async()=>{
 const api=new FinalBackendApi(vi.fn(),sessionStorage);
 const view=viewFixture('scene',7,7);
 view.state.scene.location_id='loc_library';view.final.scene_mapping.location_id='loc_library';
 view.final.chapter=2;view.final.chapter_title='함께하는 팀 프로젝트';view.final.location_name='도서관';
 view.final.situation='발표 자료의 디자인 문제를 함께 수정할 수 있다.';
 mockSceneServices(api);
 vi.spyOn(api,'savedSessionId').mockReturnValue('scene');vi.spyOn(api,'selectSession').mockImplementation(()=>{});vi.spyOn(api,'finalView').mockResolvedValue(view);vi.spyOn(api,'pendingRequest').mockReturnValue(null);
 render(<FinalGamePage api={api}/>);fireEvent.click(screen.getByRole('button',{name:'이 탭의 이야기 이어하기'}));await screen.findByRole('heading',{name:'도서관'});
 expect(screen.getByLabelText('현재 게임 날짜').textContent).toBe('2026년 9월 9일');expect(screen.getByText(view.final.situation!)).toBeTruthy();
 expect(screen.queryByText(/호감도|신뢰도|event_01_first_meeting|14:00/)).toBeNull();
});
