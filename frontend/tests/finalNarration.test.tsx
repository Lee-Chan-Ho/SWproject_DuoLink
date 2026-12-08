// @vitest-environment jsdom
import {afterEach,expect,it,vi} from 'vitest';
import {cleanup,render,screen,fireEvent} from '@testing-library/react';
import {FinalGamePage} from '../src/pages/FinalGamePage';
import {FinalBackendApi,type FinalView} from '../src/services/game/finalBackend';
import {timelinePageSchema} from '../src/types/finalTimeline';
afterEach(()=>{cleanup();sessionStorage.clear();vi.restoreAllMocks();});
it('renders persisted narration in sequence without a character speaker and restores it on resume',async()=>{
 const api=new FinalBackendApi(vi.fn(),sessionStorage);
 const timeline=timelinePageSchema.parse({session_id:'n',state_version:3,next_before:null,entries:[
  {order:100,turn_id:'turn',kind:'PLAYER',content:'같이 수정해요.'},
  {order:101,turn_id:'turn',kind:'NARRATION',content:'두 사람은 자료를 함께 손보았다.'},
  {order:200,turn_id:'turn',kind:'CHARACTER',content:'훨씬 읽기 편해졌어요.'},
 ]});
 const view={state:{session_id:'n',state_version:3,story:{ending_id:null}},page:{messages:[{message_id:1,speaker:'PLAYER',content:'같이 수정해요.'}],next_before_id:null},timeline,
 final:{day:7,chapter:2,chapter_title:'함께하는 팀 프로젝트',location_name:'도서관',character_name:'한서윤',opening_reply:'안녕하세요.',situation:'자료를 살펴본다.',scene_mapping:{remote:false}}} as unknown as FinalView;
 vi.spyOn(api,'savedSessionId').mockReturnValue('n');vi.spyOn(api,'selectSession').mockImplementation(()=>{});vi.spyOn(api,'pendingRequest').mockReturnValue(null);vi.spyOn(api,'finalView').mockResolvedValue(view);
 const mount=()=>render(<FinalGamePage api={api}/>);
 let ui=mount();fireEvent.click(screen.getByRole('button',{name:'이 탭의 이야기 이어하기'}));
 await screen.findByLabelText('상황 묘사');
 expect(Array.from(document.querySelectorAll('.dialogue-card article')).map(x=>x.textContent)).toEqual(['나같이 수정해요.','두 사람은 자료를 함께 손보았다.','한서윤훨씬 읽기 편해졌어요.']);
 expect(screen.getByLabelText('상황 묘사').querySelector('.speaker')).toBeNull();
 fireEvent.click(screen.getByRole('button',{name:'LOG · 대화 기록'}));expect(screen.getAllByLabelText('상황 묘사')).toHaveLength(1);
 ui.unmount();ui=mount();fireEvent.click(screen.getByRole('button',{name:'이 탭의 이야기 이어하기'}));expect(await screen.findByText('두 사람은 자료를 함께 손보았다.')).toBeTruthy();
});
it('keeps narration out of the legacy speaker contract and rejects unknown timeline fields',()=>{
 expect(timelinePageSchema.safeParse({session_id:'n',state_version:1,next_before:null,entries:[{order:1,turn_id:'x',kind:'NARRATION',content:'scene',character_id:'character_01'}]}).success).toBe(false);
});
