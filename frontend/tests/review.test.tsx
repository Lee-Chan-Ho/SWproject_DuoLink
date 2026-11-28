// @vitest-environment jsdom
import { afterEach, expect, it, vi } from 'vitest';
import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { ReviewPage } from '../src/pages/ReviewPage';
import { ReviewApi, ReviewError, type ReviewAsset } from '../src/services/review';

afterEach(() => { cleanup(); vi.restoreAllMocks(); });
const asset: ReviewAsset = { asset_id: 'asset_a', version: 1, purpose: 'BACKGROUND', width: 1024, height: 576, mode: 'RGB', transparent: 0, quality_status: 'REVIEW_PENDING', context_id: 'context_a' };
function setup(value = asset, onBack?: () => void) {
  const api = new ReviewApi();
  vi.spyOn(api, 'connect').mockResolvedValue(); vi.spyOn(api, 'list').mockResolvedValue([value]);
  vi.spyOn(api, 'content').mockReturnValue('/test-image.png');
  const decide = vi.spyOn(api, 'decide').mockResolvedValue({ asset_version: 2, quality_status: 'ACCEPTED', presentation: 'APPLIED' });
  const regenerate = vi.spyOn(api, 'regenerate').mockResolvedValue({ request_id: 'regen', status: 'AWAITING_CONTEXT_COMMIT', generation_started: false });
  render(<ReviewPage api={api} onBack={onBack} />);
  return { api, decide, regenerate };
}
async function select() { fireEvent.click(await screen.findByRole('button', { name: /1024 × 576/ })); await screen.findByLabelText('검토·재생성 사유 (필수)'); }
function fill() {
  fireEvent.change(screen.getByLabelText('검토·재생성 사유 (필수)'), { target: { value: '장면과 구도를 확인했습니다.' } });
  for (const label of ['장면 적합성', '구도', '스타일']) fireEvent.click(screen.getByLabelText(label));
}

it('requires decoded preview, reason and all checks before versioned approval', async () => {
  const { decide } = setup(); await select(); fill();
  const approve = screen.getByRole('button', { name: '품질 승인' }) as HTMLButtonElement;
  expect(approve.disabled).toBe(true);
  fireEvent.load(screen.getByAltText('검토 대상 생성 이미지'));
  fireEvent.click(approve);
  await screen.findByText(/품질 승인 완료 · 서버에 저장했습니다/);
  expect(decide).toHaveBeenCalledOnce();
  expect(decide.mock.calls[0][0]).toMatchObject({ asset_id: 'asset_a', expected_asset_version: 1, decision: 'APPROVE', checks: { scene_fit: true, composition: true, style: true } });
  expect(screen.getByRole('status').textContent).toContain('공개·공유 승인은 별도');
});

it('returns through the back action without ending the login or review session', async () => {
  const back = vi.fn(), { api } = setup(asset, back);
  const logout = vi.spyOn(api, 'logout').mockResolvedValue();
  fireEvent.click(await screen.findByRole('button', { name: '뒤로가기' }));
  expect(back).toHaveBeenCalledOnce(); expect(logout).not.toHaveBeenCalled();
  expect(screen.queryByRole('button', { name: '세션 종료' })).toBeNull();
});

it('retains immutable request after lost response and retries the same id', async () => {
  const { decide } = setup(); decide.mockRejectedValueOnce(new ReviewError('CONNECTION_UNKNOWN', true));
  await select(); fill(); fireEvent.click(screen.getByRole('button', { name: '거절' }));
  fireEvent.click(await screen.findByRole('button', { name: '같은 요청 다시 확인' }));
  await waitFor(() => expect(decide).toHaveBeenCalledTimes(2));
  expect(decide.mock.calls[0][0]).toEqual(decide.mock.calls[1][0]);
});

it('requires character alpha checks, rejects on preview failure and stores regeneration without execution', async () => {
  const { regenerate } = setup({ ...asset, purpose: 'CHARACTER', transparent: 1 });
  await select(); fill(); fireEvent.error(screen.getByAltText('검토 대상 생성 이미지'));
  expect(screen.getByLabelText('투명 경계·배경 제거')).toBeTruthy();
  expect((screen.getByRole('button', { name: '품질 승인' }) as HTMLButtonElement).disabled).toBe(true);
  fireEvent.click(screen.getByRole('button', { name: '재생성 요청 저장' }));
  await screen.findByText(/GPU 생성은 시작되지 않았습니다/);
  expect(regenerate).toHaveBeenCalledOnce();
});

it('stale version blocks further approval and keeps visible recovery guidance', async () => {
  const { decide } = setup(); decide.mockRejectedValueOnce(new ReviewError('ASSET_VERSION_CONFLICT'));
  await select(); fill(); fireEvent.load(screen.getByAltText('검토 대상 생성 이미지'));
  fireEvent.click(screen.getByRole('button', { name: '품질 승인' }));
  expect((await screen.findByRole('alert')).textContent).toContain('다른 검토자');
  expect((screen.getByRole('button', { name: '품질 승인' }) as HTMLButtonElement).disabled).toBe(true);
});

it('explains each missing approval requirement beside the action buttons', async () => {
  setup(); await select();
  const hint = screen.getByText(/승인하려면 다음을 완료해 주세요/);
  expect(hint.textContent).toContain('이미지 로딩 완료'); expect(hint.textContent).toContain('검토 사유 입력');
  fill(); fireEvent.load(screen.getByAltText('검토 대상 생성 이미지'));
  expect(screen.getByText('승인 준비가 완료되었습니다.')).toBeTruthy();
  expect((screen.getByRole('button', { name: '품질 승인' }) as HTMLButtonElement).disabled).toBe(false);
});

it('shows progress immediately at the clicked action and persistent completion after a slow approval', async () => {
  const { api, decide } = setup();
  let finish!: (value: { asset_version: number; quality_status: string; presentation: string }) => void;
  decide.mockImplementation(() => new Promise(resolve => { finish = resolve; }));
  await select(); fill(); fireEvent.load(screen.getByAltText('검토 대상 생성 이미지'));
  vi.spyOn(api, 'list').mockResolvedValue([]);
  fireEvent.click(screen.getByRole('button', { name: '품질 승인' }));
  const panel = document.querySelector<HTMLElement>('.review-action-panel')!;
  expect((within(panel).getByRole('button', { name: '승인 처리 중…' }) as HTMLButtonElement).disabled).toBe(true);
  expect(within(panel).getByRole('status').textContent).toContain('품질 승인 요청을 처리');
  expect(decide).toHaveBeenCalledOnce();
  await act(async () => finish({ asset_version: 2, quality_status: 'ACCEPTED', presentation: 'NOT_APPLIED' }));
  const done = within(panel).getByRole('button', { name: '승인 완료' }) as HTMLButtonElement;
  expect(done.disabled).toBe(true); expect(screen.getByText('대기 이미지 0')).toBeTruthy();
  expect(within(panel).getByRole('status').textContent).toContain('서버에 저장');
  expect(document.activeElement).toBe(within(panel).getByRole('status'));
});

it('keeps successful approval visible even when the following list refresh fails', async () => {
  const { api, decide } = setup(); await select(); fill(); fireEvent.load(screen.getByAltText('검토 대상 생성 이미지'));
  vi.spyOn(api, 'list').mockRejectedValue(new Error('refresh failed'));
  fireEvent.click(screen.getByRole('button', { name: '품질 승인' }));
  const feedback = await screen.findByRole('alert');
  expect(feedback.textContent).toContain('품질 승인 완료'); expect(feedback.textContent).toContain('목록을 갱신하지 못했습니다');
  expect((screen.getByRole('button', { name: '승인 완료' }) as HTMLButtonElement).disabled).toBe(true);
  expect(decide).toHaveBeenCalledOnce();
});
