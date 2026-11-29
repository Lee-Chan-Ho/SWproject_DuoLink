import { useEffect, useId, useRef, useState } from 'react';
import { AssetApprovalTabs, type ApprovalGroup } from '../components/AssetApprovalTabs';
import { MockMediaApi, type MediaAudit, type MediaDetail, type MediaItem } from '../services/mockMedia';
import './assets.css';

export const qualityLabels: Record<string, string> = { ACCEPTED: '품질 승인', REVIEW_PENDING: '검토 대기', REJECTED: '거절' };
const syncLabels = { LOCAL: '로컬 저장', SYNCED: '동기화 완료', UPLOADING: '업로드 중', FAILED: '동기화 실패' };
const lifeLabels = { ACTIVE: '사용 가능', BLOCKED: '사용 차단', DELETE_PENDING: '삭제 대기' };

export function AssetsPage({ api, administrator = false, onChanged }: { api: MockMediaApi; administrator?: boolean; onChanged?: () => void }) {
  const [approval,setApproval] = useState<ApprovalGroup>('UNAPPROVED');
  const approvalPanel=useId();
  const [items, setItems] = useState<MediaItem[]>([]), [selected, setSelected] = useState<MediaDetail | null>(null);
  const [query, setQuery] = useState(''), [purpose, setPurpose] = useState(''), [quality, setQuality] = useState(''), [lifecycle, setLifecycle] = useState('');
  const [error, setError] = useState(''), [notice, setNotice] = useState(''), [reason, setReason] = useState('');
  const [events, setEvents] = useState<MediaAudit[]>([]);
  const heading = useRef<HTMLHeadingElement>(null);
  function refresh() {
    try { setItems(administrator ? api.listAdmin({ query, purpose, quality:approval==='ACCEPTED' ? 'ACCEPTED' : quality || 'UNAPPROVED', lifecycle }) : api.listAssets({ query, purpose, quality })); setSelected(null); setError(''); if (administrator) setEvents(api.events()); }
    catch { setItems([]); setSelected(null); setError('자산을 불러오지 못했습니다. 로그인 상태와 접근 권한을 확인해 주세요.'); }
  }
  useEffect(refresh, [api, administrator, query, purpose, quality, lifecycle,approval]);
  useEffect(() => { if (selected) heading.current?.focus(); }, [selected?.asset_id]);
  function select(id: string) {
    try { setSelected(administrator ? api.adminDetail(id) : api.detail(id)); setReason(''); setNotice(''); setError(''); if (administrator) setEvents(api.events()); }
    catch { setSelected(null); setError('자산 상태가 바뀌었거나 접근할 수 없습니다. 목록을 새로고침해 주세요.'); }
  }
  function download() {
    if (!selected) return;
    try {
      const url = administrator ? api.adminDownload(selected.asset_id, selected.version) : api.download(selected.asset_id, selected.version);
      const link = document.createElement('a'); link.href = url; link.download = selected.asset_id + (url.endsWith('.svg') ? '.svg' : '.png'); link.click();
      if (administrator) setEvents(api.events());
    } catch { setSelected(null); setError('자산 권한이나 버전이 변경돼 원본을 열 수 없습니다. 새로고침해 주세요.'); }
  }
  function change(action: 'REVOKE_SHARE' | 'BLOCK') {
    if (!selected) return;
    try { api.adminChange(selected.asset_id, selected.version, action, reason); refresh(); onChanged?.(); setNotice(action === 'BLOCK' ? '샘플 자산의 사용을 차단했습니다.' : '샘플 자산의 공유를 철회했습니다. 소유자만 접근할 수 있습니다.'); }
    catch { setSelected(null); setError('권한·버전·사유를 확인하고 새로고침해 주세요.'); }
  }
  return <section className="media-workspace" aria-label={administrator ? '관리자 자산 검색' : '내 자산'}>
    <div className="media-title"><div><p className="portal-kicker">DUOLINK ASSET LIBRARY</p><h1>{administrator ? '자산 검색·공유 관리' : '내 자산'}</h1><p>목 데이터 미리보기 · 샘플 상태는 새로고침하면 초기화됩니다.</p></div><button onClick={refresh}>목록 새로고침</button></div>
    {error && <p role="alert">{error}</p>}{notice && <p role="status">{notice}</p>}
    {administrator && <AssetApprovalTabs value={approval} onChange={value=>{setApproval(value);setQuality('');}} controls={approvalPanel} />}
    <div className="media-filters"><label>장면·자산 검색<input value={query} onChange={event => setQuery(event.target.value)} placeholder="제목, 장면, 자산 ID" /></label>
      <label>자산 유형<select value={purpose} onChange={event => setPurpose(event.target.value)}><option value="">전체 유형</option><option value="BACKGROUND">배경</option><option value="CHARACTER">캐릭터</option></select></label>
      {(!administrator || approval==='UNAPPROVED') && <label>품질 상태<select value={quality} onChange={event => setQuality(event.target.value)}><option value="">{administrator ? '전체 미승인' : '전체 품질'}</option>{Object.entries(qualityLabels).filter(([value])=>!administrator || value!=='ACCEPTED').map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></label>}
      {administrator && <label>사용 상태<select value={lifecycle} onChange={event => setLifecycle(event.target.value)}><option value="">전체 상태</option>{Object.entries(lifeLabels).map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></label>}</div>
    <div className="media-columns" id={administrator ? approvalPanel : undefined} role={administrator ? 'tabpanel' : undefined} aria-labelledby={administrator ? approvalPanel+'-'+approval : undefined}><div className="media-list" aria-label="자산 목록"><p>{items.length}개 자산</p>{items.length === 0 && <p>조건에 맞는 자산이 없습니다.</p>}
      {items.map(item => <button key={item.asset_id} aria-pressed={selected?.asset_id === item.asset_id} onClick={() => select(item.asset_id)}><strong>{item.title}</strong><span>{item.scene} · {item.purpose === 'BACKGROUND' ? '배경' : '캐릭터'}</span><span>{item.own ? '내 자산' : item.visibility === 'PUBLIC' ? '공유 자산' : '개인 자산'} · {qualityLabels[item.quality_status]} · {syncLabels[item.sync]}</span><small>{lifeLabels[item.lifecycle]} · {item.asset_id} · v{item.version}</small></button>)}
    </div><div className="media-detail" aria-label="자산 상세">{selected ? <>
      <h2 ref={heading} tabIndex={-1}>{selected.title}</h2><p>{selected.width} × {selected.height} · {selected.visibility === 'PUBLIC' ? '공유 자산' : '개인 자산'} · {lifeLabels[selected.lifecycle]}</p>
      {selected.content ? <img src={selected.content} alt={selected.title + ' 미리보기'} /> : <p>검토 중이거나 사용이 제한된 이미지입니다.</p>}
      <dl><dt>품질</dt><dd>{qualityLabels[selected.quality_status]}</dd><dt>저장 상태</dt><dd>{syncLabels[selected.sync]}</dd><dt>장면</dt><dd>{selected.scene}</dd></dl>
      {selected.sync === 'FAILED' && <p className="media-hint">동기화 실패 예시입니다. 실제 업로드 재시도는 저장소 연동 후 제공됩니다.</p>}
      {selected.generation ? <div className="media-provenance"><h3>생성 근거</h3><p>{selected.generation.workflow}</p><p>{selected.generation.prompt}</p></div> : <p>다른 소유자의 공유 자산은 공개 정보만 제공됩니다.</p>}
      <button disabled={!selected.content} onClick={download}>샘플 원본 다운로드</button>
      {administrator && selected.lifecycle === 'ACTIVE' && <div className="media-admin-actions"><label>관리 사유<textarea maxLength={500} value={reason} onChange={event => setReason(event.target.value)} /></label><div>
        <button disabled={!reason.trim() || selected.visibility !== 'PUBLIC' || !selected.shareApproved} onClick={() => change('REVOKE_SHARE')}>샘플 공유 철회</button>
        <button disabled={!reason.trim()} onClick={() => change('BLOCK')}>샘플 사용 차단</button></div></div>}
    </> : <p>목록에서 자산을 선택하면 상세 정보를 확인할 수 있습니다.</p>}</div></div>
    {administrator && <section className="media-audit"><h2>관리 접근·변경 이력</h2><p>현재 탭의 목 데이터 기록입니다.</p>{events.length ? <ol>{events.map(event => <li key={event.id}><time>{new Date(event.at).toLocaleTimeString('ko-KR')}</time> · {event.actor} · {event.action} · {event.assetId}</li>)}</ol> : <p>아직 기록이 없습니다.</p>}</section>}
  </section>;
}
