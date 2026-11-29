import { expect, test } from '../e2e/fixtures';
import { mkdir, writeFile } from 'node:fs/promises';

test('real Ollama conversation resumes after reload and keeps earlier context in LOG',async({page})=>{
  const jobs:Record<string,unknown>[]=[];const errors:string[]=[];
  page.on('pageerror',e=>errors.push(e.message));
  page.on('response',async response=>{
    if(response.url().includes('/api/dev/ollama/')&&response.status()===200){
      const job=await response.json();if(job.status==='SUCCEEDED'&&!jobs.some(j=>j.request_id===job.request_id))jobs.push(job);
    }
  });
  await page.goto('/');await expect(page.getByText('Ollama 로컬 AI',{exact:true})).toBeVisible();
  await page.getByRole('button',{name:/새로운 이야기 시작/}).click();const input=page.getByLabel('당신의 대사');
  await input.fill('나는 준혁이야. 내가 제일 좋아하는 색은 파란색이야. 기억해 줄래?');await input.press('Enter');
  await expect(input).toHaveValue('',{timeout:150000});const first=await page.locator('.message-character p').innerText();
  await page.reload();await page.getByRole('button',{name:'이어하기',exact:true}).click();
  await expect(page.locator('.message-character p')).toHaveText(first);
  await input.fill('다시 이야기하자. 내 이름과 좋아하는 색을 말해 줘.');await input.press('Enter');
  await expect(input).toHaveValue('',{timeout:150000});const second=await page.locator('.message-character p').innerText();
  expect(second).toContain('준혁');expect(second).toMatch(/파란|파랑|파랗|블루/);
  await page.getByRole('button',{name:'대화 기록',exact:true}).click();
  const dialog=page.getByRole('dialog',{name:'우리의 대화 기록'});await expect(dialog.locator('.log-message')).toHaveCount(5);
  await expect(dialog).toContainText('내가 제일 좋아하는 색은 파란색');expect(jobs).toHaveLength(2);expect(errors).toEqual([]);
  await mkdir('../.local/resume-live',{recursive:true});
  await page.screenshot({path:'../.local/resume-live/ollama-log.png',fullPage:true,animations:'disabled'});
  await writeFile('../.local/resume-live/result.json',JSON.stringify({first,second,jobs,errors},null,2),'utf8');
});
