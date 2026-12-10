// Real Edge -> Vite proxy -> Uvicorn -> actual Resolver/Director -> disposable SQLite.
// No trace/HAR/video/auth logging. Response-loss interception forwards a real write before aborting.
import { chromium, expect } from '@playwright/test';
import assert from 'node:assert/strict';
import { spawn, spawnSync } from 'node:child_process';
import { createServer } from 'node:net';
import { readFile, writeFile, mkdir, open, access } from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
const root=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'../..');
const args=Object.fromEntries(process.argv.slice(2).reduce((rows,x,i,a)=>i%2?rows:[...rows,[x.replace(/^--/,''),a[i+1]]],[]));
assert(args.python && args.artifacts,'--python and --artifacts required');
const audit=path.resolve(args.artifacts),label=args.label??'browser_01',runtime=path.join(root,'.local','stage94-ui',label);
try { await access(runtime); throw new Error('Runtime already exists; select a new label'); } catch(e) { if(e.code!=='ENOENT')throw e; }
await mkdir(runtime,{recursive:true});await mkdir(audit,{recursive:true});await mkdir(path.join(audit,'screenshots'),{recursive:true});
const check=[],network=[],servers=[],timings=[];
function ok(name,condition=true){assert(condition,name);check.push(name);}
const env=Object.fromEntries(Object.entries(process.env).filter(([k])=>!k.startsWith('DUOLINK_')&&!k.startsWith('VITE_')&&!k.startsWith('AWS_')&&!['PYTHONPATH','PYTHONHOME','GOOGLE_APPLICATION_CREDENTIALS'].includes(k)));
env.PYTHONDONTWRITEBYTECODE='1';env.PYTHONIOENCODING='utf-8';env.AWS_EC2_METADATA_DISABLED='true';
const base=spawnSync(args.python,['-c','import sys;print(sys._base_executable)'],{encoding:'utf8',windowsHide:true,env});assert.equal(base.status,0);
const pythonBase=base.stdout.trim();env.__PYVENV_LAUNCHER__=args.python;
async function freePort(){return await new Promise((resolve,reject)=>{const s=createServer();s.once('error',reject);s.listen(0,'127.0.0.1',()=>{const port=s.address().port;s.close(()=>resolve(port));});});}
const apiPort=await freePort(),vitePort=await freePort(),url='http://127.0.0.1:'+vitePort;
const delay=ms=>new Promise(r=>setTimeout(r,ms));
async function ready(address,child){for(let i=0;i<150;i++){if(child.exitCode!==null)throw new Error('Owned server exited during startup');try{if((await fetch(address)).ok)return;}catch{}await delay(100);}throw new Error('Startup timeout');}
async function server(ending){
 const n=servers.length,record=path.join(audit,label+'_'+n+'.shutdown.json'),stop=path.join(audit,label+'_'+n+'.stop');
 const log=await open(path.join(audit,label+'_'+n+'.uvicorn.txt'),'wx');
 const child=spawn(pythonBase,[path.join(root,'tools/validation/run_backend_ui_server.py'),'--runtime',runtime,'--port',String(apiPort),'--stop',stop,'--record',record,'--ending',ending,...(args.ollama==='true'?['--ollama']:[])],{cwd:path.join(root,'backend'),env,windowsHide:true,stdio:['ignore',log.fd,log.fd]});
 const item={child,record,stop,log};servers.push(item);await ready('http://127.0.0.1:'+apiPort+'/api/health',child);
 for(let i=0;i<50;i++){try{item.startup=JSON.parse(await readFile(record.replace('.json','.startup.json'),'utf8'));break;}catch{}await delay(100);}
 ok('real Director process '+n,item.startup?.processor==='DirectorTurnProcessor');
 ok('expected provider '+n,item.startup?.provider===(args.ollama==='true'?'OllamaProvider':'RecordedProposalProvider'));
 return item;
}
async function stop(item){
 if(item.child.exitCode===null){await writeFile(item.stop,'stop');for(let i=0;i<250&&item.child.exitCode===null;i++)await delay(100);}
 assert.equal(item.child.exitCode,0,'Graceful owned-server shutdown');await item.log.close();
 item.shutdown=JSON.parse(await readFile(item.record,'utf8'));ok('root lifespan closed',!item.shutdown.ready_after_stop&&item.shutdown.events.at(-1)==='root:closed');
}
let vite,browser,page,active;
try{
 active=await server('NORMAL');
 const viteLog=await open(path.join(audit,label+'.vite.txt'),'wx');
 vite=spawn(process.execPath,[path.join(root,'frontend/node_modules/vite/bin/vite.js'),'--host','127.0.0.1','--port',String(vitePort)],{cwd:path.join(root,'frontend'),env:{...env,VITE_AUTH_MODE:'local',VITE_GAME_API_MODE:'backend',DUOLINK_API_TARGET:'http://127.0.0.1:'+apiPort},windowsHide:true,stdio:['ignore',viteLog.fd,viteLog.fd]});
 await ready(url,vite);browser=await chromium.launch({channel:'msedge',headless:true});
 const context=await browser.newContext({viewport:{width:1920,height:1080}});page=await context.newPage();
 const pageErrors=[];page.on('pageerror',()=>pageErrors.push('render-error'));
 page.on('request',request=>{const u=new URL(request.url());if(u.pathname.startsWith('/api'))network.push({method:request.method(),path:u.pathname,query:u.search});});
 const input=()=>page.getByRole('textbox',{name:'당신의 대사'}),send=()=>page.getByRole('button',{name:'대사 보내기'});
 async function state(){return await page.evaluate(async()=>{
   const prefix='duolink.backend-session.v1.local-preview.',id=sessionStorage.getItem(prefix+'selected');
   if(!id)throw new Error('Missing selected session');const record=JSON.parse(sessionStorage.getItem(prefix+id));
   const headers={Authorization:'Bearer '+record.session_token};
   const s=await fetch('/api/sessions/'+id,{headers}),l=await fetch('/api/sessions/'+id+'/messages?limit=100',{headers});
   if(!s.ok||!l.ok)throw new Error('State/log read failed');const full=await s.json(),log=await l.json();
   return {state:full,messageIds:log.messages.map(m=>m.message_id),turns:log.messages.map(m=>m.turn_id),count:log.messages.length};
 });}
 async function submit(text){const previous=Number(await page.getByTestId('state-version').innerText());await input().fill(text);const start=performance.now();await send().click();await expect(page.getByTestId('state-version')).toHaveText(String(previous+1),{timeout:args.ollama==='true'?375000:15000});await expect(input()).toHaveValue('');timings.push(Math.round(performance.now()-start));}
 async function resume(){await page.reload();await page.getByRole('button',{name:'이어하기',exact:true}).click();await expect(page.getByTestId('state-version')).toBeVisible();}
 if(args.visual==='true'){
   await page.goto(url);await page.getByRole('button',{name:'새로운 이야기 시작'}).click();await expect(input()).toBeVisible();
   await submit('안녕하세요.');await submit('도서관에서 만나서 반가워요.');
   await page.screenshot({path:path.join(audit,'screenshots',label+'_1920.png'),fullPage:true});
   await page.setViewportSize({width:1366,height:768});await page.screenshot({path:path.join(audit,'screenshots',label+'_1366.png'),fullPage:true});
   ok('final neutral view visible at both desktop sizes');
 }else if(args.ollama==='true'){
   await page.goto(url);await page.getByRole('button',{name:'새로운 이야기 시작'}).click();await expect(input()).toBeVisible();
   for(const text of ['안녕하세요. 제 이름은 민지예요.','저는 초콜릿을 좋아해요. 오늘 어떤 책을 읽고 있었나요?','우리 도서관에서 어떤 이야기를 더 나눠 볼까요?'])await submit(text);
   const saved=await state();ok('real model three UI turns committed',saved.state.state_version===3&&saved.count===6);
   await page.screenshot({path:path.join(audit,'screenshots',label+'_ollama.png'),fullPage:true});
 }else{
   // The creation request really commits but its response is deliberately lost.
   await page.route('**/api/sessions',async route=>{if(route.request().method()==='POST'){await route.fetch();await route.abort();await page.unroute('**/api/sessions');}else await route.continue();});
   await page.goto(url);await page.getByRole('button',{name:'새로운 이야기 시작'}).click();
   await expect(page.getByRole('alert')).toContainText('별도 세션');ok('lost creation is not automatically retried',network.filter(n=>n.method==='POST'&&n.path==='/api/sessions').length===1);
   await page.getByRole('button',{name:'새로운 이야기 시작'}).dblclick();await expect(input()).toBeVisible();
   ok('duplicate creation clicks suppressed',network.filter(n=>n.method==='POST'&&n.path==='/api/sessions').length===2);
   const originals=[];let drop=true;
   await page.route('**/api/sessions/*/turns',async route=>{originals.push(route.request().postDataJSON());if(drop){drop=false;const response=await route.fetch();assert.equal(response.status(),200);await route.abort();}else await route.continue();});
   await input().fill('안녕하세요.');await send().click();await expect(page.getByRole('button',{name:'동일 요청 다시 확인'})).toBeVisible();
   ok('real write persisted despite response loss',(await state()).count===2);
   await resume();await expect(page.getByTestId('state-version')).toHaveText('1');
   await page.getByRole('button',{name:'최신 상태와 LOG 확인'}).click();await expect(page.getByRole('button',{name:'동일 요청 다시 확인'})).toBeVisible();
   await page.getByRole('button',{name:'동일 요청 다시 확인'}).click();await expect(input()).toHaveValue('');
   ok('original full request replayed',JSON.stringify(originals[0])===JSON.stringify(originals[1]));ok('replay does not duplicate DB messages',(await state()).count===2);
   await page.unroute('**/api/sessions/*/turns');await submit('도서관에서 만나서 반가워요.');
   let saved=await state();ok('two real UI turns and approved scene',saved.state.state_version===2&&saved.count===4&&saved.state.scene.location_id==='location_01');
   await expect(page.getByTestId('approved-scene')).toContainText('location_01');
   await page.getByRole('button',{name:'대화 기록',exact:true}).click();await expect(page.getByRole('dialog')).toContainText('불러온 대화 4개');await page.getByRole('button',{name:'대화 기록 닫기'}).click();
   ok('LOG is a read-only actual request',(await state()).count===4);
   await resume();ok('refresh resumes same session',(await state()).state.session_id===saved.state.session_id);
   await stop(active);active=await server('NORMAL');await resume();ok('restart restores same DB state and LOG',(await state()).count===4);
   const external = await page.evaluate(async()=>{const prefix='duolink.backend-session.v1.local-preview.',id=sessionStorage.getItem(prefix+'selected'),record=JSON.parse(sessionStorage.getItem(prefix+id));const headers={Authorization:'Bearer '+record.session_token,'Content-Type':'application/json'};const state=await(await fetch('/api/sessions/'+id,{headers})).json();const response=await fetch('/api/sessions/'+id+'/turns',{method:'POST',headers,body:JSON.stringify({request_id:'external_conflict_check',expected_state_version:state.state_version,message:'외부 확인 요청'})});return response.status;});
   ok('external turn creates real state conflict',external===200);await input().fill('확인 후 다시 전송할 대사');await send().click();
   await expect(page.getByRole('button',{name:'최신 상태 확인'})).toBeVisible();await expect(input()).toHaveValue('확인 후 다시 전송할 대사');
   await page.getByRole('button',{name:'최신 상태 확인'}).click();await expect(page.getByTestId('state-version')).toHaveText('3');
   ok('STATE_CONFLICT refresh preserves draft without automatic retry',await input().inputValue()==='확인 후 다시 전송할 대사'&&(await state()).count===6);
   await input().fill('[validation:ai-unavailable]');await send().click();await expect(page.getByRole('alert')).toContainText('AI에 연결');
   ok('model error preserves input and version',await input().inputValue()==='[validation:ai-unavailable]'&&(await state()).state.state_version===3);
   await page.getByRole('button',{name:'새 게임 / 처음으로'}).click();
   // Each course uses archived natural-language inputs only. Director applies every condition.
   const fixture=JSON.parse(await readFile(path.join(root,'backend/tests_game/fixtures/stage82_live_failure.json'),'utf8'));
   for(const ending of ['NORMAL','BAD','HAPPY']){
     if(ending!=='NORMAL'){await stop(active);active=await server(ending);}
     await page.getByRole('button',{name:'새로운 이야기 시작'}).click();await expect(input()).toBeVisible();
     const rows=fixture.routes[ending];
     for(let i=0;i<rows.length;i++){
       if(ending==='HAPPY'&&i===rows.length-1){
         const payloads=[];let lose=true;
         await page.route('**/api/sessions/*/turns',async route=>{payloads.push(route.request().postDataJSON());if(lose){lose=false;const response=await route.fetch();assert.equal(response.status(),200);await route.abort();}else await route.continue();});
         await input().fill(rows[i].player);await send().click();await expect(page.getByRole('button',{name:'동일 요청 다시 확인'})).toBeVisible();
         await resume();await expect(page.getByTestId('ending')).toContainText('HAPPY');await expect(input()).toHaveAttribute('readonly','');
         await page.getByRole('button',{name:'동일 요청 다시 확인'}).click();await expect(input()).toHaveValue('');
         ok('terminal request replay works after refresh of ended session',JSON.stringify(payloads[0])===JSON.stringify(payloads[1])&&(await state()).count===rows.length*2);
         await page.unroute('**/api/sessions/*/turns');
       }else await submit(rows[i].player);
     }
     await expect(page.getByTestId('ending')).toContainText(ending);await expect(input()).toHaveAttribute('readonly','');await expect(send()).toBeDisabled();
     const ended=await state();ok(ending+' reached through real Director and natural input',ended.state.story.ending_id===ending&&ended.count===rows.length*2);
     // Existing terminal receipt remains replayable, whereas a new turn is rejected by the server.
     const safety=await page.evaluate(async()=>{const prefix='duolink.backend-session.v1.local-preview.',id=sessionStorage.getItem(prefix+'selected'),record=JSON.parse(sessionStorage.getItem(prefix+id)),headers={Authorization:'Bearer '+record.session_token,'Content-Type':'application/json'};
       const s=await(await fetch('/api/sessions/'+id,{headers})).json();const r=await fetch('/api/sessions/'+id+'/turns',{method:'POST',headers,body:JSON.stringify({request_id:'after_ending_check',expected_state_version:s.state_version,message:'안녕'})});return {status:r.status,code:(await r.json()).detail.code};});
     ok(ending+' server still enforces ended policy',safety.status===409&&safety.code==='SESSION_ENDED');
     await resume();await expect(page.getByTestId('ending')).toContainText(ending);ok(ending+' read-only ending restored after refresh');
     await page.getByRole('button',{name:'대화 기록',exact:true}).click();await expect(page.getByRole('dialog')).toBeVisible();
     if(rows.length*2>30){await expect(page.getByRole('button',{name:'이전 대화 더 보기'})).toBeVisible();await page.getByRole('button',{name:'이전 대화 더 보기'}).click();}
     await expect(page.getByRole('dialog')).toContainText('불러온 대화 '+rows.length*2+'개');ok(ending+' paginated ended LOG');
     await page.getByRole('button',{name:'대화 기록 닫기'}).click();
     await page.screenshot({path:path.join(audit,'screenshots',label+'_'+ending+'.png'),fullPage:true});
     if(ending==='HAPPY'){await page.setViewportSize({width:1366,height:768});await page.screenshot({path:path.join(audit,'screenshots',label+'_1366.png'),fullPage:true});}
     await page.getByRole('button',{name:'새 게임 / 처음으로'}).click();
   }
   await page.getByRole('button',{name:'새로운 이야기 시작'}).click();await expect(page.getByTestId('state-version')).toHaveText('0');ok('new game after endings');
 }
 ok('no page rendering errors',pageErrors.length===0);
 ok('only real B game API paths',network.every(n=>n.path==='/api/sessions'||/^\/api\/sessions\/[^/]+(?:\/(?:turns|messages))?$/.test(n.path)));
 ok('no proposal cursor',network.every(n=>!/[?&]before=/.test(n.query)));
 await writeFile(path.join(audit,label+'.network.json'),JSON.stringify(network,null,2));
 await browser.close();browser=null;await stop(active);active=null;
 const sql=spawnSync(args.python,['-c',`import sqlite3,json,sys;db=sqlite3.connect('file:'+sys.argv[1]+'?mode=ro',uri=True);rows=[{'session_id':s,'state_version':v,'ending':json.loads(j)['story']['ending_id'],'messages':db.execute('SELECT count(*) FROM chat_messages WHERE session_id=?',(s,)).fetchone()[0],'turns':db.execute('SELECT count(*) FROM turn_requests WHERE session_id=?',(s,)).fetchone()[0]} for s,v,j in db.execute('SELECT session_id,state_version,state_json FROM game_sessions')];assert all(r['messages']==r['turns']*2==r['state_version']*2 for r in rows);print(json.dumps(rows))`,path.join(runtime,'game.sqlite3')],{encoding:'utf8',windowsHide:true,env});
 assert.equal(sql.status,0,'Read-only SQL state/message/receipt counts');const db=JSON.parse(sql.stdout);ok('actual SQLite counts match every committed version');
 await writeFile(path.join(audit,label+'.result.json'),JSON.stringify({verdict:'PASS',checks:check,requests:network.length,turn_ms:timings,db,runtime,apiPort,vitePort,processes:servers.map(s=>({startup:s.startup,shutdown:s.shutdown})),real_ollama:args.ollama==='true'},null,2));
 console.log(JSON.stringify({verdict:'PASS',checks:check.length,requests:network.length,turns:timings.length,real_ollama:args.ollama==='true'}));
 await viteLog.close();
}catch(error){await writeFile(path.join(audit,label+'.failure.json'),JSON.stringify({checks:check,error:String(error),stack:error.stack},null,2));throw error;}
finally{if(browser)await browser.close();if(active)await stop(active);if(vite&&vite.exitCode===null){vite.kill();for(let i=0;i<50&&vite.exitCode===null;i++)await delay(100);}}
