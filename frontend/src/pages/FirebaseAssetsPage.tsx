import { useEffect, useRef, useState, type FormEvent } from 'react';
import { firebaseMessage } from '../services/firebaseAuth';
import { emptyFilter, loadCatalog, loadAudit, loadAssetImage, type CatalogFilter, type FirebaseAsset, type FirebaseAudit } from '../services/firebaseMedia';
import './assets.css';

const qualityLabels: Record<string, string> = { ACCEPTED: '품질 승인', REVIEW_PENDING: '검토 대기', REJECTED: '거절' };
const purposes: Record<string, string> = { BACKGROUND: '배경', CHARACTER: '캐릭터', CHARACTER_VARIANT: '캐릭터 변형', EVENT: '이벤트 CG', POSTPROCESS: '후처리' };
const states: Record<string, string> = { ACTIVE: '사용 가능', BLOCKED: '사용 차단', DELETED: '삭제됨', DELETE_PENDING: '삭제 대기' };
function message(error: unknown) { return firebaseMessage((error as { code?: string })?.code ?? 'CONNECTION_UNKNOWN'); }

export function FirebaseAssetsPage({ administrator = false }: { administrator?: boolean }) {
  const [items, setItems] = useState<FirebaseAsset[]>([]), [selected, setSelected] = useState<FirebaseAsset | null>(null);
  const [filter, setFilter] = useState<CatalogFilter>(emptyFilter), [draft, setDraft] = useState<CatalogFilter>(emptyFilter);
  const [cursors, setCursors] = useState(['']), [next, setNext] = useState<string | null>(null), [revision, setRevision] = useState(0);
  const [loading, setLoading] = useState(true), [imageBusy, setImageBusy] = useState(false), [image, setImage] = useState(''), [error, setError] = useState('');
  const [audit, setAudit] = useState<FirebaseAudit | null>(null), [auditError, setAuditError] = useState(''), [auditBusy, setAuditBusy] = useState(false);
  const listSequence = useRef(0), imageSequence = useRef(0), auditSequence = useRef(0), heading = useRef<HTMLHeadingElement>(null);
  const imageAbort = useRef<AbortController | null>(null), auditAbort = useRef<AbortController | null>(null);
  const cursor = cursors[cursors.length - 1];
  useEffect(() => {
    const generation = ++listSequence.current;
    const controller = new AbortController();
    imageAbort.current?.abort();
    imageSequence.current++; setSelected(null); setImage(''); setImageBusy(false); setItems([]); setNext(null); setError(''); setLoading(true);
    loadCatalog(administrator, cursor, filter, controller.signal).then(page => { if (generation === listSequence.current) { setItems(page.assets); setNext(page.next_after); } })
      .catch(error => { if (generation === listSequence.current) setError(message(error)); })
      .finally(() => { if (generation === listSequence.current) setLoading(false); });
    return () => { listSequence.current++; imageSequence.current++; controller.abort(); imageAbort.current?.abort(); };
  }, [administrator, cursor, filter, revision]);
  useEffect(() => () => { if (image) URL.revokeObjectURL(image); }, [image]);
  useEffect(() => { if (selected) heading.current?.focus(); }, [selected]);
  async function refreshAudit(after = 0) {
    auditAbort.current?.abort();
    const controller = new AbortController(); auditAbort.current = controller;
    const generation = ++auditSequence.current; setAuditBusy(true); setAuditError('');
    try { const page = await loadAudit(after, controller.signal); if (generation === auditSequence.current) setAudit(current => after && current ? { ...page, events: [...current.events, ...page.events] } : page); }
    catch (error) { if (generation === auditSequence.current) { setAudit(null); setAuditError(message(error)); } }
    finally { if (generation === auditSequence.current) setAuditBusy(false); }
  }
  useEffect(() => { if (administrator) void refreshAudit(); return () => { auditSequence.current++; auditAbort.current?.abort(); }; }, [administrator]);
  function select(item: FirebaseAsset) { imageSequence.current++; imageAbort.current?.abort(); setImage(''); setImageBusy(false); setSelected(item); setError(''); }
  const available = selected && (administrator ? selected.lifecycle === 'ACTIVE' && selected.owner_status === 'ACTIVE' : Boolean(selected.content_path) && (!selected.owner || selected.owner.quality_status === 'ACCEPTED' && ['OWNER', 'PUBLIC'].includes(selected.owner.reuse_scope)));
  async function original(download: boolean) {
    if (!selected) return;
    const generation = ++imageSequence.current, id = selected.asset_id;
    imageAbort.current?.abort();
    const controller = new AbortController(); imageAbort.current = controller;
    setImage(''); setError(''); setImageBusy(true);
    try {
      const url = await loadAssetImage(administrator, id, controller.signal);
      if (generation !== imageSequence.current) { URL.revokeObjectURL(url); return; }
      setImage(url);
      if (download) { const link = document.createElement('a'); link.href = url; link.download = id + '.png'; link.click(); }
    } catch (error) { if (generation === imageSequence.current) setError(message(error)); }
    finally { if (generation === imageSequence.current) { setImageBusy(false); if (administrator) void refreshAudit(); } }
  }
  function search(event: FormEvent) { event.preventDefault(); setCursors(['']); setFilter({ ...draft }); }
  return <section className="media-workspace" aria-label={administrator ? '관리자 자산 조회' : '내 자산'}>
    <div className="media-title"><div><h1>{administrator ? '관리자 자산 조회' : '내 자산'}</h1><p>서버에서 접근 권한을 확인합니다. 이미지 파일은 로컬 서버에 보관됩니다.</p></div><button disabled={loading} onClick={() => setRevision(value => value + 1)}>목록 새로고침</button></div>
    {error && <p role="alert">{error}</p>}
    {administrator && <form className="media-filters" onSubmit={search}>
      <label>장면·자산 검색<input maxLength={200} value={draft.query} onChange={event => setDraft({ ...draft, query: event.target.value })} placeholder="자산 ID, 장면 ID, 스타일" /></label>
      <label>자산 유형<select value={draft.purpose} onChange={event => setDraft({ ...draft, purpose: event.target.value })}><option value="">전체 유형</option>{Object.entries(purposes).map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></label>
      <label>품질 상태<select value={draft.quality} onChange={event => setDraft({ ...draft, quality: event.target.value })}><option value="">전체 품질</option>{Object.entries(qualityLabels).map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></label>
      <label>사용 상태<select value={draft.lifecycle} onChange={event => setDraft({ ...draft, lifecycle: event.target.value })}><option value="">전체 상태</option>{Object.entries(states).map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></label>
      <button type="submit" disabled={loading}>검색</button></form>}
    <div className="media-columns"><div className="media-list" aria-label="자산 목록" aria-busy={loading}>
      {loading ? <p role="status">자산을 불러오고 있습니다.</p> : !items.length && !error ? <p>조건에 맞는 자산이 없습니다.</p> : null}
      {items.map(item => <button key={item.asset_id} aria-pressed={selected?.asset_id === item.asset_id} onClick={() => select(item)}><strong>{purposes[item.purpose] ?? item.purpose}</strong><small>{item.asset_id}</small><span>{item.width} × {item.height} · {qualityLabels[item.owner?.quality_status ?? item.quality_status ?? ''] ?? '공유 승인 자산'}</span><span>{item.owner ? '내 자산' : administrator ? states[item.lifecycle ?? ''] : '공유 자산'}</span></button>)}
      <p>{cursors.length}페이지</p><button disabled={loading || cursors.length < 2} onClick={() => setCursors(value => value.slice(0, -1))}>이전 페이지</button>{' '}<button disabled={loading || !next} onClick={() => next && setCursors(value => [...value, next])}>다음 페이지</button>
    </div><div className="media-detail" aria-label="자산 상세">{selected ? <>
      <h2 ref={heading} tabIndex={-1}>{selected.asset_id}</h2><dl><dt>스타일</dt><dd>{selected.style_id}</dd><dt>해상도</dt><dd>{selected.width} × {selected.height}</dd>
        <dt>품질</dt><dd>{qualityLabels[selected.owner?.quality_status ?? selected.quality_status ?? ''] ?? '공유 승인 자산'}</dd>
        {selected.owner && <><dt>소유·공유</dt><dd>{selected.owner.label} · {selected.owner.share_approved ? '공유 승인' : '공유 미승인'}</dd><dt>저장 상태</dt><dd>{selected.owner.sync_status === 'LOCAL' ? '로컬 저장' : selected.owner.sync_status}</dd><dt>버전</dt><dd>{selected.owner.asset_version}</dd></>}
        {administrator && <><dt>사용 상태</dt><dd>{states[selected.lifecycle ?? '']}</dd><dt>장면 ID</dt><dd>{selected.context_id ?? '없음'}</dd><dt>버전</dt><dd>{selected.version}</dd></>}
      </dl>
      {selected.owner?.generation && <div className="media-provenance"><h3>생성 근거</h3><p>{selected.owner.generation.workflow_id} · {selected.owner.generation.workflow_version}</p><dl>{Object.entries(selected.owner.generation.parameters).map(([key, value]) => <div key={key}><dt>{key}</dt><dd>{JSON.stringify(value)}</dd></div>)}</dl></div>}
      {!available && <p>현재 상태에서는 원본을 열 수 없습니다.</p>}
      <button disabled={!available || imageBusy} onClick={() => void original(false)}>원본 보기</button>{' '}<button disabled={!available || imageBusy} onClick={() => void original(true)}>PNG 다운로드</button>
      {imageBusy && <p role="status">원본 권한과 파일을 확인하고 있습니다.</p>}{image && <img src={image} alt={selected.asset_id + ' 원본'} />}
      {administrator && <p className="media-hint">관리자 원본 조회는 계정 UID와 함께 서버에 기록됩니다.</p>}
    </> : <p>목록에서 자산을 선택해 주세요.</p>}</div></div>
    {administrator && <section className="media-audit" aria-busy={auditBusy}><h2>관리자 원본 접근 이력</h2><button disabled={auditBusy} onClick={() => void refreshAudit()}>이력 새로고침</button>{auditError && <p role="alert">{auditError}</p>}
      {audit?.events.length ? <ol>{audit.events.map(event => <li key={event.access_id}>{new Date(event.created_at * 1000).toLocaleString('ko-KR')} · {event.actor_id} · {event.asset_id} · v{event.asset_version}</li>)}</ol> : !auditBusy && !auditError ? <p>기록이 없습니다.</p> : null}
      {audit?.next_after != null && <button disabled={auditBusy} onClick={() => void refreshAudit(audit.next_after!)}>이력 더 보기</button>}
    </section>}
  </section>;
}
