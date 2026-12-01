import { useEffect, useRef, useState } from 'react';
import { loadAudit, type FirebaseAudit } from '../services/firebaseMedia';
import { firebaseMessage } from '../services/firebaseAuth';
import type { MockMediaApi } from '../services/mockMedia';
import './assets.css';

export function AdminAuditPage({ mockApi }: { mockApi?: MockMediaApi }) {
  const [audit, setAudit] = useState<FirebaseAudit | null>(null), [busy, setBusy] = useState(true), [error, setError] = useState('');
  const sequence = useRef(0), request = useRef<AbortController | null>(null);
  async function refresh(after = 0) {
    request.current?.abort(); const controller = new AbortController(); request.current = controller;
    const generation = ++sequence.current; setBusy(true); setError('');
    try {
      let page: FirebaseAudit;
      if (mockApi) {
        const rows = mockApi.events().filter(event => event.action === '원본 조회' && event.id > after).sort((a,b) => a.id-b.id);
        page = { events: rows.slice(0,30).map(event => ({ access_id:event.id, actor_id:event.actor, asset_id:event.assetId,
          asset_version:0, created_at:Date.parse(event.at)/1000 })), next_after:rows.length>30 ? rows[29].id : null };
      } else page = await loadAudit(after, controller.signal);
      if (generation === sequence.current) setAudit(current => after && current ? { ...page, events:[...current.events,...page.events] } : page);
    } catch (failure) {
      if (generation === sequence.current) { if (!after) setAudit(null); setError(firebaseMessage((failure as {code?:string}).code ?? 'CONNECTION_UNKNOWN')); }
    } finally { if (generation === sequence.current) setBusy(false); }
  }
  useEffect(() => { void refresh(); return () => { sequence.current++; request.current?.abort(); }; }, [mockApi]);
  return <section className="media-workspace" aria-label="관리자 원본 접근 이력">
    <div className="media-title"><div><h1>관리자 원본 접근 이력</h1><p>{mockApi ? '현재 목 환경의 원본 조회 기록입니다. 자산 버전은 제공하지 않습니다.' : '관리자가 원본 이미지를 조회한 기록을 확인합니다.'}</p></div>
      <button disabled={busy} onClick={() => void refresh()}>이력 새로고침</button></div>
    {error && <p role="alert">{error}</p>}
    <div className="audit-table-wrap" aria-busy={busy}>
      {audit?.events.length ? <table className="audit-table"><thead><tr><th scope="col">접근 시각</th><th scope="col">관리자</th><th scope="col">자산</th><th scope="col">자산 버전</th></tr></thead>
        <tbody>{audit.events.map(event => <tr key={event.access_id}><td><time dateTime={new Date(event.created_at*1000).toISOString()}>{new Date(event.created_at*1000).toLocaleString('ko-KR')}</time></td>
          <td>{event.actor_id}</td><td>{event.asset_id}</td><td>{mockApi ? '—' : 'v'+event.asset_version}</td></tr>)}</tbody></table>
        : !busy && !error ? <p>기록이 없습니다.</p> : null}
      {busy && <p role="status">접근 이력을 불러오고 있습니다.</p>}
    </div>
    {audit?.next_after != null && <button disabled={busy} onClick={() => void refresh(audit.next_after!)}>이력 더 보기</button>}
  </section>;
}
