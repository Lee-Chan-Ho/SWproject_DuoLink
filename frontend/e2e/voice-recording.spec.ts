import { expect, test } from './fixtures';

test('settings recording prepares an account-local sample and the chat request toggle persists and clears on deletion', async ({ page }) => {
  // Synthetic microphone and silent WAV only; never opens the user's device.
  await page.addInitScript(() => {
    const state = { requests: 0, stopped: 0 };
    Object.assign(window, { voiceCaptureTest: state });
    Object.defineProperty(navigator, 'mediaDevices', { configurable: true, value: {
      getUserMedia: async () => { state.requests++; return { getTracks: () => [{ stop: () => { state.stopped++; } }] }; },
    } });
    class Recorder {
      static isTypeSupported() { return false; }
      state = 'inactive'; mimeType = 'audio/wav';
      ondataavailable: ((event: { data: Blob }) => void) | null = null;
      onstop: (() => void) | null = null;
      onerror: (() => void) | null = null;
      start() { this.state = 'recording'; }
      stop() {
        this.state = 'inactive';
        const bytes = new ArrayBuffer(44 + 8000 * 2 * 6), view = new DataView(bytes);
        const text = (offset: number, value: string) => { for (let i = 0; i < value.length; i++) view.setUint8(offset + i, value.charCodeAt(i)); };
        text(0, 'RIFF'); view.setUint32(4, bytes.byteLength - 8, true); text(8, 'WAVE'); text(12, 'fmt ');
        view.setUint32(16, 16, true); view.setUint16(20, 1, true); view.setUint16(22, 1, true);
        view.setUint32(24, 8000, true); view.setUint32(28, 16000, true); view.setUint16(32, 2, true); view.setUint16(34, 16, true);
        text(36, 'data'); view.setUint32(40, bytes.byteLength - 44, true);
        this.ondataavailable?.({ data: new Blob([bytes], { type: this.mimeType }) }); this.onstop?.();
      }
    }
    Object.defineProperty(window, 'MediaRecorder', { configurable: true, value: Recorder });
  });
  await page.goto('/');
  await page.getByRole('button', { name: '음성 설정', exact: true }).click();
  await page.getByRole('button', { name: '내 음성 녹음·관리' }).click();
  const start = page.getByRole('button', { name: '녹음 시작', exact: true });
  await expect(start).toBeDisabled();
  await page.getByRole('checkbox', { name: /본인 음성이거나/ }).check();
  await expect(start).toBeEnabled();
  await page.clock.install(); await start.click();
  await expect(page.getByRole('status')).toContainText('녹음 중');
  await page.clock.fastForward(6000);
  await page.getByRole('button', { name: '녹음 중지', exact: true }).click();
  await expect(page.getByLabel('녹음 미리듣기')).toBeVisible();
  await page.screenshot({ path: '../.local/ui-qa/voice-recording-panel.png' });
  await page.getByRole('button', { name: '녹음 샘플 저장' }).click();
  await expect(page.getByRole('status')).toContainText('이 계정의 녹음 샘플을 저장');
  expect(await page.evaluate(() => (window as unknown as { voiceCaptureTest: { requests: number; stopped: number } }).voiceCaptureTest)).toEqual({ requests: 1, stopped: 1 });
  await page.getByRole('button', { name: '음성 설정으로 돌아가기' }).click();
  await page.getByRole('button', { name: '음성 설정 닫기' }).click();
  await page.getByRole('button', { name: /새로운 이야기 시작/ }).click();
  const toggle = page.getByRole('switch', { name: '내 음성 사용 요청' });
  await expect(toggle).toBeEnabled(); await toggle.check();
  await expect(toggle).toBeChecked(); await expect(page.getByText(/사용 요청 ON · 서버 등록·엔진 준비 전에는 기본 TTS 설정을 따릅니다./)).toBeVisible();
  await page.screenshot({ path: '../.local/ui-qa/voice-clone-chat-toggle.png' });
  await page.reload(); await page.getByRole('button', { name: '이어하기', exact: true }).click();
  await expect(page.getByRole('switch', { name: '내 음성 사용 요청' })).toBeChecked();
  await page.getByRole('button', { name: '음성 설정', exact: true }).click();
  await page.getByRole('button', { name: '내 음성 녹음·관리' }).click();
  await page.getByRole('button', { name: '녹음 삭제', exact: true }).click();
  await expect(page.getByRole('dialog', { name: '내 음성 녹음' }).getByRole('status')).toContainText('녹음과 내 음성 사용 요청을 삭제');
  await page.getByRole('button', { name: '음성 설정 닫기' }).click();
  await expect(page.getByRole('switch', { name: '내 음성 사용 요청' })).not.toBeChecked();
  await expect(page.getByRole('switch', { name: '내 음성 사용 요청' })).toBeDisabled();
});
