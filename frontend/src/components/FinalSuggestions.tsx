import {useEffect,useRef,useState} from 'react';
import type {FinalBackendApi} from '../services/game/finalBackend';

/** On-demand, non-submitting draft helper. Server owns auth/cache/budget. */
export function FinalSuggestions({api,sessionId,version,disabled,onChoose}:{
 api:FinalBackendApi;sessionId:string;version:number;disabled:boolean;onChoose:(text:string)=>void;
}) {
 const [open,setOpen]=useState(false),[lines,setLines]=useState<string[]>([]),[loading,setLoading]=useState(false),[error,setError]=useState('');
 const [availability,setAvailability]=useState<{api:FinalBackendApi;sessionId:string;available:boolean}|null>(null);
 useEffect(()=>{
  let current=true;
  setAvailability(null);
  void api.suggestionAvailability(sessionId).then(
   available=>{if(current)setAvailability({api,sessionId,available});},
   ()=>{if(current)setAvailability({api,sessionId,available:false});},
  );
  return ()=>{current=false;};
 },[api,sessionId]);
 const available=availability!==null&&availability.api===api&&availability.sessionId===sessionId&&availability.available;
 const generation=useRef(0),pending=useRef<{id:string;refresh:boolean}|null>(null),busy=useRef(false),button=useRef<HTMLButtonElement>(null);
 useEffect(()=>{generation.current++;pending.current=null;busy.current=false;setLoading(false);setOpen(false);setLines([]);setError('');},[api,sessionId,version,disabled]);
 useEffect(()=>()=>{generation.current++;},[]);
 async function load(refresh=false) {
  if(!available||disabled||busy.current)return;
  busy.current=true;setLoading(true);setError('');const tag=generation.current;
  const request=pending.current??{id:crypto.randomUUID(),refresh};pending.current=request;
  try {
   const next=await api.suggestions(sessionId,version,request.id,request.refresh);
   if(tag!==generation.current)return;
   setLines(next);pending.current=null;
  } catch {if(tag===generation.current)setError('추천을불러오지 못했습니다. 같은 요청을 다시 확인하거나 직접 입력해 주세요.');}
  finally {if(tag===generation.current){busy.current=false;setLoading(false);}}
 }
 if(!available)return null;
 return <div className="final-suggestions" onKeyDown={event=>{if(event.key==='Escape'){setOpen(false);button.current?.focus();}}}>
  <button ref={button} type="button" title="추천대사" aria-label="추천대사" aria-expanded={open} aria-controls="final-suggestion-panel" disabled={disabled}
   onClick={()=>{if(!open&&!lines.length)void load();setOpen(!open);}}>+</button>
  {open&&<section id="final-suggestion-panel" aria-label="추천 대사 패널" className="final-suggestion-panel">
   <p>추천대사 · 요청 시 AI API를 사용합니다. 선택한 문구는 수정 후 직접 보내세요.</p>
   <button type="button" aria-label="추천 대사 새로고침" disabled={loading||disabled} onClick={()=>void load(true)}>새로고침</button>
   <button type="button" aria-label="추천 대사 닫기" onClick={()=>{setOpen(false);button.current?.focus();}}>닫기</button>
   {loading&&<p role="status">추천을 준비하고 있어요…</p>}
   {error&&<p role="alert">{error}</p>}
   {error&&<button type="button" disabled={loading||disabled} onClick={()=>void load()}>동일 추천 요청 다시 확인</button>}
   <ul>{lines.map(line=><li key={line}><button type="button" disabled={loading||disabled} onClick={()=>{onChoose(line);setOpen(false);button.current?.focus();}}>{line}</button></li>)}</ul>
  </section>}
 </div>;
}
