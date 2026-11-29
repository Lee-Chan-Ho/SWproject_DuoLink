import { expect, test } from '../e2e/fixtures';
import { mkdir, writeFile } from 'node:fs/promises';

test('live Gemma4 replies through the browser and receives previous turns', async ({ page }) => {
  const errors: string[] = [];
  const jobs: Record<string, unknown>[] = [];
  page.on('pageerror', error => errors.push(error.message));
  page.on('response', async response => {
    if (response.url().includes('/api/dev/ollama/') && response.status() === 200) {
      const body = await response.json();
      if (body.status === 'SUCCEEDED' && !jobs.some(job => job.request_id === body.request_id)) jobs.push(body);
    }
  });
  await page.goto('/');
  await expect(page.getByText('Ollama 로컬 AI', { exact: true })).toBeVisible();
  await page.getByRole('button', { name: /새로운 이야기 시작/ }).click();
  const input=page.getByLabel('당신의 대사');
  await input.fill('나는 준혁이야. 내가 좋아하는 색은 파란색이야. 수업 끝나고 같이 걸을래?');
  let started=Date.now(); await input.press('Enter');
  await expect(input).toHaveValue('', { timeout: 150_000 });
  const firstSeconds=(Date.now()-started)/1000;
  const first=await page.locator('.message-character p').innerText();
  expect(first.length).toBeGreaterThan(3); expect(first).not.toContain('테스트 대사입니다');
  await input.fill('아까 말한 내 이름과 좋아하는 색이 뭐였지?');
  started=Date.now(); await input.press('Enter');
  await expect(input).toHaveValue('', { timeout: 150_000 });
  const secondSeconds=(Date.now()-started)/1000;
  const second=await page.locator('.message-character p').innerText();
  expect(second).toContain('준혁'); expect(second).toMatch(/파란|파랑|파랗|블루/);
  expect(errors).toEqual([]);
  expect(jobs).toHaveLength(2);
  expect(jobs.every(job=>job.model==='gemma4:26b')).toBe(true);
  await mkdir('../.local/ollama-live',{recursive:true});
  await page.screenshot({path:'../.local/ollama-live/browser-chat.png',fullPage:true,animations:'disabled'});
  await writeFile('../.local/ollama-live/browser-result.json',JSON.stringify({firstSeconds,secondSeconds,first,second,jobs,errors},null,2),'utf8');
});
