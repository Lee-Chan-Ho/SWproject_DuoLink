import { expect, test } from './fixtures';

test('confirmed conversation survives reload; LOG preserves the current input and focus',async({page},info)=>{
  await page.goto('/');await expect(page.getByRole('button',{name:'이어하기',exact:true})).toBeDisabled();
  await page.getByRole('button',{name:/새로운 이야기 시작/}).click();
  const input=page.getByLabel('당신의 대사');await input.fill('새로고침 후에도 남을 확정 대사');await input.press('Enter');
  await expect(input).toHaveValue('');await input.fill('아직 전송하지 않은 초안');
  const trigger=page.getByRole('button',{name:'대화 기록',exact:true});await trigger.click();
  const dialog=page.getByRole('dialog',{name:'우리의 대화 기록'});await expect(dialog).toBeVisible();
  await expect(dialog.locator('.log-message')).toHaveCount(3);
  await expect(dialog).toContainText('새로고침 후에도 남을 확정 대사');await expect(dialog).not.toContainText('아직 전송하지 않은 초안');
  await page.screenshot({path:`../.local/ui-qa/log-${info.project.name}.png`,fullPage:true,animations:'disabled'});
  await page.keyboard.press('Escape');await expect(dialog).not.toBeVisible();
  await expect(input).toHaveValue('아직 전송하지 않은 초안');await expect(trigger).toBeFocused();
  await page.reload();await page.getByRole('button',{name:'이어하기',exact:true}).click();
  await expect(page.locator('.message-player')).toContainText('새로고침 후에도 남을 확정 대사');
  await expect(input).toHaveValue('');
  await page.getByRole('button',{name:'대화 기록',exact:true}).click();await expect(page.locator('.log-message')).toHaveCount(3);
});

test('corrupt save reports a restore error without silently starting a new session',async({page})=>{
  await page.goto('/');await page.evaluate(()=>localStorage.setItem('duolink.preview.demo_player.duolink.dev-conversation.v1.mock','{"version":999}'));
  await page.reload();await expect(page.getByRole('alert')).toBeVisible();
  await page.getByRole('button',{name:'이어하기 다시 확인',exact:true}).click();
  await expect(page.getByRole('alert')).toContainText('복원하지 못');
  await expect(page.getByLabel('당신의 대사')).toHaveCount(0);
  await expect(page.getByRole('button',{name:/새로운 이야기 시작/})).toBeEnabled();
});
