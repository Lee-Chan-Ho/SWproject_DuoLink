// @vitest-environment jsdom
import {cleanup,fireEvent,render,screen,waitFor} from '@testing-library/react';
import {afterEach,expect,it,vi} from 'vitest';
import {FinalSuggestions} from '../src/components/FinalSuggestions';
import {FinalBackendApi,suggestionSchema} from '../src/services/game/finalBackend';
import type {FinalView} from '../src/services/game/finalBackend';
import {FinalGamePage} from '../src/pages/FinalGamePage';
import {GameApiError} from '../src/services/game/api';
import type {TurnRequest} from '../src/types/game';
afterEach(()=>{cleanup();vi.restoreAllMocks();});
const lines=['같이 자료를 살펴볼까요?','오늘 수업은 어땠어요?','요즘 어떤 음악을 들으세요?'];
function api(){const a=new FinalBackendApi(vi.fn(),sessionStorage);vi.spyOn(a,'suggestions').mockResolvedValue(lines);return a;}
it('opens on demand, picks editable draft without sending or automatic calls',async()=>{
 const a=api(),choose=vi.fn(),send=vi.spyOn(a,'sendTurn');
 render(<FinalSuggestions api={a} sessionId="one" version={2} disabled={false} onChoose={choose}/>);
 expect(a.suggestions).not.toHaveBeenCalled();
 fireEvent.click(screen.getByRole('button',{name:'추천대사'}));
 fireEvent.click(await screen.findByRole('button',{name:lines[0]}));
 expect(choose).toHaveBeenCalledWith(lines[0]);expect(send).not.toHaveBeenCalled();
 fireEvent.click(screen.getByRole('button',{name:'추천대사'}));
 expect(a.suggestions).toHaveBeenCalledTimes(1);
 fireEvent.click(screen.getByRole('button',{name:'추천 대사 새로고침'}));
 await waitFor(()=>expect(a.suggestions).toHaveBeenCalledTimes(2));
 expect(vi.mocked(a.suggestions).mock.calls[1][3]).toBe(true);
});
it('invalidates late results on version/session changes',async()=>{
 const a=api();let done!:(lines:string[])=>void;
 vi.mocked(a.suggestions).mockImplementation(()=>new Promise(resolve=>{done=resolve;}));
 const {rerender}=render(<FinalSuggestions api={a} sessionId="one" version={2} disabled={false} onChoose={vi.fn()}/>);
 fireEvent.click(screen.getByRole('button',{name:'추천대사'}));
 rerender(<FinalSuggestions api={a} sessionId="two" version={0} disabled={false} onChoose={vi.fn()}/>);
 done(lines);await Promise.resolve();expect(screen.queryByText(lines[0])).toBeNull();
 expect(screen.queryByLabelText('추천 대사 패널')).toBeNull();
});
it('prevents duplicate calls and supports Escape',async()=>{
 const a=api();let done!:(lines:string[])=>void;
 vi.mocked(a.suggestions).mockImplementation(()=>new Promise(resolve=>{done=resolve;}));
 render(<FinalSuggestions api={a} sessionId="one" version={2} disabled={false} onChoose={vi.fn()}/>);
 fireEvent.click(screen.getByRole('button',{name:'추천대사'}));
 fireEvent.click(screen.getByRole('button',{name:'추천 대사 새로고침'}));
 expect(a.suggestions).toHaveBeenCalledTimes(1);done(lines);
 await screen.findByText(lines[0]);fireEvent.keyDown(screen.getByLabelText('추천 대사 패널'),{key:'Escape'});
 expect(screen.queryByLabelText('추천 대사 패널')).toBeNull();
});
it('retries failed requests with same identity and leaves free draft alone',async()=>{
 const a=api(),choose=vi.fn();vi.mocked(a.suggestions).mockRejectedValueOnce(new Error('offline'));
 render(<FinalSuggestions api={a} sessionId="one" version={2} disabled={false} onChoose={choose}/>);
 fireEvent.click(screen.getByRole('button',{name:'추천대사'}));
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
 const view={state:{session_id:'one',state_version:0,story:{ending_id:null}},page:{messages:[],next_before_id:null},
  final:{chapter:1,chapter_title:'첫 만남',location_name:'강의실',character_name:'한서윤',opening_reply:'반가워요.',situation:'수업입니다.',scene_mapping:{remote:false}}} as unknown as FinalView;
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
