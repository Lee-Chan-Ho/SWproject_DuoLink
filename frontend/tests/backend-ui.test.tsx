// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { GamePage } from '../src/pages/GamePage';
import { GameStore } from '../src/state/gameStore';
import { BackendGameApi } from '../src/services/game/backend';
import { backendSnapshot } from '../src/services/game/backendSnapshotMapper';
import type { BackendState } from '../src/types/backendGame';
afterEach(cleanup);
const state:BackendState={session_id:'ui_session',state_version:1,world_id:'director_demo',scenario_version:2,scenario_digest:null,
 scene:{location_id:'location_01',character_id:'character_01',emotion:'happy',revision:1},
 story:{active_event_id:null,event_status:{},event_results:{},ending_id:'NORMAL'},relationships:{character_01:{affection:60,trust:60,status:'FRIENDS'}},pending_actions:[]};
it('backend view shows actual library with neutral placeholder, no office/campus catalog and no media/audio replay',async()=>{
 const fetcher=vi.fn(), api=new BackendGameApi(fetcher,sessionStorage);vi.spyOn(api,'savedSessionId').mockReturnValue('ui_session');
 vi.spyOn(api,'selectSession').mockImplementation(()=>{});vi.spyOn(api,'pendingRequest').mockReturnValue(null);
 vi.spyOn(api,'resumeSession').mockResolvedValue(backendSnapshot(state,[]));
 const audio=vi.spyOn(HTMLMediaElement.prototype,'play');const store=new GameStore(api);await store.resume();
 render(<GamePage store={store} mode="backend"/>);
 expect(screen.getByRole('heading',{name:'도서관'})).toBeTruthy();expect(screen.getByTestId('approved-scene').textContent).toContain('happy');
 expect(screen.getByText(/중립적인 임시 장면/)).toBeTruthy();expect(document.querySelector('img')).toBeNull();
 expect(fetcher).not.toHaveBeenCalled();expect(audio).not.toHaveBeenCalled();expect(screen.queryByRole('button',{name:'음성 설정'})).toBeNull();
 expect((screen.getByRole('textbox') as HTMLTextAreaElement).readOnly).toBe(true);
});
it('ending UI retains LOG and new-game navigation while blocking a new turn',async()=>{
 const api=new BackendGameApi(vi.fn(),sessionStorage);vi.spyOn(api,'savedSessionId').mockReturnValue('ui_session');vi.spyOn(api,'selectSession').mockImplementation(()=>{});
 vi.spyOn(api,'pendingRequest').mockReturnValue(null);vi.spyOn(api,'resumeSession').mockResolvedValue(backendSnapshot(state,[]));
 const list=vi.spyOn(api,'listMessages').mockResolvedValue({messages:[],next_before:null}),send=vi.spyOn(api,'sendTurn');
 const store=new GameStore(api);await store.resume();render(<GamePage store={store} mode="backend"/>);
 expect(screen.getByTestId('ending').textContent).toContain('노말 엔딩');fireEvent.click(screen.getByRole('button',{name:'대사 보내기'}));expect(send).not.toHaveBeenCalled();
 fireEvent.click(screen.getByRole('button',{name:'대화 기록'}));await waitFor(()=>expect(list).toHaveBeenCalled());
 fireEvent.click(screen.getByRole('button',{name:'대화 기록 닫기'}));fireEvent.click(screen.getByRole('button',{name:'새 게임 / 처음으로'}));expect(screen.getByRole('button',{name:'새로운 이야기 시작'})).toBeTruthy();
});
