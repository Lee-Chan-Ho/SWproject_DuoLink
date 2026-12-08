import {useState,type ReactNode} from 'react';
import {FinalBackendApi,type FinalView} from '../services/game/finalBackend';
import {playerProfileSchema,type PlayerProfile} from '../types/finalGame';
import {GameApiError} from '../services/game/api';
import type {BackendMessage} from '../types/backendGame';
import '../finalStory.css';
import {FinalSuggestions} from '../components/FinalSuggestions';
import type {TimelineEntry} from '../types/finalTimeline';
export function finalGameDate(day:number){const d=new Date(Date.UTC(2026,8,2+day));return `${d.getUTCFullYear()}년 ${d.getUTCMonth()+1}월 ${d.getUTCDate()}일`;}
const blank:PlayerProfile={name:'',age:23,year:4,semester:2,gender:'undisclosed',major:null,career_goal:null,introduction:null};

function ProfileForm({value,busy,blocked=false,recovery,onSave,onCancel}:{value:PlayerProfile,busy:boolean,blocked?:boolean,recovery?:ReactNode,onSave:(p:PlayerProfile)=>void,onCancel?:()=>void}) {
 const [profile,setProfile]=useState(value),[error,setError]=useState('');
 const field=(key:keyof PlayerProfile,label:string,max:number)=> <label>{label}<input aria-label={label} maxLength={max} value={String(profile[key]??'')} onChange={e=>setProfile({...profile,[key]:e.target.value||null})}/></label>;
 return <form className="final-profile" onSubmit={e=>{e.preventDefault();if(busy||blocked)return;const parsed=playerProfileSchema.safeParse(profile);if(!parsed.success){setError('이름은 1~30자, 나이는 18~120세로 입력해 주세요. 선택 항목의 길이와 줄바꿈도 확인해 주세요.');return;}setError('');onSave(parsed.data);}}>
  <h2>플레이어 설정</h2><p>4학년 · 마지막 학기. 설정한 정보는 대화에서 직접 소개하기 전까지 서윤에게 공개되지 않습니다.</p>
  {field('name','이름 (필수)',30)}<label>나이<input aria-label="나이" type="number" min={18} max={120} value={profile.age} onChange={e=>setProfile({...profile,age:Number(e.target.value)})}/></label>
  <label>성별 (선택)<select aria-label="성별 (선택)" value={profile.gender} onChange={e=>setProfile({...profile,gender:e.target.value as PlayerProfile['gender']})}><option value="undisclosed">미공개</option><option value="male">남성</option><option value="female">여성</option><option value="nonbinary">논바이너리</option></select></label>
  {field('major','전공 (선택)',100)}{field('career_goal','희망 진로 (선택)',160)}{field('introduction','자기소개 (선택)',500)}
  {recovery}{error&&<p role="alert">{error}</p>}<button className="primary-button" disabled={busy||blocked} type="submit">{busy?'저장 중…':onCancel?'설정 저장':'우리의 마지막 학기 시작'}</button>{onCancel&&<button type="button" onClick={onCancel}>취소</button>}
 </form>;
}
export function FinalGamePage({api:newApi}:{api?:FinalBackendApi}) {
 const [olderTimeline,setOlderTimeline]=useState<TimelineEntry[]>([]);
 const [timelineCursor,setTimelineCursor]=useState<number|null>(null);
 const [api]=useState(()=>newApi??new FinalBackendApi()),[view,setView]=useState<FinalView|null>(null),[draft,setDraft]=useState(()=>{try{return sessionStorage.getItem('duolink.final.draft')??'';}catch{return '';}}),[busy,setBusy]=useState(false),[notice,setNotice]=useState(''),[editing,setEditing]=useState(false),[log,setLog]=useState(false),[older,setOlder]=useState<BackendMessage[]>([]),[cursor,setCursor]=useState<string|undefined>();
 function errorMessage(error:unknown){if(error instanceof GameApiError)return error.code==='CONTENT_REJECTED'?(error.message||'안전한 대화 범위에서 내용을 수정해 다시 보내 주세요.'):error.code==='STATE_CONFLICT'?'다른 요청으로 상태가 바뀌었습니다. 최신 상태를 확인해 주세요.':error.code==='SESSION_ENDED'?'이미 끝난 이야기입니다. 기록을 확인하거나 새 게임을 시작해 주세요.':'처리 결과를 확인해 주세요. 같은 요청을 다시 확인할 수 있습니다.';return '입력과 서버 연결을 확인해 주세요.';}
 async function run(task:()=>Promise<void>){if(busy)return;setBusy(true);setNotice('');try{await task();}catch(e){setNotice(errorMessage(e));}finally{setBusy(false);}}
 function accept(next:FinalView){setView(next);setOlder([]);setOlderTimeline([]);setTimelineCursor(next.timeline?.next_before??null);setCursor(next.page.next_before_id===null?undefined:String(next.page.next_before_id));}
 async function resume(){const id=api.savedSessionId();if(!id){setNotice('이 탭에 저장된 세션이 없습니다.');return;}api.selectSession(id);accept(await api.finalView(id));}
 async function send(retry=false){if(!view||view.state.story.ending_id)return;const id=view.state.session_id,pending=api.pendingRequest(id);const request=retry?pending:pending??{request_id:crypto.randomUUID(),expected_state_version:view.state.state_version,message:draft.trim()};if(!request||!request.message)return;
  try{await api.sendTurn(id,request);accept(await api.finalView(id));setDraft('');try{sessionStorage.removeItem('duolink.final.draft');}catch{}}
  catch(e){if(e instanceof GameApiError && ['STATE_CONFLICT','SESSION_ENDED','REQUEST_CONFLICT','CONTENT_REJECTED'].includes(e.code)){api.discardPending(id,request);accept(await api.finalView(id));}throw e;}}
 async function saveProfile(retry: boolean, profile?: PlayerProfile) {
  if (!view) return;
  const id = view.state.session_id;
  try {
   if (retry) await api.retryProfile(id);
   else if (profile) await api.updateProfile(id, profile, view.state.state_version);
   else return;
   accept(await api.finalView(id));
   if (retry) setNotice('이전 설정 요청을 확인했습니다. 새 편집 내용은 아직 저장되지 않았습니다.');
   else {
    setEditing(false);
    setNotice('플레이어 설정을 저장했습니다.');
   }
  } catch (error) {
   if (error instanceof GameApiError && ['STATE_CONFLICT','REQUEST_CONFLICT','SESSION_ENDED'].includes(error.code)) {
    accept(await api.finalView(id));
   }
   throw error;
  }
 }
 let pendingProfile = false, profileStorageError = false;
 if (view) {
  try { pendingProfile = !!api.pendingProfile(view.state.session_id); }
  catch { profileStorageError = true; }
 }
 const ending=view?.state.story.ending_id;const messages=view?[...new Map([...older,...view.page.messages].map(m=>[m.message_id,m])).values()].sort((a,b)=>a.message_id-b.message_id):[];
 const timeline=view?.timeline?[...new Map([...olderTimeline,...view.timeline.entries].map(m=>[m.order,m])).values()].sort((a,b)=>a.order-b.order):null;
 const latestTurn=timeline?.[timeline.length-1]?.turn_id;
 let pending=false;try{pending=!!view&&!!api.pendingRequest(view.state.session_id);}catch{}
 const profileRecovery = (pendingProfile&&<div className="recovery-actions">
 <p>확인되지 않은 이전 설정 요청이 있습니다. 새 설정을 저장하기 전에 이전 요청을 확인해 주세요.</p>
 <button type="button" disabled={busy} onClick={()=>void run(()=>saveProfile(true))}>이전 설정 요청 다시 확인</button>
 </div>);
 return <div className="app-shell final-game"><header className="app-header"><button className="wordmark" onClick={()=>{setView(null);setEditing(false);setLog(false);}}>DUOLINK</button><div className="header-right">우리의 마지막 학기 {view&&<><button className="text-button" disabled={busy} onClick={()=>setEditing(true)}>플레이어 설정</button><button className="text-button" disabled={busy} onClick={()=>{setView(null);setEditing(false);setLog(false);}}>새 게임</button></>}</div></header>
 {!view?<main className="welcome"><section className="welcome-copy"><p className="eyebrow">YOUR WORDS. OUR LAST SEMESTER.</p><h1>우리의<br/><em>마지막 학기</em></h1><p>대학교 마지막 학기, 처음 만나는 두 사람의 이야기.<br/>정해진 선택지 없이 당신의 말로 이어집니다.</p><button className="secondary-button" disabled={busy} onClick={()=>void run(resume)}>이 탭의 이야기 이어하기</button><ProfileForm value={blank} busy={busy} onSave={p=>void run(async()=>{accept(await api.createFinal(p));})}/><a href="?scenario=director_demo">기존 데모 열기</a></section><section className="backend-cover" aria-label="임시 장면"><p>한 마디에서 시작되는 이야기</p><small>승인 이미지 연결 전의 임시 장면입니다.</small></section></main>
 :<main className="game-layout"><section className="scene-stage backend-stage" aria-label="현재 장면"><div className="backend-location"><p className="eyebrow">CHAPTER {view.final.chapter} · {view.final.chapter_title}</p><p aria-label="현재 게임 날짜">{finalGameDate(view.final.day)}</p><h1>{view.final.location_name}</h1><p>{view.final.scene_mapping.remote?'각자의 공간에서 연락 중':'승인 자산 연결 전 · 중립적인 임시 장면'}</p>{!ending&&<p>{view.final.situation}</p>}</div><div className="scene-tools"><button className="secondary-button" onClick={()=>setLog(!log)}>{log?'기록 닫기':'LOG · 대화 기록'}</button></div>
 <section className="conversation" aria-label="자유 대화"><div className="dialogue-heading"><span>{view.final.character_name}</span><span role="status">{busy?'서윤이 생각하고 있어요…':ending?'이야기가 끝났습니다.':'당신의 이야기를 들려주세요.'}</span></div>
 {ending&&<div className="backend-ending" role="status"><strong>{({NORMAL:'노말 엔딩',BAD:'배드 엔딩',HAPPY:'해피 엔딩'})[ending]}</strong><p>마지막 대사와 기록은 계속 확인할 수 있습니다.</p></div>}
  <div className="dialogue-card" aria-live="polite">{(log||messages.length===0)&&<article className="message message-character"><span className="speaker">{view.final.character_name} · 첫 만남</span><p>{view.final.opening_reply}</p></article>}{timeline?(log?timeline:timeline.filter(m=>m.turn_id===latestTurn)).map(m=>m.kind==='NARRATION'?<article className="story-narration" aria-label="상황 묘사" key={m.order}><p>{m.content}</p></article>:<article className={'message message-'+m.kind.toLowerCase()} key={m.order}><span className="speaker">{m.kind==='PLAYER'?'나':view.final.character_name}</span><p>{m.content}</p></article>):(log?messages:messages.slice(-2)).map(m=><article className={'message message-'+m.speaker.toLowerCase()} key={m.message_id}><span className="speaker">{m.speaker==='PLAYER'?'나':view.final.character_name}</span><p>{m.content}</p></article>)}</div>
  {log&&(timeline?timelineCursor!==null:cursor)&&<button disabled={busy} onClick={()=>void run(async()=>{if(timeline&&timelineCursor!==null){const page=await api.timeline(view.state.session_id,timelineCursor);if(page.state_version!==view.state.state_version)throw new GameApiError('STATE_CONFLICT','기록이 변경됐어요.',true);setOlderTimeline(old=>[...page.entries,...old]);setTimelineCursor(page.next_before);}else{const page=await api.rawPage(view.state.session_id,cursor);setOlder(old=>[...page.messages,...old]);setCursor(page.next_before_id===null?undefined:String(page.next_before_id));}})}>이전 대화 더 보기</button>}
 {pending&&<p>미확정 요청이 있습니다. 새 입력을 보내기 전에 결과를 확인해 주세요.</p>}<div className="recovery-actions"><button className="secondary-button" disabled={busy} onClick={()=>void run(async()=>accept(await api.finalView(view.state.session_id)))}>최신 상태 확인</button>{pending&&<button disabled={busy} onClick={()=>void run(()=>send(true))}>동일 요청 다시 확인</button>}</div>
 <form className="final-chat-form" onSubmit={e=>{e.preventDefault();void run(()=>send());}}><FinalSuggestions api={api} sessionId={view.state.session_id} version={view.state.state_version} disabled={busy||!!ending||pending} onChoose={text=>{setDraft(text);try{sessionStorage.setItem('duolink.final.draft',text);}catch{}}}/><label className="final-chat-label">대화 입력<textarea aria-label="대화 입력" maxLength={2000} readOnly={busy||!!ending||pending} value={draft} onChange={e=>{setDraft(e.target.value);try{sessionStorage.setItem('duolink.final.draft',e.target.value);}catch{}}}/></label><button className="primary-button" disabled={busy||!!ending||pending||!draft.trim()} type="submit">대사 보내기</button></form>
 {!editing&&profileRecovery}</section>
 {profileStorageError&&<p role="alert">이 탭의 이전 설정 요청을 읽을 수 없습니다.</p>}
 {editing&&<ProfileForm key={view.state.session_id} value={view.final.profile??blank} busy={busy}
  blocked={pendingProfile||profileStorageError} recovery={profileRecovery} onCancel={()=>setEditing(false)}
  onSave={p=>void run(()=>saveProfile(false,p))}/>}</section></main>}
 {notice&&<p className="notice" role="alert">{notice}</p>}{api.saveNotice&&<p role="alert">{api.saveNotice}</p>}<footer>이 탭에서 저장하고 이어갑니다. 브라우저 종료 후의 계정 저장은 연결 준비 중입니다.</footer></div>;
}
