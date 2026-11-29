// @vitest-environment jsdom
import { afterEach, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { LoginPage } from '../src/pages/LoginPage';
import { firebaseConfig, firebaseMessage, sessionSchema } from '../src/services/firebaseAuth';
afterEach(() => { cleanup();vi.restoreAllMocks(); });

it('real Firebase login never exposes demo account shortcuts and awaits authentication', async () => {
  const authenticate=vi.fn().mockRejectedValue(new Error('이메일과 비밀번호를 확인해 주세요.'));
  render(<LoginPage demo={false} onAuthenticate={authenticate} />);
  expect(screen.queryByRole('button',{name:'관리자'})).toBeNull();
  fireEvent.change(screen.getByLabelText('이메일'),{target:{value:'test@example.invalid'}});
  fireEvent.change(screen.getByLabelText('비밀번호'),{target:{value:'fake-password'}});
  fireEvent.click(screen.getByRole('button',{name:/^로그인/}));
  expect((await screen.findByRole('alert')).textContent).toContain('비밀번호');
  expect(authenticate).toHaveBeenCalledOnce();
});

it('public configuration omits analytics/storage activation and server private keys', () => {
  expect(firebaseConfig.projectId).toBe('duolink-jun');
  expect(firebaseConfig).not.toHaveProperty('private_key');expect(firebaseConfig).not.toHaveProperty('measurementId');expect(firebaseConfig).not.toHaveProperty('storageBucket');
  expect(sessionSchema.safeParse({uid:'test',role:'FORGED',expires_at:2000000000}).success).toBe(false);
});

it('normalizes auth/provider errors without revealing raw token or service responses', () => {
  expect(firebaseMessage('auth/invalid-credential')).toContain('이메일');
  expect(firebaseMessage('ACCOUNT_NOT_ACTIVE')).toContain('권한 정보');
  expect(firebaseMessage('private-token-or-stack')).toBe('Firebase 또는 서버 연결을 확인하고 다시 시도해 주세요.');
});
