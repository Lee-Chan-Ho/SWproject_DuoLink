import { expect,test } from '@playwright/test';
test('real login ignores demo roles and handles credential failure without sending a real request',async({page})=>{
  let passwordRequests=0;const unwanted:string[]=[];
  await page.route('https://**/*',async route=>{
    const url=route.request().url();
    if(route.request().method()==='OPTIONS')return route.fulfill({status:204,headers:{'access-control-allow-origin':'*','access-control-allow-methods':'GET,POST,OPTIONS','access-control-allow-headers':'*'}});
    if(url.includes('accounts:signInWithPassword')){passwordRequests++;return route.fulfill({status:400,contentType:'application/json',headers:{'access-control-allow-origin':'*'},json:{error:{code:400,message:'INVALID_LOGIN_CREDENTIALS'}}});}
    if(url.includes('analytics')||url.includes('firebasestorage')||url.includes('storage.googleapis'))unwanted.push(url);
    return route.fulfill({status:204,headers:{'access-control-allow-origin':'*'}});
  });
  await page.addInitScript(()=>{sessionStorage.setItem('duolink.preview.account.v1','demo_admin');sessionStorage.setItem('duolink.preview.expires.v1',String(Date.now()+3600000));});
  await page.goto('/login');await expect(page.getByText('Firebase 계정 로그인')).toBeVisible();
  await expect(page.getByRole('button',{name:'관리자',exact:true})).toHaveCount(0);
  await page.getByLabel('이메일').fill('fake@example.invalid');await page.getByLabel('비밀번호').fill('fake-password');
  await page.getByRole('button',{name:/^로그인/}).click();await expect(page.getByRole('alert')).toContainText('이메일과 비밀번호');
  expect(passwordRequests).toBe(1);expect(unwanted).toEqual([]);
  await page.screenshot({path:'../.local/firebase-login-20261128.png',fullPage:true});
});
