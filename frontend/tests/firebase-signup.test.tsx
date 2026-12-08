// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { SignupPage } from '../src/pages/SignupPage';
import { firebaseSignup, loadSignupPolicy } from '../src/services/firebaseAuth';

vi.mock('../src/services/firebaseAuth', () => ({ firebaseSignup: vi.fn(), loadSignupPolicy: vi.fn() }));
afterEach(() => { cleanup(); vi.resetAllMocks(); });

it.each([false, true])('requires essential consent even when updates opt-in is %s', async updatesAccepted => {
  const notice = {purpose: '테스트 계정 생성', items: '이메일과 비밀번호', retention: '테스트 기간', refusal: '거부할 수 있습니다.'};
  vi.mocked(loadSignupPolicy).mockResolvedValue({ enabled: true, version: 'signup-test-v1', notice: {
    ...notice,
  }, updates: {...notice, purpose: '업데이트 소식 발송'} });
  vi.mocked(firebaseSignup).mockResolvedValue('registered');
  render(<SignupPage firebase />);
  await screen.findByText('테스트 계정 생성');
  const email = screen.getByLabelText('이메일');
  fireEvent.change(email, {target: {value: 'signup@example.invalid'}});
  fireEvent.change(screen.getByLabelText('비밀번호', {exact: true}), {target: {value: 'test-password'}});
  fireEvent.change(screen.getByLabelText('비밀번호 확인'), {target: {value: 'test-password'}});
  const updates = screen.getByRole('checkbox', {name: /업데이트 소식을 받겠습니다/}) as HTMLInputElement;
  expect(updates.checked).toBe(false);
  if (updatesAccepted) fireEvent.click(updates);
  fireEvent.submit(email.closest('form')!);
  expect(firebaseSignup).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole('checkbox', {name: /개인정보 수집·이용에 동의/}));
  fireEvent.submit(email.closest('form')!);
  expect((await screen.findByRole('status')).textContent).toContain('회원가입이 완료됐습니다.');
  expect(firebaseSignup).toHaveBeenCalledWith('signup@example.invalid', 'test-password', 'signup-test-v1', updatesAccepted);
});

it('keeps real signup closed when the server has not enabled a consent policy', async () => {
  vi.mocked(loadSignupPolicy).mockResolvedValue({ enabled: false });
  render(<SignupPage firebase />);
  await waitFor(() => expect(screen.getByRole('status').textContent).toContain('접수가 열려 있지 않'));
  expect((screen.getByRole('button', {name: '회원가입'}) as HTMLButtonElement).disabled).toBe(true);
  expect(firebaseSignup).not.toHaveBeenCalled();
});
