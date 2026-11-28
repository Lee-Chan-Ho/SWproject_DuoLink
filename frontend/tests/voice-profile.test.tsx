// @vitest-environment jsdom
import { afterEach, expect, it, vi } from 'vitest';
import { act, cleanup, renderHook, waitFor } from '@testing-library/react';
import { useVoiceProfile } from '../src/services/voice/useVoiceProfile';
import { validVoiceProfile, type VoiceProfile, type VoiceProfilePersistence } from '../src/services/voice/voiceProfile';
afterEach(cleanup);
const sample = (): VoiceProfile => ({ blob: new Blob(['synthetic']), duration: 6, createdAt: Date.now(), consentVersion: 'local-voice-v1', useRequested: false });
function memory() {
  const rows = new Map<string, VoiceProfile>();
  const persistence: VoiceProfilePersistence = { load: vi.fn(async owner => rows.get(owner) ?? null), save: vi.fn(async (owner, profile) => { rows.set(owner, profile); }), remove: vi.fn(async owner => { rows.delete(owner); }) };
  return { persistence, rows };
}
it('separates account samples, persists the toggle, and removes the requested voice with its sample', async () => {
  const { persistence, rows } = memory(); const view = renderHook(({ owner }) => useVoiceProfile(owner, persistence), { initialProps: { owner: 'account-a' } });
  await waitFor(() => expect(view.result.current.busy).toBe(false));
  await act(async () => { await view.result.current.save(sample().blob, 6); });
  await act(async () => { await view.result.current.requestUse(true); });
  expect(rows.get('account-a')?.useRequested).toBe(true);
  view.rerender({ owner: 'account-b' }); await waitFor(() => expect(view.result.current.busy).toBe(false));
  expect(view.result.current.profile).toBeNull();
  view.rerender({ owner: 'account-a' }); await waitFor(() => expect(view.result.current.profile?.useRequested).toBe(true));
  await act(async () => { await view.result.current.remove(); }); expect(rows.has('account-a')).toBe(false); expect(view.result.current.profile).toBeNull();
});
it('does not restore a previous account after its delayed load arrives', async () => {
  const { persistence } = memory(); let finish!: (value: VoiceProfile) => void;
  vi.mocked(persistence.load).mockImplementationOnce(() => new Promise(resolve => { finish = resolve; }));
  const view = renderHook(({ owner }) => useVoiceProfile(owner, persistence), { initialProps: { owner: 'a' } });
  view.rerender({ owner: 'b' }); await waitFor(() => expect(view.result.current.busy).toBe(false));
  await act(async () => finish(sample())); expect(view.result.current.profile).toBeNull();
});
it('fails closed after a deletion error and explains that persistence has not completed', async () => {
  const { persistence, rows } = memory(); rows.set('a', { ...sample(), useRequested: true });
  const view = renderHook(() => useVoiceProfile('a', persistence)); await waitFor(() => expect(view.result.current.profile).not.toBeNull());
  vi.mocked(persistence.remove).mockRejectedValue(new Error('storage failure'));
  await act(async () => { expect(await view.result.current.remove()).toBe(false); });
  expect(view.result.current.profile).toBeNull(); expect(view.result.current.error).toContain('삭제하지 못');
});
it('requires valid consent and bounded nonempty audio for a persisted profile', () => {
  expect(validVoiceProfile(sample())).toBe(true);
  expect(validVoiceProfile({ ...sample(), consentVersion: 'missing' })).toBe(false);
  expect(validVoiceProfile({ ...sample(), duration: 2 })).toBe(false);
  expect(validVoiceProfile({ ...sample(), blob: new Blob() })).toBe(false);
});

it('updates a requested toggle immediately but rolls it back if storage fails', async () => {
  const { persistence, rows } = memory(); rows.set('a', sample());
  const view = renderHook(() => useVoiceProfile('a', persistence)); await waitFor(() => expect(view.result.current.profile).not.toBeNull());
  let fail!: (error: Error) => void;
  vi.mocked(persistence.save).mockImplementation(() => new Promise((_resolve, reject) => { fail = reject; }));
  let operation!: Promise<boolean>;
  act(() => { operation = view.result.current.requestUse(true); });
  expect(view.result.current.profile?.useRequested).toBe(true); expect(view.result.current.busy).toBe(true);
  await act(async () => { fail(new Error('storage failure')); expect(await operation).toBe(false); });
  expect(view.result.current.profile?.useRequested).toBe(false); expect(view.result.current.error).toContain('저장하지 못');
});
