// @vitest-environment jsdom
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react';
import { VoiceRecordingPanel } from '../src/components/voice/VoiceRecordingPanel';
import type { VoiceProfileControls } from '../src/services/voice/useVoiceProfile';

class Recorder {
  static all: Recorder[] = [];
  static isTypeSupported = () => true;
  state = 'inactive'; mimeType = 'audio/webm';
  onstop: (() => void) | null = null; onerror: (() => void) | null = null; ondataavailable: ((event: { data: Blob }) => void) | null = null;
  constructor() { Recorder.all.push(this); }
  start() { this.state = 'recording'; }
  stop() { this.state = 'inactive'; this.ondataavailable?.({ data: new Blob(['synthetic-audio'], { type: this.mimeType }) }); this.onstop?.(); }
}
const stopTrack = vi.fn(), stream = { getTracks: () => [{ stop: stopTrack }] } as unknown as MediaStream;
const getMedia = vi.fn();
beforeEach(() => {
  vi.useFakeTimers(); Recorder.all = []; stopTrack.mockClear(); getMedia.mockReset().mockResolvedValue(stream);
  Object.defineProperty(navigator, 'mediaDevices', { configurable: true, value: { getUserMedia: getMedia } });
  vi.stubGlobal('MediaRecorder', Recorder); vi.stubGlobal('URL', { createObjectURL: vi.fn(() => 'blob:sample'), revokeObjectURL: vi.fn() });
  vi.spyOn(HTMLMediaElement.prototype, 'pause').mockImplementation(() => {});
});
afterEach(() => { cleanup(); vi.useRealTimers(); vi.restoreAllMocks(); vi.unstubAllGlobals(); });
function setup() {
  const profile: VoiceProfileControls = { profile: null, busy: false, error: '', save: vi.fn(async () => true), remove: vi.fn(async () => true), requestUse: vi.fn(async () => true) };
  const capture = vi.fn(), view = render(<VoiceRecordingPanel profile={profile} onBack={() => {}} onCaptureChange={capture} />);
  return { profile, capture, ...view };
}
async function start() {
  fireEvent.click(screen.getByRole('checkbox'));
  fireEvent.click(screen.getByRole('button', { name: '녹음 시작' }));
  await act(async () => {});
}

it('never asks for microphone access before explicit consent and saves only a stopped preview', async () => {
  const { profile, capture, unmount } = setup();
  expect((screen.getByRole('button', { name: '녹음 시작' }) as HTMLButtonElement).disabled).toBe(true); expect(getMedia).not.toHaveBeenCalled();
  await start(); expect(capture).toHaveBeenCalledWith(true);
  await act(async () => vi.advanceTimersByTimeAsync(6000));
  fireEvent.click(screen.getByRole('button', { name: '녹음 중지' }));
  expect(stopTrack).toHaveBeenCalledOnce(); expect(capture).toHaveBeenLastCalledWith(false);
  expect(screen.getByLabelText('녹음 미리듣기')).toBeTruthy(); expect(profile.save).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole('button', { name: '녹음 샘플 저장' })); await act(async () => {});
  expect(profile.save).toHaveBeenCalledWith(expect.any(Blob), 6);
  unmount(); expect(URL.revokeObjectURL).toHaveBeenCalledWith('blob:sample');
});

it('releases a late microphone grant after closing without starting any recorder', async () => {
  let grant!: (stream: MediaStream) => void;
  getMedia.mockImplementation(() => new Promise(resolve => { grant = resolve; }));
  const view = setup(); await start(); view.unmount();
  await act(async () => grant(stream));
  expect(stopTrack).toHaveBeenCalledOnce(); expect(Recorder.all).toHaveLength(0);
});

it('explains denied permission and restores ordinary speech without retaining tracks', async () => {
  getMedia.mockRejectedValue(new DOMException('private device error', 'NotAllowedError'));
  const { capture } = setup(); await start();
  expect(screen.getByRole('alert').textContent).toContain('마이크 접근이 허용되지');
  expect(screen.getByRole('alert').textContent).not.toContain('private device'); expect(capture).toHaveBeenLastCalledWith(false);
});

it('rejects a short recording while still releasing the microphone', async () => {
  const { profile } = setup(); await start();
  await act(async () => vi.advanceTimersByTimeAsync(1000)); fireEvent.click(screen.getByRole('button', { name: '녹음 중지' }));
  expect(screen.getByRole('alert').textContent).toContain('5~60초'); expect(stopTrack).toHaveBeenCalledOnce(); expect(profile.save).not.toHaveBeenCalled();
});

it('stops at sixty seconds and cancels an active recording on unmount', async () => {
  const view = setup(); await start(); await act(async () => vi.advanceTimersByTimeAsync(60_000));
  expect(screen.getByLabelText('녹음 미리듣기')).toBeTruthy(); expect(stopTrack).toHaveBeenCalledOnce();
  fireEvent.click(screen.getByRole('button', { name: '녹음 시작' })); await act(async () => {}); view.unmount();
  expect(stopTrack).toHaveBeenCalledTimes(2);
});
