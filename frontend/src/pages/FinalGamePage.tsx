import {useEffect,useEffectEvent,useRef,useState,useSyncExternalStore,type ReactNode} from 'react';
import {createPortal} from 'react-dom';
import {FinalBackendApi,type FinalView,type FinalVoiceSample,type FinalVoiceStatus} from '../services/game/finalBackend';
import {playerProfileSchema,type PlayerProfile} from '../types/finalGame';
import {GameApiError} from '../services/game/api';
import type {GameMessage} from '../types/game';
import {backendMessage,backendMessageId} from '../services/game/backendSnapshotMapper';
import {finalSceneStill} from '../services/game/finalSceneStills';
import {useGameVoice} from '../services/voice/useGameVoice';
import {dialogueVolume} from '../state/voicePreferences';
import {BrowserSpeechDriver} from '../services/voice/browserSpeech';
import {VoiceSettings, VoiceToggles} from '../components/voice/VoiceSettings';
import {FinalVoiceRecording,findFinalVoiceSample,useFinalVoiceSamples} from '../components/voice/FinalVoiceRecording';
import {FinalStoryArtwork} from '../components/scene/FinalStoryArtwork';
import {ChatInput} from '../components/chat/ChatInput';
import {LogDialog} from '../components/chat/LogDialog';
import {FinalSuggestions} from '../components/FinalSuggestions';
import {LineIcon} from '../components/LineIcon';
import {PlayerReferencePhoto} from '../components/scene/PlayerReferencePhoto';
import {saveReferencePhoto} from '../services/game/referencePhoto';
import '../finalStory.css';
export function finalGameDate(day:number) {
 const d=new Date(Date.UTC(2026,8,2+day));
 return `${d.getUTCFullYear()}년 ${d.getUTCMonth()+1}월 ${d.getUTCDate()}일`;
}

const blank:PlayerProfile={name:'',age:23,year:4,semester:2,gender:'undisclosed',major:null,career_goal:null,introduction:null};

type VoiceModelRow = { status: FinalVoiceStatus | null; browserVoice: string | null; refreshing: boolean; failed: boolean };
type VoiceModelSpeaker = 'player' | 'npc';
type VoiceSelection = Pick<FinalVoiceSample,'profile_id'|'version'> | null;

function readVoiceSelection(storage: Storage | undefined, key: string): VoiceSelection | undefined {
 try {
  const value=storage?.getItem(key);
  return value == null ? undefined : JSON.parse(value);
 }catch{return undefined;}
}

function useFinalVoiceModels(api: FinalBackendApi, key: string, sessionId: string) {
 const [models,setModels]=useState<({key:string}&Record<VoiceModelSpeaker,VoiceModelRow>)|null>(null);
 const requests=useRef<Partial<Record<VoiceModelSpeaker,AbortController>>>({});
 const empty={status:null,browserVoice:null,refreshing:Boolean(key),failed:false};
 const current=models?.key===key ? models : {key,player:empty,npc:empty};

 function read(signal:AbortSignal):Promise<VoiceModelRow> {
  const browserVoice=new BrowserSpeechDriver().voices().find(voice=>/^ko(?:-|_|$)/i.test(voice.lang)&&voice.local)?.name??null;
  const status=key ? api.voiceStatus(sessionId||null,signal) : Promise.resolve({available:false});
  return status.then(value=>({status:value,browserVoice,refreshing:false,failed:false}),
   ()=>({status:null,browserVoice,refreshing:false,failed:true}));
 }
 useEffect(()=>{
  const initial=new AbortController();
  void read(initial.signal).then(row=>{if(!initial.signal.aborted)setModels({key,player:row,npc:row});});
  return ()=>{
   initial.abort();
   for(const request of Object.values(requests.current))request.abort();
   requests.current={};
  };
 },[api,key,sessionId]);

 function refresh(speaker:VoiceModelSpeaker) {
  if(current[speaker].refreshing||requests.current[speaker])return;
  const request=new AbortController();
  requests.current[speaker]=request;
  setModels(previous=>previous?.key===key ? {...previous,[speaker]:{...previous[speaker],refreshing:true}} : previous);
  void read(request.signal).then(row=>{
   if(request.signal.aborted)return;
   delete requests.current[speaker];
   setModels(previous=>previous?.key===key ? {...previous,[speaker]:row} : previous);
  });
 }
 return {...current,refresh};
}

const openingNarration = [
 '2026년 9월, 대학 생활의 마지막 학기.',
 '졸업을 앞둔 당신에게 찾아온 평범한 하루.',
 '어느 교양 수업에서 우연히 만난 한 사람, 한서윤.',
 '사소한 대화에서 시작된 인연은 어떤 추억으로 남게 될까요?',
 '당신과 그녀의 마지막 학기, 지금 시작됩니다.',
];

function OpeningNarrationAudio({onComplete}:{onComplete:()=>void}) {
 const audio=useRef<HTMLAudioElement>(null);
 const [offerPlay,setOfferPlay]=useState(false);
 useEffect(()=>{
  const player=audio.current;
  if(!player)return;
  let active=true;
  let attempted=false;
  const frame=requestAnimationFrame(()=>{
   attempted=true;
   void player.play().catch(()=>{if(active)setOfferPlay(true);});
  });
  return ()=>{
   active=false;
   cancelAnimationFrame(frame);
   if(attempted)player.pause();
  };
 },[]);
 return <>
  <audio ref={audio} src={`${import.meta.env.BASE_URL}media/audio/opening-narration.wav`}
   preload="auto" onPlay={()=>setOfferPlay(false)} onEnded={onComplete} onError={()=>setOfferPlay(false)}/>
  {offerPlay&&<button type="button" className="secondary-button"
   onClick={()=>{void audio.current?.play().catch(()=>{});}}>내레이션 듣기</button>}
 </>;
}

function openingMessage(view: FinalView): GameMessage {
 return {message_id:'final_opening',sequence:0,turn_id:'final_opening',speaker:'CHARACTER',
  character_id:view.state.scene.character_id,content:view.final.opening_reply};
}

function DialogueSpeaker({name,preparingLabel}:{name:string;preparingLabel?:string}) {
 return <div className="final-dialogue-speaker">
  <span className="final-speaker">{name}</span>
  {preparingLabel&&<span className="final-voice-spinner" role="status" aria-label={preparingLabel} title={preparingLabel}/>}
 </div>;
}

function ProfileForm({value,busy,blocked=false,recovery,compact=false,photo,voiceAction,onSave,onCancel}:{value:PlayerProfile,busy:boolean,blocked?:boolean,recovery?:ReactNode,compact?:boolean,photo:ReactNode,voiceAction?:ReactNode,onSave:(p:PlayerProfile)=>void,onCancel?:()=>void}) {
 const [profile,setProfile]=useState(value),[error,setError]=useState('');
 const field=(key:keyof PlayerProfile,label:string,max:number)=> <label>{label}<input aria-label={label} autoFocus={compact&&key==='name'} maxLength={max} value={String(profile[key]??'')} onChange={e=>setProfile({...profile,[key]:e.target.value||null})}/></label>;
 const optionalFields=<>
  <label>성별 (선택)<select aria-label="성별 (선택)" value={profile.gender} onChange={e=>setProfile({...profile,gender:e.target.value as PlayerProfile['gender']})}><option value="undisclosed">미공개</option><option value="male">남성</option><option value="female">여성</option><option value="nonbinary">논바이너리</option></select></label>
  {field('major','직업 또는 전공 (선택)',100)}{field('career_goal','희망 진로 (선택)',160)}{field('introduction','자기소개 (선택)',500)}
 </>;
 return <form className={compact?'final-profile final-profile-compact':'final-profile'} onSubmit={e=>{e.preventDefault();if(busy||blocked)return;const parsed=playerProfileSchema.safeParse(profile);if(!parsed.success){setError('이름은 1~30자, 나이는 18~120세로 입력해 주세요. 선택 항목의 길이와 줄바꿈도 확인해 주세요.');return;}setError('');onSave(parsed.data);}}
  onKeyDown={event=>{if(compact&&!busy&&event.key==='Escape')onCancel?.();}}>
  <h2>플레이어 설정</h2>
  <p>설정한 정보는 대화에서 직접 소개하기 전까지 서윤에게 공개되지 않습니다.</p>
  <div className="final-profile-required">
   {field('name','이름 (필수)',30)}
   <label>나이<input aria-label="나이" type="number" min={18} max={120} value={profile.age} onChange={e=>setProfile({...profile,age:Number(e.target.value)})}/></label>
  </div>
  {compact ? <details className="final-profile-details">
   <summary>선택 정보</summary>
   <div>{optionalFields}</div>
  </details> : optionalFields}
  {photo}{voiceAction}
  {recovery}{error&&<p role="alert">{error}</p>}
  <div className="final-profile-actions">
   <button className="primary-button" disabled={busy||blocked} type="submit">{busy?'저장 중…':compact?'우리의 마지막 학기 시작':'설정 저장'}</button>
   {onCancel&&<button className="text-button" type="button" disabled={busy} onClick={onCancel}>취소</button>}
  </div>
 </form>;
}
export function FinalGamePage({api:newApi,storage,accountSave=false,accountVoiceScope,voiceTarget,homeRequest=0,screen='game'}:{api?:FinalBackendApi;storage?:Storage;accountSave?:boolean;accountVoiceScope?:string;voiceTarget?:HTMLElement|null;homeRequest?:number;screen?:'game'|'voice'|'hidden'}) {
 const [api]=useState(()=>newApi??new FinalBackendApi(undefined,storage)),[view,setView]=useState<FinalView|null>(null),[draft,setDraft]=useState(()=>{try{return (storage??sessionStorage).getItem('duolink.final.draft')??'';}catch{return '';}}),[busy,setBusy]=useState(false),[notice,setNotice]=useState(''),[editing,setEditing]=useState(false),[log,setLog]=useState(false);
 const [recoveryNeeded,setRecoveryNeeded]=useState(false);
 const [starting,setStarting]=useState(false);
 const [narrating,setNarrating]=useState(false);
 const narrationPanel=useRef<HTMLElement>(null);
 const sceneHeading=useRef<HTMLHeadingElement>(null);
 useEffect(()=>{if(narrating)narrationPanel.current?.focus();},[narrating]);
 const [draftPhoto,setDraftPhoto]=useState<Blob|null>(null);
 const [photoBusy,setPhotoBusy]=useState(false);
 const newGameButton=useRef<HTMLButtonElement>(null);
 const [openMenu,setOpenMenu]=useState<'header'|'chapter'|null>(null);
 const menu=useRef<HTMLDivElement>(null);
 const menuButton=useRef<HTMLButtonElement>(null);
 const chapterMenu=useRef<HTMLDivElement>(null);
 const chapterButton=useRef<HTMLButtonElement>(null);
 const [turnAction,setTurnAction]=useState<'sending'|'checking'|null>(null);
 const [recordingOpen,setRecordingOpen]=useState(false);
 const sessionId=view?.state.session_id??'';
 const historyScroll=useRef<HTMLDivElement>(null);
 const latestMessageId=view?.page.messages.at(-1)?.message_id;
 useEffect(()=>{
  const panel=historyScroll.current;
  if(panel)panel.scrollTop=panel.scrollHeight;
 },[sessionId,narrating,latestMessageId]);
 let savedSessionId: string | null = null, resumeUnavailable = false;
 if(!view){
  try{savedSessionId=api.savedSessionId();}catch{resumeUnavailable=true;}
 }
 const dialogueSession=sessionId;
 const voiceSession=dialogueSession||(screen==='voice' ? savedSessionId : null)||'';
 const samples=useFinalVoiceSamples(accountVoiceScope??voiceSession);
 const legacySamples=useFinalVoiceSamples(accountVoiceScope ? voiceSession : '');
 const [voiceSelection,setVoiceSelection]=useState<{key:string;sample:VoiceSelection}|null>(null);
 const legacyKey=`duolink.final-voice-selection.${voiceSession}`;
 const voiceKey=accountVoiceScope ? `duolink.final-voice-selection.${accountVoiceScope}` : legacyKey;
 let tabStorage: Storage | undefined, selectionStorage: Storage | undefined;
 try {tabStorage=storage??sessionStorage;selectionStorage=accountVoiceScope ? localStorage : tabStorage;}catch{ /* Selection can still be used in this tab. */ }
 const selection=voiceSelection?.key===voiceKey ? voiceSelection.sample : readVoiceSelection(selectionStorage,voiceKey);
 const clone=accountVoiceScope&&selection===undefined&&voiceSession
  ? findFinalVoiceSample(voiceSession,legacySamples,readVoiceSelection(tabStorage,legacyKey)??null)
  : findFinalVoiceSample(voiceSession,samples,selection??null);
 const statusKey=voiceSession||(accountSave&&screen==='voice' ? 'account' : '');
 const {player:playerModel,npc:npcModel,refresh:refreshVoiceModel}=useFinalVoiceModels(api,statusKey,voiceSession);
 const heroineReady=npcModel.status!==null;
 const heroineAvailable=npcModel.status?.heroine_available===true;
 const cloneAvailable=Boolean(clone&&playerModel.status?.available);
 function selectVoice(sample:FinalVoiceSample|null){
  const selected=sample&&{profile_id:sample.profile_id,version:sample.version};
  setVoiceSelection({key:voiceKey,sample:selected});
  try{selectionStorage?.setItem(voiceKey,JSON.stringify(selected));}catch{ /* In-memory selection remains available. */ }
 }
 const {controller,preferences,state:voice}=useGameVoice<FinalVoiceSample>(undefined,storage,{
  synthesize:(sample,text,context,signal)=>api.cloneVoice(sample,context.messageId==='player-preview' ? {preview:text} : context,signal),
  synthesizeHeroine:(context,signal)=>api.heroineVoice(context,signal),
  synthesizeHeroinePreview:(_context,signal)=>api.heroineVoicePreview(signal),
 },clone,cloneAvailable,heroineAvailable);
 useEffect(()=>{
  controller.setSuspended(recordingOpen);
  return ()=>controller.setSuspended(false);
 },[controller,recordingOpen]);
 const settings=useSyncExternalStore(preferences.subscribe,preferences.getSnapshot);
 const npcEnabled=dialogueVolume(settings,'CHARACTER')>0;
 const [voiceOpen,setVoiceOpen]=useState(false);
 useEffect(()=>{
  if(screen!=='game'){setLog(false);setOpenMenu(null);}
  setRecordingOpen(false);
 },[screen]);
 useEffect(()=>{
  if(!openMenu)return;
  const activeMenu=openMenu==='chapter'?chapterMenu:menu;
  const activeButton=openMenu==='chapter'?chapterButton:menuButton;
  function closeFromOutside(event:PointerEvent){
   if(event.target instanceof Node&&!activeMenu.current?.contains(event.target))setOpenMenu(null);
  }
  function closeFromKeyboard(event:KeyboardEvent){
   if(event.key!=='Escape')return;
   event.preventDefault();
   setOpenMenu(null);
   activeButton.current?.focus();
  }
  document.addEventListener('pointerdown',closeFromOutside);
  document.addEventListener('keydown',closeFromKeyboard);
  return ()=>{
   document.removeEventListener('pointerdown',closeFromOutside);
   document.removeEventListener('keydown',closeFromKeyboard);
  };
 },[openMenu]);
 function chooseMenuAction(action:()=>void){
  (openMenu==='chapter'?chapterButton:menuButton).current?.focus();
  setOpenMenu(null);
  action();
 }
 const [speech,setSpeech]=useState<{context:string;messages:GameMessage[];opening?:boolean}>({context:'',messages:[]});
 const [dispatchedSpeech,setDispatchedSpeech]=useState<typeof speech|null>(null);
 const hasNpcSpeech=speech.messages.some(message=>message.speaker==='CHARACTER');
 const canDispatchSpeech=(!hasNpcSpeech||heroineReady)&&(!speech.opening||(npcEnabled&&!!voice.voiceName));
 const waitsForNpcStatus=hasNpcSpeech&&!heroineReady&&!npcModel.failed&&npcEnabled;
 const speechPending=speech!==dispatchedSpeech&&(canDispatchSpeech||waitsForNpcStatus)
  &&speech.messages.some(message=>dialogueVolume(settings,message.speaker)>0);
 const voiceBusy=speechPending||voice.speaking!==null||voice.queued>0;
 useEffect(()=>{
  if(dispatchedSpeech===speech||!canDispatchSpeech)return;
  controller.consume(speech.context,speech.messages);
  setDispatchedSpeech(speech);
 },[controller,speech,dispatchedSpeech,canDispatchSpeech]);
 function errorMessage(error:unknown){
  if(error instanceof GameApiError){
   if(error.code==='CONTENT_REJECTED'){
    // Only the adapter's fixed public notice may pass through; never raw diagnostics.
    const reported='다른 사람에게 들은 말 때문에 속상한 상황이군요. 안전성 검사로 원문을 저장하지 않았습니다. 그 표현을 반복하지 않고 상황과 기분만 이야기해 주세요.';
    return error.message===reported?reported:'안전한 대화 범위에서 내용을 수정해 다시 보내 주세요.';
   }
   return error.code==='STATE_CONFLICT'?'다른 곳에서 이야기가 진행됐어요. 현재 장면을 다시 불러올 수 있습니다.':error.code==='SESSION_ENDED'?'이미 끝난 이야기입니다. 대화 기록을 열거나 처음으로 돌아가세요.':'연결을 확인한 뒤 현재 장면을 다시 불러와 주세요.';
  }
  return '연결을 확인한 뒤 다시 시도해 주세요.';
 }
 async function run(task:()=>Promise<void>){
  if(busy)return;
  setBusy(true);setNotice('');setRecoveryNeeded(false);
  try{await task();}catch(e){setNotice(errorMessage(e));setRecoveryNeeded(true);}finally{setBusy(false);}
 }
 function changeDraft(value: string) {
  setDraft(value);
  try{(storage??sessionStorage).setItem('duolink.final.draft',value);}catch{}
 }
 function accept(next:FinalView,spoken:GameMessage[]=[],opening=false){
  setView(next);
  setSpeech({context:next.state.session_id+'|'+next.final.scene_mapping.context_id,messages:spoken,opening});
 }
 function leave(){controller.stop();setSpeech({context:'',messages:[]});setView(null);setNarrating(false);setEditing(false);setLog(false);setOpenMenu(null);setNotice('');setRecoveryNeeded(false);setStarting(false);setDraftPhoto(null);setRecordingOpen(false);}
 const handledHomeRequest=useRef(homeRequest);
 const returnHome=useEffectEvent(leave);
 useEffect(()=>{
  if(busy||screen!=='game'||handledHomeRequest.current===homeRequest)return;
  handledHomeRequest.current=homeRequest;
  returnHome();
 },[busy,screen,homeRequest]);
 async function start(profile:PlayerProfile){
  const next=await api.createFinal(profile);
  if(draftPhoto){
   try{await saveReferencePhoto(next.state.session_id,draftPhoto);}
   catch{setNotice('참고 사진을 저장하지 못했어요. 플레이어 설정에서 다시 선택해 주세요.');}
  }
  const fresh=next.state.state_version===0&&next.page.messages.length===0;
  setDraftPhoto(null);
  setStarting(false);
  setNarrating(fresh);
  accept(next);
 }
 function finishNarration(){
  if(!view||!narrating)return;
  setNarrating(false);
  accept(view,[openingMessage(view)],true);
  sceneHeading.current?.focus({preventScroll:true});
 }
 async function resume(){const id=api.savedSessionId();if(!id){setNotice(accountSave?'계정에 저장된 이야기가 없습니다.':'이 탭에 저장된 세션이 없습니다.');return;}api.selectSession(id);accept(await api.finalView(id));}
 async function send(retry=false){if(!view||view.state.story.ending_id||voiceBusy)return;const id=view.state.session_id,pending=api.pendingRequest(id);
  if(pending&&!retry)return;
  const request=retry?pending:{request_id:crypto.randomUUID(),expected_state_version:view.state.state_version,message:draft.trim()};
  if(!request||!request.message)return;
  setTurnAction(retry?'checking':'sending');
  try {
   const receipt=await api.sendTurn(id,request);
   const next=await api.finalView(id);
   const fresh=!retry&&receipt.status==='SUCCEEDED'&&next.state.state_version===request.expected_state_version+1;
   const spoken=fresh?next.page.messages.filter(message=>message.turn_id===request.request_id).map(backendMessage):[];
   accept(next,spoken);setDraft('');try{(storage??sessionStorage).removeItem('duolink.final.draft');}catch{}
  }
  catch(e){
   if(e instanceof GameApiError&&['STATE_CONFLICT','SESSION_ENDED','REQUEST_CONFLICT','CONTENT_REJECTED'].includes(e.code)){
    api.discardPending(id,request);
    try{accept(await api.finalView(id));}catch{ /* Retain the original rejection and confirmed scene. */ }
   }
   throw e;
  }
  finally {setTurnAction(null);}
 }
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
 const ending=view?.state.story.ending_id;
 const canResume=Boolean(savedSessionId);
 const school=['loc_classroom','loc_library','loc_campus'].includes(view?.final.scene_mapping.location_id??'');
 const currentLine=view?.page.messages.findLast(message=>message.speaker==='CHARACTER');
 const lastTimelineEntry=view?.timeline?.entries.at(-1);
 const currentTurn=lastTimelineEntry
  ?view!.timeline!.entries.filter(entry=>entry.turn_id===lastTimelineEntry.turn_id):[];
 const firstMeeting=view?.state.story.active_event_id==='event_01_first_meeting'
  ||view?.final.scene_mapping.event_id==='event_01_first_meeting';
 const openingStill=view?.state.story.active_event_id==='event_01_first_meeting'
  &&view.final.scene_mapping.location_id==='loc_classroom'&&!ending;
 const locationStill=view&&!ending ? finalSceneStill(view.final.scene_mapping.location_id,view.state.story.active_event_id,view.final.scene_mapping.event_id) : undefined;
 const situation=view?.final.situation;
 const showSituation=situation&&!/^저기\s*[.…]*\s*혹시 이번 교양 수업 3조 맞으세요[?？]$/.test(situation.trim());
 const characterEntrance=speech.opening&&!currentLine&&firstMeeting;
 let pending=false;try{pending=!!view&&!!api.pendingRequest(view.state.session_id);}catch{}
 const profileRecovery = (pendingProfile&&<div className="recovery-actions">
 <p>확인되지 않은 이전 설정 요청이 있습니다. 새 설정을 저장하기 전에 이전 요청을 확인해 주세요.</p>
 <button type="button" disabled={busy} onClick={()=>void run(()=>saveProfile(true))}>이전 설정 요청 다시 확인</button>
 </div>);
 const quickVoice = voiceTarget && createPortal(<VoiceToggles preferences={preferences}/>,voiceTarget);
 if(screen==='voice')return <><VoiceSettings preferences={preferences} controller={controller}
  playerAction={accountVoiceScope&&<div className="voice-actions">
   <button type="button" className="secondary-button" onClick={()=>setRecordingOpen(true)}>사용자 지정 음성 녹음하기</button>
   <button type="button" className="secondary-button" aria-label="플레이어 음성 미리듣기" onClick={controller.previewPlayer}>음성 미리듣기</button>
  </div>}
  models={{
  player:{name:cloneAvailable ? (playerModel.status?.player_model==='v1' ? '내 복제 음성 (Qwen3-TTS V1)' : '내 복제 음성 (Qwen3-TTS Base)') : playerModel.browserVoice,
   refreshing:playerModel.refreshing,refresh:()=>refreshVoiceModel('player')},
  npc:{name:heroineAvailable ? '한서윤 (Qwen3-TTS V2)' : npcModel.browserVoice,
   refreshing:npcModel.refreshing,refresh:()=>refreshVoiceModel('npc')},
 }}/>{recordingOpen&&accountVoiceScope&&<FinalVoiceRecording api={api} sessionId="" samples={samples} active={clone}
  onUse={selectVoice} onClose={()=>setRecordingOpen(false)}/>}</>;
 if(screen==='hidden')return quickVoice ?? null;
 const dialogueStatus=<>
  {npcEnabled&&npcModel.failed&&<p className="voice-inline-notice" role="status">한서윤 음성 연결을 확인하지 못했어요. 음성 설정에서 NPC 음성을 다시 확인해 주세요.</p>}
  {settings.master_volume>0&&voice.notice&&<div className="voice-inline-notice">
   <span role="status">{voice.notice}</span>
   {voice.playbackBlocked&&<button type="button" className="text-button" onClick={controller.retryBlocked}>음성 재생</button>}
  </div>}
  {!editing&&profileRecovery}
  {profileStorageError&&<p role="alert">이 탭의 이전 설정 요청을 읽을 수 없습니다.</p>}
 </>;
 const timelineTurn=view&&lastTimelineEntry&&currentTurn.length>0&&
  <div className="final-turn-timeline" aria-label="현재 턴의 대화와 상황" aria-live="polite" tabIndex={0} key={lastTimelineEntry.turn_id}>
   {currentTurn.map(entry=>{
    if(entry.kind==='NARRATION')return <article key={entry.order} className="story-narration" aria-label="상황 묘사"><p>{entry.content}</p></article>;
    const message=view.page.messages.find(item=>item.turn_id===entry.turn_id&&item.speaker===entry.kind&&item.content===entry.content);
    return <article key={entry.order} className="final-history-message" data-speaker={entry.kind}>
     <DialogueSpeaker name={entry.kind==='PLAYER'?'나':view.final.character_name}
      preparingLabel={entry.kind==='CHARACTER'&&message&&voice.preparingMessageId===backendMessageId(message.message_id)?'한서윤 음성 준비 중':undefined}/>
     <p>{entry.content}</p>
    </article>;
   })}
  </div>;
 const composer=view&&!narrating&&!ending&&<section className="final-dialogue final-composer" aria-label="자유 대화">
   {turnAction&&<p className="final-feedback" role="status">{turnAction==='checking'?'이전 답변을 확인하고 있어요…':'서윤이 답장을 쓰고 있어요…'}</p>}
   {!turnAction&&voiceBusy&&<p className="final-feedback" role="status">
    {voice.playing?'음성 재생이 끝나면 다음 대사를 입력할 수 있어요.':'음성을 준비하고 있어요. 잠시만 기다려 주세요.'}
   </p>}
   {!busy&&pending&&<div className="final-feedback final-recovery" role="status">
    <p>방금 보낸 대사의 답변을 아직 확인하지 못했어요.</p>
    <button type="button" className="secondary-button" disabled={voiceBusy} onClick={()=>void run(()=>send(true))}>이전 답변 확인</button>
   </div>}
   {!pending&&notice&&<div className="final-feedback final-recovery" role={recoveryNeeded?'alert':'status'}>
    <p>{notice}</p>
    {recoveryNeeded&&<button type="button" className="secondary-button" onClick={()=>void run(async()=>accept(await api.finalView(view.state.session_id)))}>현재 장면 다시 불러오기</button>}
   </div>}
   <div className="final-suggestion-area">
    <FinalSuggestions api={api} sessionId={view.state.session_id} version={view.state.state_version}
     disabled={busy||pending||voiceBusy} onChoose={changeDraft}/>
   </div>
   <ChatInput id="final-dialogue-input" label="대화 입력" maxLength={2000} focusOnUnlock={false}
    value={draft} locked={busy||pending||voiceBusy} onChange={changeDraft} onSubmit={()=>void run(()=>send())}/>
  {dialogueStatus}
 </section>;
 const sceneCaption=view&&<>
  <span className="final-chapter-caption">챕터 {view.final.chapter}<span className="final-chapter-title"> · {view.final.chapter_title}</span></span>
  <span className="final-location-name">{view.final.location_name}</span>
  <span className="final-chapter-caption" aria-label="현재 게임 날짜">{finalGameDate(view.final.day)}</span>
  {view.final.scene_mapping.remote&&<span className="final-chapter-caption">각자의 공간에서 연락 중</span>}
 </>;
 return <div className="app-shell final-game">
  {!accountSave&&<header className="app-header">
   <button className="wordmark" disabled={busy} onClick={leave}>DUOLINK</button>
   <div className="header-right">
    <div className="final-menu" ref={menu}>
     <button ref={menuButton} type="button" className="final-menu-toggle" aria-label="메뉴"
      aria-expanded={openMenu==='header'} aria-controls="final-game-menu" onClick={()=>setOpenMenu(open=>open==='header'?null:'header')}>
      <LineIcon name="menu"/>
     </button>
     <nav id="final-game-menu" className="final-menu-panel" aria-label="게임 메뉴" hidden={openMenu!=='header'}>
      <button type="button" onClick={()=>chooseMenuAction(()=>setVoiceOpen(true))}>음성 설정</button>
      {import.meta.env.DEV&&!accountSave&&<div className="final-menu-dev">
       <span>개발 메뉴</span>
       <a href="?scenario=director_demo">기존 데모 열기</a>
      </div>}
     </nav>
    </div>
   </div>
  </header>}
 {!view?<main className="final-welcome">
  <img className="final-welcome-image" src="/media/backgrounds/school-courtyard-v1.png" alt="" fetchPriority="high"/>
  <div className="final-welcome-content">
   <section className="final-welcome-story" aria-labelledby="final-welcome-title">
    <h1 id="final-welcome-title">우리의<br/><em>마지막 학기</em></h1>
    <p>졸업을 앞둔 마지막 학기, 교양 수업에서 한서윤을 만납니다. 두 사람의 이야기는 당신의 대화로 이어집니다.</p>
    {!starting&&<div className="final-welcome-actions">
     <button ref={newGameButton} className="primary-button" type="button" disabled={busy} onClick={()=>setStarting(true)}>새 게임</button>
     {canResume&&<button className="secondary-button" type="button" disabled={busy} onClick={()=>void run(resume)}>{accountSave?'내 이야기 이어하기':'이 탭의 이야기 이어하기'}</button>}
    </div>}
    {resumeUnavailable&&<p role="status">이전에 저장한 게임을 찾을 수 없어요.</p>}
   </section>
   {starting&&<ProfileForm value={blank} busy={busy} blocked={photoBusy} compact
    photo={<PlayerReferencePhoto draft={draftPhoto} onDraft={setDraftPhoto} onBusy={setPhotoBusy} disabled={busy}/>}
    onSave={p=>void run(()=>start(p))}
    onCancel={()=>{setStarting(false);setDraftPhoto(null);setNotice('');requestAnimationFrame(()=>newGameButton.current?.focus());}}/>}
  </div>
 </main>
 :<main className="game-layout final-play" data-setting={school&&!ending?'school':'default'}>
  <section className="scene-stage backend-stage final-stage" aria-label="현재 장면">
   {!view.final.scene_mapping.remote&&<FinalStoryArtwork key={view.final.scene_mapping.context_id} api={api}
    session={view.state.session_id} context={view.final.scene_mapping.context_id}
    backgroundOnly={narrating} characterEntrance={characterEntrance} openingStill={openingStill} locationStill={locationStill}/>}
   <div className="final-stage-tools">
    <div className="final-scene-info" ref={chapterMenu}>
     <h1 ref={sceneHeading} tabIndex={-1} aria-label={view.final.location_name}>
      {narrating?<span className="final-chapter-label">{sceneCaption}</span>:
       <button type="button" ref={chapterButton} className="final-chapter-toggle" aria-label={`챕터 ${view.final.chapter}`}
       aria-expanded={openMenu==='chapter'} aria-controls="final-chapter-menu"
       onClick={()=>setOpenMenu(open=>open==='chapter'?null:'chapter')}>
        {sceneCaption}
       </button>}
     </h1>
     {!narrating&&<div id="final-chapter-menu" className="final-menu-panel final-chapter-panel" hidden={openMenu!=='chapter'}>
      <button type="button" disabled={busy} onClick={()=>chooseMenuAction(leave)}>새 게임</button>
      <button type="button" aria-haspopup="dialog" onClick={()=>chooseMenuAction(()=>setLog(true))}>LOG · 대화 기록</button>
     </div>}
    </div>
    {!narrating&&<button type="button" className="final-menu-toggle" aria-label="플레이어 설정"
     disabled={busy} onClick={()=>setEditing(true)}><LineIcon name="settings"/></button>}
   </div>
   {narrating?<section className="final-narration" aria-label="내레이션" ref={narrationPanel} tabIndex={-1}>
    <div className="final-narration-text">{openingNarration.map(line=><p key={line}>{line}</p>)}</div>
    <div className="final-narration-actions">
     <OpeningNarrationAudio onComplete={finishNarration}/>
     <button type="button" className="secondary-button" onClick={finishNarration}>내레이션 건너뛰기</button>
    </div>
   </section>:!ending&&<>
    <aside className="final-dialogue final-history" aria-label="채팅 내역">
     {showSituation&&<p className="final-situation">{situation}</p>}
     <div className="final-history-scroll" role="log" aria-label="최근 대화" ref={historyScroll} tabIndex={0}>
      <ol>
       {view.page.next_before_id===null&&<li className="final-history-message">
        <DialogueSpeaker name={view.final.character_name}
         preparingLabel={voice.preparingMessageId==='final_opening'?'첫인사 음성 준비 중':undefined}/>
        <p>{view.final.opening_reply}</p>
       </li>}
       {view.page.messages.filter(message=>message.turn_id!==lastTimelineEntry?.turn_id).map(message=><li className="final-history-message" data-speaker={message.speaker} key={message.message_id}>
        <DialogueSpeaker name={message.speaker==='PLAYER'?'나':view.final.character_name}
         preparingLabel={message.speaker==='CHARACTER'&&voice.preparingMessageId===backendMessageId(message.message_id)?'한서윤 음성 준비 중':undefined}/>
        <p>{message.content}</p>
       </li>)}
      </ol>
      {timelineTurn}
     </div>
    </aside>
    {composer}
   </>}
  </section>
  {ending&&<section className="final-dialogue" aria-label="이야기 결말">
   <h2 className="final-ending-title">{({NORMAL:'노말 엔딩',BAD:'배드 엔딩',HAPPY:'해피 엔딩'})[ending]}</h2>
   {timelineTurn||(currentLine&&<article className="final-current-line">
    <DialogueSpeaker name={view.final.character_name}
     preparingLabel={voice.preparingMessageId===backendMessageId(currentLine.message_id)?'한서윤 음성 준비 중':undefined}/>
    <div className="final-line-body" aria-label="현재 대사" tabIndex={0}><p>{currentLine.content}</p></div>
   </article>)}
   <div className="final-ending-actions">
    <p>마지막 대사와 기록은 계속 확인할 수 있습니다.</p>
    <button type="button" className="secondary-button" onClick={leave}>처음으로</button>
   </div>
   {dialogueStatus}
  </section>}
  {editing&&<ProfileForm key={view.state.session_id} value={view.final.profile??blank} busy={busy}
   blocked={pendingProfile||profileStorageError||photoBusy} recovery={profileRecovery} onCancel={()=>setEditing(false)}
   photo={<PlayerReferencePhoto sessionId={view.state.session_id} onBusy={setPhotoBusy} disabled={busy}/>}
   voiceAction={!accountVoiceScope&&<button type="button" className="secondary-button final-voice-open" onClick={()=>setRecordingOpen(true)}>내 목소리 녹음하기</button>}
   onSave={p=>void run(()=>saveProfile(false,p))}/>}
  {log&&<LogDialog store={api} sessionId={view.state.session_id} characterName={view.final.character_name}
   opening={view.final.opening_reply}
   timeline={view.timeline?{stateVersion:view.state.state_version,initialPage:view.timeline,
    loadPage:before=>api.timeline(view.state.session_id,before)}:undefined}
   onClose={()=>setLog(false)}/>}
 </main>}
 {voiceOpen&&<VoiceSettings preferences={preferences} controller={controller} onClose={()=>setVoiceOpen(false)}/>}
 {quickVoice}
 {!accountVoiceScope&&recordingOpen&&view&&<FinalVoiceRecording key={sessionId} api={api} sessionId={sessionId} samples={samples} active={clone}
  onUse={selectVoice} onClose={()=>setRecordingOpen(false)}/>}
 {!view&&notice&&<p className="notice" role="alert">{notice}</p>}{api.saveNotice&&<p role="alert">{api.saveNotice}</p>}<footer>{accountSave?'진행 상황은 내 계정에 저장됩니다.':'진행 상황은 이 탭에 저장됩니다.'}</footer></div>;
}
