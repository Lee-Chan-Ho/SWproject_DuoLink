import { createRoot } from 'react-dom/client';
import { useMemo,useState,useRef } from 'react';
import '../src/game.css';import '../src/portal.css';
import { PortalNavigation } from '../src/components/PortalNavigation';
import { FirebaseAssetsPage } from '../src/pages/FirebaseAssetsPage';
import { AdminAuditPage } from '../src/pages/AdminAuditPage';
import { ServerVoicePanel } from '../src/components/voice/ServerVoicePanel';
import { useServerVoice } from '../src/services/voice/useServerVoice';
import { createFirebaseVoiceClient } from '../src/services/voice/serverVoice';
import { canVisit,type MockAccount } from '../src/services/mockAuth';
import type { VoiceProfileControls } from '../src/services/voice/useVoiceProfile';
import {selectFixture,type FixtureRole} from './firebaseAuth';
function wav(){const rate=16000,n=rate*5,b=new ArrayBuffer(44+n*2),v=new DataView(b);const text=(o:number,s:string)=>[...s].forEach((c,i)=>v.setUint8(o+i,c.charCodeAt(0)));text(0,'RIFF');v.setUint32(4,b.byteLength-8,true);text(8,'WAVE');text(12,'fmt ');v.setUint32(16,16,true);v.setUint16(20,1,true);v.setUint16(22,1,true);v.setUint32(24,rate,true);v.setUint32(28,rate*2,true);v.setUint16(32,2,true);v.setUint16(34,16,true);text(36,'data');v.setUint32(40,n*2,true);for(let i=0;i<n;i++)v.setInt16(44+i*2,Math.round(4000*Math.sin(i*2*Math.PI*200/rate)),true);return new Blob([b],{type:'audio/wav'});}
function Voice({role}:{role:FixtureRole}){
 const client=useMemo(()=>createFirebaseVoiceClient('fixture_'+role),[role]);const server=useServerVoice(client);const [status,setStatus]=useState('');const active=useRef<AbortController|null>(null);
 const local=useMemo<VoiceProfileControls>(()=>({profile:{blob:wav(),duration:5,createdAt:1,consentVersion:'local-voice-v1',useRequested:false},busy:false,error:'',save:async()=>true,remove:async()=>true,requestUse:async()=>true}),[]);
 return <><ServerVoicePanel local={local} server={server}/><button disabled={!server.profile||!server.engineConfigured} onClick={async()=>{if(!server.profile)return;const controller=new AbortController();active.current=controller;setStatus('fixture 대기');try{const audio=await client.synthesize(server.profile,'합성 fixture 시험입니다.',{sessionId:'fixture_session',contextId:'fixture_context',speaker:'PLAYER',messageId:'fixture_'+crypto.randomUUID().replaceAll('-','')},controller.signal);setStatus('fixture 완료 '+audio.size);}catch{setStatus('fixture 취소');}}}>합성 fixture 요청</button><button onClick={()=>active.current?.abort()}>합성 fixture 취소</button><p data-testid="fixture-result">{status}</p></>;
}
function App(){const[role,setRole]=useState<FixtureRole>('owner'),[path,setPath]=useState(new URLSearchParams(location.search).get('path')??'/game'),[logged,setLogged]=useState(true);const account:MockAccount={id:'fixture_'+role,name:'합성 계정',email:role+'@duolink.test',role:role==='admin'?'ADMIN':role==='reviewer'?'REVIEWER':'PLAYER'};
 return <><p role="note">검증 전용 합성 계정 · 실제 Firebase 로그인 아님</p><label>시험 계정<select value={role} onChange={e=>{const next=e.target.value as FixtureRole;selectFixture(next);setRole(next);setPath('/game');setLogged(true);}}><option value="owner">소유자</option><option value="admin">관리자</option><option value="reviewer">검토자</option><option value="other">다른 사용자</option></select></label>{!logged?<p>로그아웃됨</p>:<><PortalNavigation account={account} path={path} mode="mock" onNavigate={setPath} onLogout={()=>setLogged(false)}/>{!canVisit(account,path)?<p role="alert">접근 권한이 없습니다.</p>:<main key={role+path}>{path==='/admin'?<FirebaseAssetsPage administrator/>:path==='/admin/audit'?<AdminAuditPage/>:path==='/assets'?<FirebaseAssetsPage/>:path==='/account'?<Voice role={role}/>:<p>합성 계정 사용자 화면</p>}</main>}</>}</>;
}
createRoot(document.getElementById('root')!).render(<App/>);
