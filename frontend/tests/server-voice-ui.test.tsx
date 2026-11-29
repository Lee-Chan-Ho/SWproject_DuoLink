// @vitest-environment jsdom
import { afterEach, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { ServerVoicePanel } from '../src/components/voice/ServerVoicePanel';
import type { VoiceProfileControls } from '../src/services/voice/useVoiceProfile';
import type { ServerVoiceControls } from '../src/services/voice/useServerVoice';

afterEach(cleanup);
function setup(recorded=true) {
  const profile = { blob: new Blob(['private sample']), createdAt: 42, duration: 5, consentVersion: 'local-voice-v1', useRequested: false } as const;
  const local: VoiceProfileControls = { profile: recorded ? profile : null, busy: false, error: '', save: vi.fn(), remove: vi.fn(), requestUse: vi.fn() };
  const server: ServerVoiceControls = { profile: null, busy: false, error: '', blocked: false, engineConfigured: false, available: true, register: vi.fn(), remove: vi.fn() };
  const view = render(<ServerVoicePanel local={local} server={server} />);return { local,server,...view };
}
it('never uploads a saved IndexedDB sample on mount or consent change alone', () => {
  const run=setup();expect(run.server.register).not.toHaveBeenCalled();
  const button=screen.getByRole('button',{name:'동의 후 현재 녹음 등록'}) as HTMLButtonElement;
  expect(button.disabled).toBe(true);fireEvent.click(button);expect(run.server.register).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole('checkbox'));expect(button.disabled).toBe(false);expect(run.server.register).not.toHaveBeenCalled();
  fireEvent.change(screen.getByRole('textbox'),{target:{value:'녹음에서 읽은 문장'}});fireEvent.click(button);
  expect(run.server.register).toHaveBeenCalledExactlyOnceWith(run.local.profile,'녹음에서 읽은 문장');
});
it('requires a sample and blocks submission during server writes', () => {
  const run=setup(false);fireEvent.click(screen.getByRole('checkbox'));
  expect((screen.getByRole('button',{name:'동의 후 현재 녹음 등록'}) as HTMLButtonElement).disabled).toBe(true);
  run.server.busy=true;run.rerender(<ServerVoicePanel local={run.local} server={run.server} />);
  expect((screen.getByRole('checkbox') as HTMLInputElement).disabled).toBe(true);
});
it('offers explicit server deletion independently of local recording deletion', () => {
  const run=setup();run.server.profile={profile_id:'profile_one',sample_id:'local_42',version:1,status:'REGISTERED',consent_version:'server-voice-v1',consent_at:1,seconds:5};
  run.rerender(<ServerVoicePanel local={run.local} server={run.server} />);
  fireEvent.click(screen.getByRole('button',{name:'서버 음성·합성 결과 삭제'}));
  expect(run.server.remove).toHaveBeenCalledOnce();expect(run.local.remove).not.toHaveBeenCalled();
});
