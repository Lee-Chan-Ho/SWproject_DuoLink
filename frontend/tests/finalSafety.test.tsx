// @vitest-environment jsdom
import {cleanup,fireEvent,render,screen} from '@testing-library/react';
import {afterEach,expect,it,vi} from 'vitest';
import {FinalGamePage} from '../src/pages/FinalGamePage';
import {FinalBackendApi,type FinalView} from '../src/services/game/finalBackend';
import {GameApiError} from '../src/services/game/api';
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
 const view={state:{session_id:'one',state_version:0,story:{ending_id:null}},page:{messages:[],next_before_id:null},final:{chapter:1,chapter_title:'첫 만남',location_name:'강의실',character_name:'한서윤',opening_reply:'반가워요.',situation:'수업입니다.',scene_mapping:{remote:false}}} as unknown as FinalView;
 vi.spyOn(api,'savedSessionId').mockReturnValue('one');vi.spyOn(api,'selectSession').mockImplementation(()=>{});vi.spyOn(api,'finalView').mockResolvedValue(view);vi.spyOn(api,'pendingRequest').mockReturnValue(null);
 const message='다른 사람에게 들은 말 때문에 속상한 상황이군요. 그 표현을 반복하지 않고 상황과 기분만 이야기해 주세요.';
 vi.spyOn(api,'sendTurn').mockRejectedValue(new GameApiError('CONTENT_REJECTED',message,false,502));vi.spyOn(api,'discardPending').mockImplementation(()=>{});
 render(<FinalGamePage api={api}/>);fireEvent.click(screen.getByRole('button',{name:'이 탭의 이야기 이어하기'}));await screen.findByRole('heading',{name:'강의실'});
 fireEvent.change(screen.getByLabelText('대화 입력'),{target:{value:'인용 상황'}});fireEvent.click(screen.getByRole('button',{name:'대사 보내기'}));await screen.findByText(message);
 expect((screen.getByLabelText('대화 입력') as HTMLTextAreaElement).readOnly).toBe(false);
});
