// @vitest-environment jsdom
import {cleanup,fireEvent,render,screen} from '@testing-library/react';
import {afterEach,expect,it,vi} from 'vitest';
import {FinalGamePage} from '../src/pages/FinalGamePage';
import {FinalBackendApi,type FinalView} from '../src/services/game/finalBackend';
import {GameApiError} from '../src/services/game/api';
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
it('passes only the exact public reported-experience notice through the real adapter',async()=>{
 const message='다른 사람에게 들은 말 때문에 속상한 상황이군요. 안전성 검사로 원문을 저장하지 않았습니다. 그 표현을 반복하지 않고 상황과 기분만 이야기해 주세요.';
 const fetcher=vi.fn().mockResolvedValue(new Response(JSON.stringify({detail:{code:'CONTENT_REJECTED',message}}),{status:502}));
 await expect(new FinalBackendApi(fetcher,sessionStorage).health()).rejects.toMatchObject({code:'CONTENT_REJECTED',message});
});
it('never forwards arbitrary server diagnostics as a content rejection',async()=>{
 const fetcher=vi.fn().mockResolvedValue(new Response(JSON.stringify({detail:{code:'CONTENT_REJECTED',message:'unsafe diagnostic <script>'}}),{status:502}));
 await expect(new FinalBackendApi(fetcher,sessionStorage).health()).rejects.toMatchObject({code:'CONTENT_REJECTED',message:'안전한 대화 범위에서 내용을 수정해 다시 보내 주세요.'});
});
it('shows safe server guidance for a rejected reported experience and allows editing',async()=>{
 const api=new FinalBackendApi(vi.fn(),sessionStorage);
 const view=viewFixture('one');
 mockSceneServices(api);
 vi.spyOn(api,'savedSessionId').mockReturnValue('one');vi.spyOn(api,'selectSession').mockImplementation(()=>{});vi.spyOn(api,'finalView').mockResolvedValue(view);vi.spyOn(api,'pendingRequest').mockReturnValue(null);
 const message='다른 사람에게 들은 말 때문에 속상한 상황이군요. 안전성 검사로 원문을 저장하지 않았습니다. 그 표현을 반복하지 않고 상황과 기분만 이야기해 주세요.';
 vi.spyOn(api,'sendTurn').mockRejectedValue(new GameApiError('CONTENT_REJECTED',message,false,502));vi.spyOn(api,'discardPending').mockImplementation(()=>{});
 render(<FinalGamePage api={api}/>);fireEvent.click(screen.getByRole('button',{name:'이 탭의 이야기 이어하기'}));await screen.findByRole('heading',{name:'강의실'});
 fireEvent.change(screen.getByLabelText('대화 입력'),{target:{value:'인용 상황'}});fireEvent.click(screen.getByRole('button',{name:'대사 보내기'}));await screen.findByText(message);
 expect((screen.getByLabelText('대화 입력') as HTMLTextAreaElement).readOnly).toBe(false);
});
