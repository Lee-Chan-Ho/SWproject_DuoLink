// @vitest-environment jsdom
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { AdminAuditPage } from '../src/pages/AdminAuditPage';
import { loadAudit, loadCatalog } from '../src/services/firebaseMedia';
vi.mock('../src/services/firebaseMedia', () => ({loadAudit:vi.fn(),loadCatalog:vi.fn()}));
vi.mock('../src/services/firebaseAuth', () => ({firebaseMessage:()=> '이력 연결 오류'}));
const load=vi.mocked(loadAudit);
const event=(id:number) => ({access_id:id,actor_id:'admin_'+id,asset_id:'image_'+id,asset_version:2,created_at:1800000000+id});
beforeEach(()=>vi.resetAllMocks());afterEach(cleanup);
it('loads audit independently, appends server cursor pages, and refreshes from the start',async()=>{
  load.mockResolvedValueOnce({events:[event(1)],next_after:1}).mockResolvedValueOnce({events:[event(2)],next_after:null})
    .mockResolvedValueOnce({events:[event(3)],next_after:null});
  render(<AdminAuditPage />);await screen.findByText('admin_1');
  expect(loadCatalog).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole('button',{name:'이력 더 보기'}));await screen.findByText('admin_2');
  expect(load.mock.calls[1][0]).toBe(1);expect(screen.getByText('admin_1')).toBeTruthy();
  fireEvent.click(screen.getByRole('button',{name:'이력 새로고침'}));await screen.findByText('admin_3');
  expect(load.mock.calls[2][0]).toBe(0);expect(screen.queryByText('admin_1')).toBeNull();
});
it('preserves already loaded rows when a later page fails and allows the same page to retry',async()=>{
  load.mockResolvedValueOnce({events:[event(1)],next_after:1}).mockRejectedValueOnce(new Error('offline'))
    .mockResolvedValueOnce({events:[event(2)],next_after:null});
  render(<AdminAuditPage />);await screen.findByText('admin_1');
  fireEvent.click(screen.getByRole('button',{name:'이력 더 보기'}));await screen.findByRole('alert');
  expect(screen.getByText('admin_1')).toBeTruthy();expect(screen.queryByText('기록이 없습니다.')).toBeNull();
  fireEvent.click(screen.getByRole('button',{name:'이력 더 보기'}));await screen.findByText('admin_2');
  expect(load.mock.calls[2][0]).toBe(1);
});
it('distinguishes first-page failure from an empty history and aborts reads on departure',async()=>{
  load.mockRejectedValueOnce(new Error('offline')).mockResolvedValueOnce({events:[],next_after:null});
  const view=render(<AdminAuditPage />);await screen.findByRole('alert');expect(screen.queryByText('기록이 없습니다.')).toBeNull();
  fireEvent.click(screen.getByRole('button',{name:'이력 새로고침'}));await screen.findByText('기록이 없습니다.');
  view.unmount();expect(load.mock.calls[1][1]?.aborted).toBe(true);
  let deliver!:(value:{events:ReturnType<typeof event>[];next_after:null})=>void;
  load.mockImplementationOnce(()=>new Promise(resolve=>{deliver=resolve;}));
  const next=render(<AdminAuditPage />);await waitFor(()=>expect(load).toHaveBeenCalledTimes(3));next.unmount();
  expect(load.mock.calls[2][1]?.aborted).toBe(true);
  await act(async()=>deliver({events:[event(4)],next_after:null}));
});
