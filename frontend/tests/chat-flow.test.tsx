// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { GamePage } from '../src/pages/GamePage';
import { GameStore } from '../src/state/gameStore';
import { MockGameApi } from '../src/services/game/mock';
import { GameApiError } from '../src/services/game/api';

afterEach(cleanup);
async function start() {
  const api = new MockGameApi(); const store = new GameStore(api);
  render(<GamePage store={store} mode="mock" />);
  fireEvent.click(screen.getByRole('button', { name: /새로운 이야기 시작/ }));
  return { api, store, input: await screen.findByLabelText<HTMLTextAreaElement>('당신의 대사') };
}

describe('chat recovery UI', () => {
  it('preserves an unresolved draft and confirms the same committed turn through the recovery button', async () => {
    const { api, store, input } = await start(); const original = api.sendTurn.bind(api);
    const send = vi.spyOn(api, 'sendTurn').mockImplementationOnce(async (session, request) => {
      await original(session, request); throw new GameApiError('NETWORK_UNCONFIRMED', '', true);
    });
    fireEvent.change(input, { target: { value: '유실된 응답의 입력' } });
    fireEvent.click(screen.getByRole('button', { name: /대사 보내기/ }));
    await screen.findByRole('alert'); expect(input.value).toBe('유실된 응답의 입력'); expect(input.readOnly).toBe(true);
    const dialogue = within(document.querySelector<HTMLElement>('.dialogue-card')!);
    expect(dialogue.queryByText('유실된 응답의 입력')).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: '처리 결과 확인' }));
    await waitFor(() => expect(input.value).toBe(''));
    expect(dialogue.getByText('유실된 응답의 입력')).toBeTruthy();
    expect(store.getSnapshot().messages).toHaveLength(3); expect(send).toHaveBeenCalledOnce();
  });
  it('keeps a definitively failed draft editable and restores input focus', async () => {
    const { api, input } = await start();
    vi.spyOn(api, 'sendTurn').mockImplementation(async (_session, request) => ({
      status: 'FAILED', request_id: request.request_id, code: 'TEMPORARY_FAILURE', retryable: true,
    }));
    fireEvent.change(input, { target: { value: '다시 보낼 입력' } });
    fireEvent.click(screen.getByRole('button', { name: /대사 보내기/ }));
    await screen.findByRole('alert'); expect(input.value).toBe('다시 보낼 입력');
    expect(input.readOnly).toBe(false); expect(document.activeElement).toBe(input);
    expect((screen.getByRole('button', { name: /대사 보내기/ }) as HTMLButtonElement).disabled).toBe(false);
  });
});
