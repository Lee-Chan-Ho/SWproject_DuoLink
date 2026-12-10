// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { GamePage } from '../src/pages/GamePage';
import { GameStore } from '../src/state/gameStore';
import { MockGameApi } from '../src/services/game/mock';

afterEach(cleanup);
async function setup() {
  const api=new MockGameApi();const store=new GameStore(api);await store.start();store.setDraft('작성 중인 입력');
  render(<GamePage store={store} mode="mock" />);
  const trigger=screen.getByRole('button',{name:'대화 기록'});trigger.focus();
  return {api,store,trigger};
}
describe('independent LOG dialog',()=>{
  it('opens with keyboard focus, shows confirmed dialogue, and restores focus/draft on Escape',async()=>{
    const {store,trigger}=await setup();const state=store.getSnapshot();fireEvent.click(trigger);
    const dialog=await screen.findByRole('dialog',{name:'우리의 대화 기록'});
    await within(dialog).findByText('연결 검증을 위한 테스트 대사입니다.');
    expect(document.activeElement).toBe(within(dialog).getByRole('button',{name:'대화 기록 닫기'}));
    fireEvent.keyDown(dialog,{key:'Escape'});await waitFor(()=>expect(screen.queryByRole('dialog')).toBeNull());
    expect(document.activeElement).toBe(trigger);expect(store.getSnapshot()).toBe(state);
    expect((screen.getByLabelText('당신의 대사') as HTMLTextAreaElement).value).toBe('작성 중인 입력');
  });
  it('keeps a LOG read failure separate from the current scene and retries the same page',async()=>{
    const {api,store,trigger}=await setup();const original=api.listMessages.bind(api);
    const read=vi.spyOn(api,'listMessages').mockRejectedValueOnce(new Error('offline')).mockImplementation(original);
    // mockImplementation resets the default but the one-shot rejection remains queued.
    const before=store.getSnapshot();fireEvent.click(trigger);
    const dialog=await screen.findByRole('dialog');await within(dialog).findByRole('alert');
    expect(store.getSnapshot()).toBe(before);fireEvent.click(within(dialog).getByRole('button',{name:'다시 불러오기'}));
    await within(dialog).findByText('연결 검증을 위한 테스트 대사입니다.');expect(read).toHaveBeenCalledTimes(2);
    expect(store.getSnapshot()).toBe(before);
  });
  it('merges an overlapping older page without duplicating messages',async()=>{
    const {api,trigger}=await setup();const base=(await api.listMessages((await api.resumeSession(api.savedSessionId()!)).session_id)).messages[0];
    vi.spyOn(api,'listMessages').mockResolvedValueOnce({messages:[{...base,message_id:'m2',sequence:2}],next_before:'2'})
      .mockResolvedValueOnce({messages:[{...base,message_id:'m1',sequence:1},{...base,message_id:'m2',sequence:2}],next_before:null});
    fireEvent.click(trigger);const dialog=await screen.findByRole('dialog');
    fireEvent.click(await within(dialog).findByRole('button',{name:'이전 대화 더 보기'}));
    await waitFor(()=>expect(within(dialog).getAllByRole('listitem')).toHaveLength(2));
    expect(within(dialog).getByText('대화 기록의 시작입니다.')).toBeTruthy();
  });
});
