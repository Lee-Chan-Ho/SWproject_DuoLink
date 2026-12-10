import { describe, expect, it, vi } from 'vitest';
import { BrowserSessionArchive } from '../src/services/game/sessionArchive';
import { MockGameApi } from '../src/services/game/mock';
import { OllamaGameApi } from '../src/services/game/ollama';
import { GameStore } from '../src/state/gameStore';
import { GameApiError } from '../src/services/game/api';

class MemoryStorage implements Storage {
  data = new Map<string,string>();
  get length() { return this.data.size; }
  clear() { this.data.clear(); }
  key(index:number) { return [...this.data.keys()][index] ?? null; }
  getItem(key:string) { return this.data.get(key) ?? null; }
  removeItem(key:string) { this.data.delete(key); }
  setItem(key:string,value:string) { this.data.set(key,value); }
}

describe('saved session restoration', () => {
  it('restores the exact last scene and conversation after recreating the API/store', async () => {
    const storage=new MemoryStorage();const archive=new BrowserSessionArchive('mock',storage);
    const api=new MockGameApi(0,undefined,'mock',archive);const store=new GameStore(api);
    expect(store.getSnapshot().resumeState).toBe('none');await store.start();store.setDraft('저장되는 대사');await store.submit();
    const saved=store.getSnapshot().snapshot!;
    const restoredApi=new MockGameApi(0,undefined,'mock',archive);const restored=new GameStore(restoredApi);
    expect(restored.getSnapshot().resumeState).toBe('available');await restored.resume();
    expect(restored.getSnapshot().snapshot).toEqual(saved);
    expect((await restoredApi.listMessages(saved.session_id)).messages).toHaveLength(3);
    const duplicate=await restoredApi.sendTurn(saved.session_id,{request_id:saved.request_id,expected_state_version:0,message:'저장되는 대사'});
    expect(duplicate.status).toBe('SUCCEEDED');expect((await restoredApi.listMessages(saved.session_id)).messages).toHaveLength(3);
  });
  it('keeps the selected newer session when an older pending turn finishes late', async () => {
    const storage=new MemoryStorage();const archive=new BrowserSessionArchive('mock',storage);
    let done!: (text:string)=>void;
    const api=new MockGameApi(0,()=>new Promise(resolve=>{done=resolve;}),'mock',archive);
    const store=new GameStore(api);await store.start();store.setDraft('이전 세션');const pending=store.submit();
    await vi.waitFor(()=>expect(done).toBeTypeOf('function'));
    store.reset();await store.start();const current=store.getSnapshot().snapshot!;
    done('늦게 완료');await pending;
    expect(archive.lastSessionId()).toBe(current.session_id);expect(store.getSnapshot().snapshot).toEqual(current);
  });
  it('reports a corrupt save without replacing it with an automatic new game', async () => {
    const storage=new MemoryStorage();storage.setItem('duolink.dev-conversation.v1.mock','{"version":99}');
    const api=new MockGameApi(0,undefined,'mock',new BrowserSessionArchive('mock',storage));const create=vi.spyOn(api,'createSession');
    const store=new GameStore(api);expect(store.getSnapshot().resumeState).toBe('error');await store.resume();
    expect(store.getSnapshot().snapshot).toBeNull();expect(create).not.toHaveBeenCalled();
    await store.start();expect(store.getSnapshot().snapshot).not.toBeNull();expect(store.getSnapshot().resumeState).toBe('available');
  });
  it('reports quota failure while retaining the playable confirmed state', async () => {
    const storage=new MemoryStorage();vi.spyOn(storage,'setItem').mockImplementation(()=>{throw new Error('quota');});
    const api=new MockGameApi(0,undefined,'mock',new BrowserSessionArchive('mock',storage));const store=new GameStore(api);
    await store.start();store.setDraft('진행 유지');await store.submit();
    expect(store.getSnapshot().snapshot?.state_version).toBe(1);expect(store.getSnapshot().saveNotice).toContain('저장하지 못');
  });
  it('distinguishes access denial and allows resume retry without starting a different session', async () => {
    const api=new MockGameApi();const saved=await api.createSession('scenario_demo','create_a');api.selectSession(saved.session_id);
    vi.spyOn(api,'resumeSession').mockRejectedValueOnce(new GameApiError('UNAUTHORIZED','',false,401));
    const create=vi.spyOn(api,'createSession');const store=new GameStore(api);await store.resume();
    expect(store.getSnapshot().notice).toContain('접근 권한');expect(store.getSnapshot().snapshot).toBeNull();
    await store.resume();expect(store.getSnapshot().snapshot?.session_id).toBe(saved.session_id);expect(create).not.toHaveBeenCalled();
  });
  it('paginates older messages in stable order without mutating the current snapshot', async () => {
    const api=new MockGameApi();const session=await api.createSession('scenario_demo','create_a');
    for(let i=0;i<20;i++)await api.sendTurn(session.session_id,{request_id:'request_'+i,expected_state_version:i,message:'대사 '+i});
    const before=await api.resumeSession(session.session_id);const first=await api.listMessages(session.session_id);
    const older=await api.listMessages(session.session_id,first.next_before!);
    expect(first.messages).toHaveLength(30);expect(older.messages).toHaveLength(11);expect(older.next_before).toBeNull();
    expect(new Set([...older.messages,...first.messages].map(m=>m.message_id)).size).toBe(41);
    expect(await api.resumeSession(session.session_id)).toEqual(before);
  });
  it('restores an unresolved Ollama input and reuses the saved nonce to recover by GET only', async () => {
    const storage=new MemoryStorage();const archive=new BrowserSessionArchive('ollama',storage);
    let accepted:Record<string,unknown>;let nonce:string|undefined;
    const fetcher=vi.fn<typeof fetch>().mockImplementation(async (_url,options)=>{
      const headers=options!.headers as Record<string,string>;
      if(options?.method==='POST') {
        const body=JSON.parse(String(options.body));nonce=headers['X-Duolink-Test-Client'];
        accepted={status:'SUCCEEDED',session_id:body.session_id,request_id:body.request_id,content:'복원된 실제 응답',model:'gemma4:26b'};
        throw new TypeError('lost response');
      }
      expect(headers['X-Duolink-Test-Client']).toBe(nonce);
      return new Response(JSON.stringify(accepted));
    });
    const first=new GameStore(new OllamaGameApi(fetcher,0,archive));await first.start();first.setDraft('전송 중 새로고침');await first.submit();
    const pendingId=first.getSnapshot().pending!.request.request_id;
    const restoredApi=new OllamaGameApi(fetcher,0,archive);const restored=new GameStore(restoredApi);await restored.resume();
    expect(restored.getSnapshot().draft).toBe('전송 중 새로고침');expect(restored.getSnapshot().pending?.request.request_id).toBe(pendingId);
    await restored.checkResult();expect(restored.getSnapshot().snapshot?.state_version).toBe(1);expect(restored.getSnapshot().draft).toBe('');
    expect(fetcher.mock.calls.filter(([,o])=>o?.method==='POST')).toHaveLength(1);
    expect(archive.read()?.pending).toBeNull();
  });
});
