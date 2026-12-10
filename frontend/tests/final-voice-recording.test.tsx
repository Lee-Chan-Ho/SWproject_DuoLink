// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { FinalVoiceRecording } from '../src/components/voice/FinalVoiceRecording';
import { FinalBackendApi } from '../src/services/game/finalBackend';
import type { VoiceProfileControls } from '../src/services/voice/useVoiceProfile';

afterEach(() => { cleanup(); vi.restoreAllMocks(); vi.unstubAllGlobals(); });

it('allows one saved script to preview an arbitrary sentence and explicitly select it for new chats', async () => {
  vi.stubGlobal('URL', { createObjectURL: vi.fn(() => 'blob:voice'), revokeObjectURL: vi.fn() });
  vi.spyOn(HTMLMediaElement.prototype, 'pause').mockImplementation(() => {});
  const play = vi.spyOn(HTMLMediaElement.prototype, 'play').mockResolvedValue();
  const api = new FinalBackendApi(vi.fn(), sessionStorage);
  const readiness = vi.spyOn(api, 'voiceAvailable').mockResolvedValue(true);
  const clone = vi.spyOn(api, 'cloneVoice').mockResolvedValue(new Blob(['wav'], { type: 'audio/wav' }));
  const blank: VoiceProfileControls = { profile: null, error: '', busy: false,
    save: vi.fn(), remove: vi.fn(), requestUse: vi.fn() };
  const recording = new Blob(['sample']);
  const oneSample: VoiceProfileControls = { ...blank, profile: {
    blob: recording, duration: 7, createdAt: 111, consentVersion: 'local-voice-v1', useRequested: false,
  } };
  const use = vi.fn();
  render(<FinalVoiceRecording api={api} sessionId="story" samples={[blank, oneSample, blank]} active={null} onUse={use} onClose={()=>{}} />);
  expect(readiness).toHaveBeenCalledOnce();
  expect(screen.queryByRole('button', { name: '녹음 시작' })).toBeNull();
  fireEvent.click(screen.getByRole('button', { name: /녹음·로컬 처리에 동의/ }));
  expect(screen.getAllByText('미녹음')).toHaveLength(2);
  expect(screen.getByRole('button', { name: /기쁜 소식 녹음 완료/ }).getAttribute('aria-pressed')).toBe('true');
  expect((screen.getByRole('button', { name: '미리듣기' }) as HTMLButtonElement).disabled).toBe(true);
  expect(clone).not.toHaveBeenCalled();
  fireEvent.change(screen.getByLabelText('듣고 싶은 문장'), { target: { value: '  원하는 새 문장입니다.  ' } });
  const generate = screen.getByRole('button', { name: '이 문장으로 복제 음성 만들기' }) as HTMLButtonElement;
  await waitFor(() => expect(generate.disabled).toBe(false));
  fireEvent.click(generate);
  await screen.findByText('복제 음성을 만들었어요.');
  expect(clone).toHaveBeenCalledWith(expect.objectContaining({ profile_id: 'excitement', blob: recording, sessionId: 'story' }),
    { preview: '원하는 새 문장입니다.' }, expect.any(AbortSignal));
  fireEvent.click(screen.getByRole('button', { name: '미리듣기' }));
  expect(play).toHaveBeenCalledTimes(1);
  expect(use).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole('button', { name: '내 채팅에 이 목소리 사용하기' }));
  expect(use).toHaveBeenCalledWith(expect.objectContaining({ profile_id: 'excitement', version: 111 }));
  fireEvent.click(screen.getByRole('button', { name: /차분한 이야기 미녹음/ }));
  expect((screen.getByRole('button', { name: '미리듣기' }) as HTMLButtonElement).disabled).toBe(true);
});
