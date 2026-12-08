// @vitest-environment jsdom
import {afterEach,expect,it,vi} from 'vitest';
import {cleanup,render,screen,fireEvent} from '@testing-library/react';
import {FinalGamePage,finalGameDate} from '../src/pages/FinalGamePage';
import {FinalBackendApi,type FinalView} from '../src/services/game/finalBackend';
afterEach(()=>{cleanup();vi.restoreAllMocks();sessionStorage.clear();});
it('renders the story date from game day without using the real current clock',()=>{
 expect(finalGameDate(0)).toBe('2026년 9월 2일');
 expect(finalGameDate(7)).toBe('2026년 9월 9일');
 expect(finalGameDate(30)).toBe('2026년 10월 2일');
});
it('shows authoritative date and situation without revealing score or a fabricated clock',async()=>{
 const api=new FinalBackendApi(vi.fn(),sessionStorage);
 const view={state:{session_id:'scene',state_version:7,story:{ending_id:null}},page:{messages:[],next_before_id:null},final:{day:7,chapter:2,chapter_title:'함께하는 팀 프로젝트',location_name:'도서관',character_name:'한서윤',opening_reply:'같이 살펴봐요.',situation:'발표 자료의 디자인 문제를 함께 수정할 수 있다.',scene_mapping:{remote:false}}} as unknown as FinalView;
 vi.spyOn(api,'savedSessionId').mockReturnValue('scene');vi.spyOn(api,'selectSession').mockImplementation(()=>{});vi.spyOn(api,'finalView').mockResolvedValue(view);vi.spyOn(api,'pendingRequest').mockReturnValue(null);
 render(<FinalGamePage api={api}/>);fireEvent.click(screen.getByRole('button',{name:'이 탭의 이야기 이어하기'}));await screen.findByRole('heading',{name:'도서관'});
 expect(screen.getByLabelText('현재 게임 날짜').textContent).toBe('2026년 9월 9일');expect(screen.getByText(view.final.situation!)).toBeTruthy();
 expect(screen.queryByText(/호감도|신뢰도|14:00/)).toBeNull();
});
