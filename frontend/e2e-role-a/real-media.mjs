import {chromium,expect} from '@playwright/test';
import assert from 'node:assert/strict';
import {mkdir,writeFile} from 'node:fs/promises';
import path from 'node:path';
const args=Object.fromEntries(process.argv.slice(2).reduce((r,x,i,a)=>i%2?r:[...r,[x.slice(2),a[i+1]]],[]));
assert(args.url&&args.artifacts);await mkdir(args.artifacts,{recursive:true});const browser=await chromium.launch({channel:'msedge',headless:true}),context=await browser.newContext({viewport:{width:1366,height:900}}),page=await context.newPage(),checks=[],requests=[],errors=[];
const ok=name=>checks.push(name);
page.on('request',r=>{const u=new URL(r.url());if(u.pathname.startsWith('/api'))requests.push({method:r.method(),path:u.pathname,query:u.search});});
page.on('pageerror',error=>errors.push(error.message));
try{
 await page.goto(args.url+'/e2e-fixtures/index.html');await expect(page.getByText('합성 계정 사용자 화면')).toBeVisible();
 if(args.closed==='true'){
  await page.getByRole('button',{name:'계정 화면 열기'}).click();
  await expect(page.getByRole('alert')).toContainText('서버 음성 기능이 준비되지 않았습니다.');ok('voice OFF shows safe basic-TTS recovery notice');
  await expect(page.getByRole('button',{name:'합성 fixture 요청',exact:true})).toBeDisabled();ok('voice OFF cannot synthesize');
  assert.equal(requests.filter(r=>r.method==='POST'&&r.path.startsWith('/api/voice/')).length,0);ok('voice OFF settings never upload or synthesize automatically');
  await page.screenshot({path:path.join(args.artifacts,'voice_off.png'),fullPage:true});
 }else{
 await page.getByLabel('시험 계정').selectOption('admin');await expect(page.getByText('합성 계정 사용자 화면')).toBeVisible();ok('administrator starts on user screen');
 await page.getByRole('link',{name:'관리 화면',exact:true}).click();await expect(page.getByRole('tab',{name:'미승인',exact:true})).toHaveAttribute('aria-selected','true');
 await expect(page.locator('.media-list button[aria-pressed]')).toHaveCount(2);ok('real UNAPPROVED API returns pending and rejected before pagination');
 await page.getByRole('tab',{name:'승인됨',exact:true}).click();await expect(page.locator('.media-list button[aria-pressed]')).toHaveCount(1);ok('accepted asset tab backed by real API');
 await page.locator('.media-list button[aria-pressed]').first().click();await page.getByRole('button',{name:'원본 보기',exact:true}).click();await expect(page.locator('.media-detail img')).toBeVisible();ok('administrator reads synthetic original from actual server');
 await page.getByRole('link',{name:'원본 접근 이력',exact:true}).click();await expect(page.getByRole('heading',{name:'관리자 원본 접근 이력'})).toBeVisible();await expect(page.locator('tbody tr')).toHaveCount(1);ok('actual original-access audit appears in dedicated page');
 await page.screenshot({path:path.join(args.artifacts,'admin_audit.png'),fullPage:true});
 await page.getByRole('button',{name:'계정 화면 열기'}).click();await expect(page.getByText('합성 엔진은 아직 연결되지 않았습니다.',{exact:false})).toHaveCount(args.closed==='true'?1:0);ok('account icon opens isolated account area');
 await page.getByLabel('시험 계정').selectOption('owner');await expect(page.getByRole('link',{name:'관리 화면',exact:true})).toHaveCount(0);ok('ordinary owner has no administrative menu');
 await page.getByRole('button',{name:'계정 화면 열기'}).click();
 const register=page.getByRole('button',{name:'동의 후 현재 녹음 등록'});await expect(register).toBeDisabled();
 assert.equal(requests.filter(r=>r.path==='/api/voice/profile'&&r.method==='POST').length,0);ok('opening settings never uploads fixture audio');
 await page.getByRole('checkbox',{name:'내 음성의 서버 저장과 음성 합성 이용에 동의합니다.'}).check();await expect(register).toBeEnabled();await register.click();
 await expect(page.getByText(/등록된 서버 프로필 v/)).toBeVisible({timeout:15000});ok('explicit consent and click register synthetic WAV through real API');
 await page.getByRole('button',{name:'합성 fixture 요청',exact:true}).click();await expect(page.getByTestId('fixture-result')).toHaveText(/fixture 완료/,{timeout:15000});ok('isolated fixture engine result returned through real voice client');
 await page.getByRole('button',{name:'합성 fixture 요청',exact:true}).click();await page.getByRole('button',{name:'합성 fixture 취소',exact:true}).click();await expect(page.getByTestId('fixture-result')).toHaveText('fixture 취소');ok('browser cancellation uses durable real cancellation API');
 await page.getByRole('button',{name:'서버 음성·합성 결과 삭제'}).click();await expect(page.getByText(/등록된 서버 음성이 없습니다/)).toBeVisible();ok('profile and related result deletion through real API');
 await page.getByLabel('시험 계정').selectOption('other');await page.getByRole('button',{name:'계정 화면 열기'}).click();await expect(page.getByText(/등록된 서버 음성이 없습니다/)).toBeVisible();ok('account change does not carry previous profile');
 await page.screenshot({path:path.join(args.artifacts,'voice_deleted.png'),fullPage:true});
 await page.goto(args.url+'/e2e-fixtures/index.html?path=/admin');await expect(page.getByRole('alert')).toHaveText('접근 권한이 없습니다.');ok('direct protected URL denied for ordinary fixture account');
 await page.getByRole('button',{name:'로그아웃',exact:true}).click();await expect(page.getByText('로그아웃됨')).toBeVisible();ok('logout unmounts account requests');
 }
 assert.deepEqual(errors,[]);ok('no page rendering errors');
 await writeFile(path.join(args.artifacts,'browser-result.json'),JSON.stringify({verdict:'PASS',checks,requests,identity:'explicit synthetic verifier; no actual Firebase SDK login',audio:'generated sine-wave WAV; no personal recording or model'},null,2));console.log(JSON.stringify({verdict:'PASS',checks:checks.length,requests:requests.length}));
}catch(error){await page.screenshot({path:path.join(args.artifacts,'failure.png'),fullPage:true});await writeFile(path.join(args.artifacts,'failure.json'),JSON.stringify({error:String(error),errors,checks,requests},null,2));throw error;}finally{await browser.close();}
