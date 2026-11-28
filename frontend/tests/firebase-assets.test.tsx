// @vitest-environment jsdom
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor, act } from '@testing-library/react';
import { FirebaseAssetsPage } from '../src/pages/FirebaseAssetsPage';
import { loadCatalog, loadAssetImage, loadAudit } from '../src/services/firebaseMedia';
vi.mock('../src/services/firebaseMedia', () => ({
  emptyFilter: { query: '', purpose: '', quality: '', lifecycle: '' },
  loadCatalog: vi.fn(), loadAssetImage: vi.fn(), loadAudit: vi.fn(),
}));
vi.mock('../src/services/firebaseAuth', () => ({ firebaseMessage: () => '서버 연결 오류' }));
const item = (id: string) => ({ asset_id: id, purpose: 'BACKGROUND', style_id: 'realistic', width: 8, height: 8, content_path: '/api/assets/' + id + '/content' });
const list = vi.mocked(loadCatalog), image = vi.mocked(loadAssetImage), audit = vi.mocked(loadAudit);
beforeEach(() => {
  vi.resetAllMocks();
  vi.stubGlobal('URL', { revokeObjectURL: vi.fn() });
  audit.mockResolvedValue({ events: [], next_after: null });
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

it('uses server cursors in both directions and distinguishes load errors from empty results', async () => {
  list.mockResolvedValueOnce({ assets: [item('first')], next_after: 'first' })
    .mockResolvedValueOnce({ assets: [item('second')], next_after: null })
    .mockRejectedValueOnce(new Error('offline'));
  render(<FirebaseAssetsPage />);
  expect(screen.getByRole('status').textContent).toContain('불러오고');
  await screen.findByText('first'); fireEvent.click(screen.getByRole('button', { name: '다음 페이지' }));
  await screen.findByText('second');
  expect(list.mock.calls[1]?.slice(0, 2)).toEqual([false, 'first']);
  fireEvent.click(screen.getByRole('button', { name: '이전 페이지' }));
  await screen.findByRole('alert');
  expect(list.mock.calls[2]?.slice(0, 2)).toEqual([false, '']);
  expect(screen.queryByText('조건에 맞는 자산이 없습니다.')).toBeNull();
});

it('discards an image fetched for an earlier selection and disallows pending originals', async () => {
  let resolveImage!: (url: string) => void;
  image.mockImplementation(() => new Promise(resolve => { resolveImage = resolve; }));
  list.mockResolvedValue({ assets: [item('approved'), { ...item('pending'), content_path: null }], next_after: null });
  render(<FirebaseAssetsPage />);
  fireEvent.click((await screen.findByText('approved')).closest('button')!);
  fireEvent.click(screen.getByRole('button', { name: '원본 보기' }));
  fireEvent.click(screen.getByText('pending').closest('button')!);
  await act(async () => { resolveImage('blob:old-selection'); });
  expect(URL.revokeObjectURL).toHaveBeenCalledWith('blob:old-selection');
  expect(screen.queryByRole('img')).toBeNull();
  expect((screen.getByRole('button', { name: 'PNG 다운로드' }) as HTMLButtonElement).disabled).toBe(true);
});

it('submits administrator filters to the server and refreshes audit after original access', async () => {
  list.mockResolvedValue({ assets: [{ ...item('admin-result'), version: 1, quality_status: 'ACCEPTED', lifecycle: 'ACTIVE', owner_status: 'ACTIVE' }], next_after: null });
  image.mockResolvedValue('blob:authorized');
  render(<FirebaseAssetsPage administrator />);
  await screen.findByText('admin-result');
  fireEvent.change(screen.getByLabelText('장면·자산 검색'), { target: { value: 'school' } });
  fireEvent.change(screen.getByLabelText('품질 상태'), { target: { value: 'ACCEPTED' } });
  fireEvent.click(screen.getByRole('button', { name: '검색' }));
  await waitFor(() => expect(list).toHaveBeenLastCalledWith(true, '', { query: 'school', quality: 'ACCEPTED', purpose: '', lifecycle: '' }, expect.any(AbortSignal)));
  fireEvent.click((await screen.findByText('admin-result')).closest('button')!);
  fireEvent.click(screen.getByRole('button', { name: '원본 보기' }));
  expect((await screen.findByRole('img')).getAttribute('src')).toBe('blob:authorized');
  await waitFor(() => expect(audit).toHaveBeenCalledTimes(2));
  expect(image).toHaveBeenCalledWith(true, 'admin-result', expect.any(AbortSignal));
});

it('aborts view reads on departure and discards an original that ignores cancellation', async () => {
  let deliver!: (url: string) => void;
  image.mockImplementation(() => new Promise(resolve => { deliver = resolve; }));
  list.mockResolvedValue({ assets: [item('leaving')], next_after: null });
  const view = render(<FirebaseAssetsPage administrator />);
  fireEvent.click((await screen.findByText('leaving')).closest('button')!);
  // Administrator availability uses the server lifecycle/owner status.
  view.unmount();
  expect(list.mock.calls[0]![3]?.aborted).toBe(true);
  expect(audit.mock.calls[0]![1]?.aborted).toBe(true);
  list.mockResolvedValue({ assets: [item('leaving')], next_after: null });
  const ownerView = render(<FirebaseAssetsPage />);
  fireEvent.click((await screen.findByText('leaving')).closest('button')!);
  fireEvent.click(screen.getByRole('button', { name: '원본 보기' }));
  ownerView.unmount();
  expect(image.mock.calls[0]![2]?.aborted).toBe(true);
  await act(async () => { deliver('blob:departed'); });
  expect(URL.revokeObjectURL).toHaveBeenCalledWith('blob:departed');
});
