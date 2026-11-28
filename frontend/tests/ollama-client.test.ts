import { describe, expect, it, vi } from 'vitest';
import { OllamaGameApi } from '../src/services/game/ollama';

type Reply = { status: string; request_id: string; session_id: string; content?: string; model?: string; code?: string; retryable?: boolean };
function wire(result: Reply, status=200) { return new Response(JSON.stringify(result), { status }); }
const request = { request_id: 'req_ai', expected_state_version: 0, message: '나는 준혁이야. 기억해줘.' };

describe('real-text development adapter', () => {
  it('polls a server job, commits its text, and sends prior conversation in the next turn', async () => {
    const bodies: Record<string, unknown>[] = []; let latest: Reply;
    const fetcher = vi.fn<typeof fetch>().mockImplementation(async (_url, options) => {
      if (options?.method === 'POST') {
        const body = JSON.parse(String(options.body)); bodies.push(body);
        latest = { status: 'SUCCEEDED', request_id: body.request_id, session_id: body.session_id, content: '반가워, 준혁아. 같이 걸을까?', model: 'gemma4:26b' };
        return wire({ ...latest, status: 'PENDING' }, 202);
      }
      return wire(latest);
    });
    const api = new OllamaGameApi(fetcher, 0); const session = await api.createSession('scenario_demo','create_ai');
    const result = await api.sendTurn(session.session_id, request);
    expect(result.status).toBe('SUCCEEDED');
    if (result.status === 'SUCCEEDED') expect(result.result.messages[1].content).toBe('반가워, 준혁아. 같이 걸을까?');
    expect(await api.sendTurn(session.session_id, request)).toEqual(result);
    expect(bodies).toHaveLength(1);
    await api.sendTurn(session.session_id, { ...request, request_id: 'req_next', expected_state_version: 1, message: '내 이름이 뭐였지?' });
    const history = bodies[1].messages as { role: string; content: string }[];
    expect(history.some(item => item.role === 'user' && item.content === request.message)).toBe(true);
    expect(history.some(item => item.role === 'assistant' && item.content.includes('반가워, 준혁아'))).toBe(true);
    expect(bodies[0]).not.toHaveProperty('model');
  });
  it('keeps the turn uncommitted on provider failure instead of falling back to mock', async () => {
    const fetcher = vi.fn<typeof fetch>().mockImplementation(async (_url, options) => {
      const body=JSON.parse(String(options?.body));
      return wire({ status: 'FAILED', request_id: body.request_id, session_id: body.session_id, code:'OLLAMA_UNAVAILABLE', retryable:true },202);
    });
    const api=new OllamaGameApi(fetcher,0); const session=await api.createSession('scenario_demo','create_ai');
    expect(await api.sendTurn(session.session_id,request)).toMatchObject({status:'FAILED',code:'OLLAMA_UNAVAILABLE'});
    expect((await api.resumeSession(session.session_id)).state_version).toBe(0);
    expect((await api.listMessages(session.session_id)).messages).toHaveLength(1);
  });
  it('reports a rejected full queue as a known failure without committing a turn', async () => {
    const fetcher=vi.fn<typeof fetch>().mockResolvedValue(new Response(JSON.stringify({code:'LOCAL_AI_QUEUE_FULL'}),{status:429}));
    const api=new OllamaGameApi(fetcher,0);const session=await api.createSession('scenario_demo','create_ai');
    expect(await api.sendTurn(session.session_id,request)).toMatchObject({status:'FAILED',code:'LOCAL_AI_QUEUE_FULL'});
    expect((await api.resumeSession(session.session_id)).state_version).toBe(0);
  });
  it('recovers a lost submission response by GET without another POST or another generated turn', async () => {
    let accepted: Reply;
    const fetcher=vi.fn<typeof fetch>().mockImplementation(async (_url,options) => {
      if(options?.method==='POST') {
        const body=JSON.parse(String(options.body));
        accepted={status:'SUCCEEDED',request_id:body.request_id,session_id:body.session_id,content:'유실 뒤 복구한 실제 대사',model:'gemma4:26b'};
        throw new TypeError('lost response');
      }
      return wire(accepted);
    });
    const api=new OllamaGameApi(fetcher,0); const session=await api.createSession('scenario_demo','create_ai');
    await expect(api.sendTurn(session.session_id,request)).rejects.toMatchObject({code:'NETWORK_UNCONFIRMED'});
    expect((await api.resumeSession(session.session_id)).state_version).toBe(0);
    const result=await api.requestStatus(session.session_id,request.request_id);
    expect(result.status).toBe('SUCCEEDED');
    expect(fetcher.mock.calls.filter(([,options])=>options?.method==='POST')).toHaveLength(1);
    expect((await api.listMessages(session.session_id)).messages).toHaveLength(3);
  });
  it('rejects a mismatched job result before it can enter the displayed dialogue', async () => {
    const fetcher=vi.fn<typeof fetch>().mockImplementation(async (_url,options) => {
      const body=JSON.parse(String(options?.body));
      return wire({status:'SUCCEEDED',request_id:body.request_id,session_id:'different_session',content:'wrong',model:'gemma4:26b'},202);
    });
    const api=new OllamaGameApi(fetcher,0); const session=await api.createSession('scenario_demo','create_ai');
    await expect(api.sendTurn(session.session_id,request)).rejects.toMatchObject({code:'CONTRACT_MISMATCH'});
    expect((await api.resumeSession(session.session_id)).state_version).toBe(0);
  });
});
