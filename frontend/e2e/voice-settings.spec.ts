import { expect, test } from './fixtures';
import { mkdir, writeFile } from 'node:fs/promises';

test('voice controls persist, read only new confirmed dialogue and retain keyboard focus', async ({ page }, info) => {
  await page.addInitScript(() => {
    const calls: string[] = []; (window as unknown as { voiceTestCalls: string[] }).voiceTestCalls = calls;
    class TestUtterance {
      text: string; onstart?: () => void; onend?: () => void;
      constructor(text: string) { this.text = text; }
    }
    Object.defineProperty(window,'SpeechSynthesisUtterance',{ value: TestUtterance });
    const speech = new EventTarget();
    Object.assign(speech,{ getVoices: () => [{ voiceURI: 'test-ko', name: '한국어 시험 음성', lang: 'ko-KR', localService: true }],
      speak: (utterance: TestUtterance) => { calls.push(utterance.text); setTimeout(() => { utterance.onstart?.(); utterance.onend?.(); }, 10); }, cancel: () => {} });
    Object.defineProperty(window,'speechSynthesis',{ value: speech });
  });
  await page.goto('/'); await page.getByRole('button', { name: /새로운 이야기 시작/ }).click();
  // Wait for creation to finish before enabling TTS; initial fixture dialogue is historical for this check.
  await expect(page.getByLabel('당신의 대사')).toBeVisible();
  const trigger = page.getByRole('button', { name: '음성 설정', exact: true }); await trigger.click();
  const dialog = page.getByRole('dialog', { name: '음성 설정' });
  await expect(dialog.getByRole('button', { name: '음성 설정 닫기' })).toBeFocused();
  await dialog.getByLabel('전체 음성', { exact: true }).check();
  await dialog.getByLabel('플레이어 음성').uncheck();
  await dialog.getByRole('button', { name: '모든 음성 중지' }).click();
  await expect(dialog.getByLabel('NPC 음성')).toBeChecked();
  await page.screenshot({ path: `../.local/ui-qa/voice-${info.project.name}.png`, fullPage: true });
  await page.keyboard.press('Escape'); await expect(trigger).toBeFocused();
  const input = page.getByLabel('당신의 대사'); await input.fill('새 대사입니다.'); await input.press('Enter');
  await expect.poll(() => page.evaluate(() => (window as unknown as { voiceTestCalls: string[] }).voiceTestCalls.length)).toBe(1);
  const calls = await page.evaluate(() => (window as unknown as { voiceTestCalls: string[] }).voiceTestCalls);
  expect(calls[0]).toContain('입력이 확인');
  await page.reload(); await page.getByRole('button', { name: '이어하기', exact: true }).click();
  await trigger.click(); await expect(dialog.getByLabel('전체 음성', { exact: true })).toBeChecked();
  await expect(dialog.getByLabel('플레이어 음성')).not.toBeChecked();
  expect(await page.evaluate(() => (window as unknown as { voiceTestCalls: string[] }).voiceTestCalls)).toEqual([]);
});

test('records the native browser Korean voice inventory without pretending to hear speech', async ({ page }, info) => {
  await page.goto('/');
  const result = await page.evaluate(async () => {
    if (!('speechSynthesis' in window)) return { supported: false, voices: [] };
    await new Promise<void>(resolve => { const done = () => { clearTimeout(timer); speechSynthesis.removeEventListener('voiceschanged',done); resolve(); };
      const timer = setTimeout(done, 2000); speechSynthesis.addEventListener('voiceschanged',done); if (speechSynthesis.getVoices().length) done(); });
    return { supported: true, voices: speechSynthesis.getVoices().map(voice => ({ name: voice.name, lang: voice.lang, local: voice.localService })) };
  });
  await mkdir('../.local/voice-qa',{ recursive: true });
  await writeFile(`../.local/voice-qa/native-${info.project.name}.json`, JSON.stringify({ ...result, browser: 'Edge headless', timestamp: new Date().toISOString(), listeningVerified: false },null,2));
  expect(typeof result.supported).toBe('boolean');
});

test('records native Korean preview start/end or a real browser denial separately from listening QA', async ({ page }, info) => {
  await page.goto('/'); await page.getByRole('button', { name: /새로운 이야기 시작/ }).click();
  await page.getByRole('button', { name: '음성 설정', exact: true }).click();
  const dialog = page.getByRole('dialog', { name: '음성 설정' });
  await expect(dialog.getByRole('status')).toContainText('Microsoft Heami');
  await page.evaluate(() => {
    const target = window as unknown as { nativeAudioProbe: { status: string; startMs?: number; endMs?: number; error?: string } };
    target.nativeAudioProbe = { status: 'waiting' };
    const original = speechSynthesis.speak.bind(speechSynthesis);
    speechSynthesis.speak = utterance => {
      const start = performance.now(); target.nativeAudioProbe.status = 'requested';
      utterance.addEventListener('start', () => { target.nativeAudioProbe.startMs = performance.now() - start; });
      utterance.addEventListener('end', () => { target.nativeAudioProbe.endMs = performance.now() - start; target.nativeAudioProbe.status = 'ended'; });
      utterance.addEventListener('error', event => { target.nativeAudioProbe.status = 'error'; target.nativeAudioProbe.error = event.error; });
      original(utterance);
    };
  });
  await dialog.getByLabel('전체 음성', { exact: true }).check();
  await dialog.getByRole('button', { name: '한국어 미리듣기' }).click();
  await expect.poll(() => page.evaluate(() => (window as unknown as { nativeAudioProbe: { status: string } }).nativeAudioProbe.status), { timeout: 20000 })
    .toMatch(/ended|error/);
  const result = await page.evaluate(() => (window as unknown as { nativeAudioProbe: object }).nativeAudioProbe);
  await mkdir('../.local/voice-qa', { recursive: true });
  await writeFile(`../.local/voice-qa/playback-${info.project.name}.json`, JSON.stringify({ ...result, listeningVerified: false }, null, 2));
});
