import { useEffect, useRef, useState } from 'react';
import { ReviewApi, ReviewError, type Decision, type Regeneration, type ReviewAsset, type ReviewClient } from '../services/review';
import './review.css';

const labels: Record<string, string> = { scene_fit: '장면 적합성', composition: '구도', style: '스타일', appearance: '기준 외형 일관성', anatomy: '신체 구조', alpha: '투명 경계·배경 제거' };
const qualityLabels: Record<string, string> = { REVIEW_PENDING: '검토 대기', ACCEPTED: '품질 승인 완료', REJECTED: '거절됨' };
type Operation = { kind: 'decision'; body: Decision } | { kind: 'regeneration'; body: Regeneration };
const defaultApi = new ReviewApi();
// StrictMode must not redeem a single-use grant twice.
let initialConnection: Promise<void> | undefined;
function connectDefault() {
  if (!initialConnection) {
    const grant = new URLSearchParams(window.location.hash.slice(1)).get('grant') ?? undefined;
    window.history.replaceState(null, '', window.location.pathname);
    initialConnection = defaultApi.connect(grant);
  }
  return initialConnection;
}

export function ReviewPage({ api = defaultApi, preview = false, firebaseSession = false, onBack }: { api?: ReviewClient; preview?: boolean; firebaseSession?: boolean; onBack?: () => void }) {
  const [connected, setConnected] = useState(false), [items, setItems] = useState<ReviewAsset[]>([]);
  const [selected, setSelected] = useState<ReviewAsset | null>(null), [checks, setChecks] = useState<Record<string, boolean>>({});
  const [reason, setReason] = useState(''), [ready, setReady] = useState(false), [previewError, setPreviewError] = useState(false);
  const [previewUrl, setPreviewUrl] = useState('');
  const [zoom, setZoom] = useState(100), [backdrop, setBackdrop] = useState('checker');
  const [busy, setBusy] = useState(false), [operation, setOperation] = useState<Operation | null>(null);
  const [error, setError] = useState(''), [notice, setNotice] = useState('');
  const [progress, setProgress] = useState('');
  const heading = useRef<HTMLHeadingElement>(null), actionLock = useRef(false);
  const feedback = useRef<HTMLDivElement>(null);
  const selectionGeneration = useRef(0);
  const readAbort = useRef<AbortController | null>(null);
  const required = selected?.purpose.startsWith('CHARACTER') ? Object.keys(labels) : ['scene_fit', 'composition', 'style'];
  async function refresh() { setItems(await api.list(readAbort.current?.signal)); }
  useEffect(() => {
    let active = true;
    const controller = new AbortController(); readAbort.current = controller;
    const connection = api === defaultApi ? connectDefault() : api.connect();
    connection.then(() => active ? api.list(controller.signal) : []).then(value => { if (active) { setItems(value); setConnected(true); } })
      .catch(() => { if (active) setError(firebaseSession ? '검토 권한을 확인하지 못했습니다. 로그인 상태와 담당자 권한을 확인해 주세요.' : '검토 세션에 연결할 수 없습니다. 로컬 검토 실행기로 새 세션을 열어주세요.'); });
    return () => { active = false; controller.abort(); };
  }, [api]);
  useEffect(() => { if (selected) heading.current?.focus(); }, [selected?.asset_id]);
  useEffect(() => () => { selectionGeneration.current++; }, []);
  useEffect(() => () => { if (previewUrl.startsWith('blob:')) URL.revokeObjectURL(previewUrl); }, [previewUrl]);
  useEffect(() => {
    if (!error && !notice) return;
    feedback.current?.focus({ preventScroll: true });
    feedback.current?.scrollIntoView?.({ block: 'nearest', behavior: 'auto' });
  }, [error, notice]);
  async function select(asset: ReviewAsset) {
    if (busy || operation) return;
    const generation = ++selectionGeneration.current; setBusy(true); setProgress('이미지 원본을 확인하고 있습니다…'); setNotice(''); setError('');
    try { const url = await api.content(asset, readAbort.current?.signal); if (generation !== selectionGeneration.current) { if (url.startsWith('blob:')) URL.revokeObjectURL(url); return; } setPreviewUrl(url); }
    catch { if (generation === selectionGeneration.current) { setSelected(null); setError('로그인 상태나 자산 권한이 변경됐습니다. 다시 연결해 주세요.'); } return; }
    finally { if (generation === selectionGeneration.current) { setBusy(false); setProgress(''); } }
    setSelected(asset); setChecks({}); setReason(''); setReady(false); setPreviewError(false); setZoom(100); setNotice(''); setError('');
  }
  async function perform(next: Operation) {
    if (actionLock.current) return;
    actionLock.current = true; setBusy(true); setOperation(next); setError(''); setNotice('');
    setProgress(next.kind === 'regeneration' ? '재생성 요청을 저장하고 있습니다…' : next.body.decision === 'APPROVE' ? '품질 승인 요청을 처리하고 있습니다…' : '거절 요청을 처리하고 있습니다…');
    try {
      if (next.kind === 'decision') {
        const result = await api.decide(next.body);
        setSelected(current => current ? { ...current, version: result.asset_version, quality_status: result.quality_status } : current);
        setNotice(result.quality_status === 'ACCEPTED'
          ? '품질 승인 완료 · 서버에 저장했습니다. 소유자 게임에서 장면에 맞으면 사용할 수 있습니다. 공개·공유 승인은 별도입니다.'
          : '거절 완료 · 서버에 저장했습니다. 게임은 사용 가능한 대체 이미지를 유지합니다.');
      } else {
        await api.regenerate(next.body);
        setNotice('재생성 요청을 저장했습니다. 새 문맥 커밋 연결 대기 중이며 GPU 생성은 시작되지 않았습니다.');
      }
      setOperation(null);
      setProgress('처리는 완료됐습니다. 검토 대기 목록을 갱신하고 있습니다…');
      try { await refresh(); } catch { setError('처리는 완료됐지만 목록을 갱신하지 못했습니다. 목록 새로고침을 눌러주세요.'); }
    } catch (failure) {
      if (failure instanceof ReviewError && failure.uncertain) {
        setError('처리 결과를 확인하지 못했습니다. 같은 요청 다시 확인으로 중복 없이 결과를 확인하세요.');
      } else {
        setOperation(null);
        setError(failure instanceof ReviewError && failure.code === 'ASSET_VERSION_CONFLICT'
          ? '다른 검토자가 자산을 변경했습니다. 목록을 새로고침하고 다시 선택하세요.' : '처리할 수 없습니다. 권한·자산 상태를 확인하고 목록을 새로고침하세요.');
        setReady(false);
      }
    } finally { setBusy(false); setProgress(''); actionLock.current = false; }
  }
  function decide(decision: Decision['decision']) {
    if (!selected || !reason.trim() || (decision === 'APPROVE' && (!ready || !required.every(key => checks[key])))) return;
    void perform({ kind: 'decision', body: { review_id: 'review_' + crypto.randomUUID(), asset_id: selected.asset_id,
      expected_asset_version: selected.version, action: 'QUALITY', decision, reason: reason.trim(), checks: { ...checks } } });
  }
  const locked = busy || !!operation;
  const missing = [!connected && '검토 권한 연결', !ready && '이미지 로딩 완료',
    ...required.filter(key => !checks[key]).map(key => labels[key]), !reason.trim() && '검토 사유 입력'].filter(Boolean);
  const approvalProcessing = busy && operation?.kind === 'decision' && operation.body.decision === 'APPROVE';
  const feedbackPanel = <div ref={feedback} tabIndex={-1} className={'review-feedback' + (error ? ' is-error' : notice ? ' is-complete' : '')}
    role={error ? 'alert' : progress || notice ? 'status' : undefined} aria-atomic="true">
    {notice && <p>{notice}</p>}{progress && <p>{progress}</p>}{error && <p>{error}</p>}
    {operation && !busy && <button type="button" onClick={() => void perform(operation)}>같은 요청 다시 확인</button>}
  </div>;
  return <main className="review-console">
    <header><div><p>DUOLINK · {preview ? 'PREVIEW WORKSPACE' : firebaseSession ? 'FIREBASE REVIEWER' : 'LOCAL OPERATOR'}</p><h1>이미지 품질 검토</h1></div>
      <button type="button" disabled={locked} onClick={onBack ?? (() => { if (window.history.length > 1) window.history.back(); else window.location.assign('/'); })}>뒤로가기</button></header>
    <p>{preview ? '목 데이터 미리보기 · 검토 결과는 이 페이지의 데모 데이터에만 반영됩니다.' : firebaseSession ? '담당자 품질 검토 · 승인된 이미지만 소유자의 게임에서 사용할 수 있습니다.' : '로컬 담당자 전용 · 생성 결과는 승인 전까지 게임에 적용되지 않습니다.'}</p>
    {!selected && feedbackPanel}
    <div className="review-layout"><aside aria-label="검토 대기 목록"><h2>대기 이미지 {items.length}</h2>
      <button disabled={!connected || locked} onClick={async () => { try { await refresh(); setSelected(null); setError(''); } catch { setError('목록을 불러오지 못했습니다. 다시 시도하세요.'); } }}>목록 새로고침</button>
      {connected && items.length === 0 && <p>검토 대기 이미지가 없습니다.</p>}
      {items.map(item => <button key={item.asset_id} disabled={locked} aria-pressed={selected?.asset_id === item.asset_id} onClick={() => select(item)}>
        <strong>{item.purpose}</strong><span>{item.width} × {item.height} · v{item.version}</span><small>{item.asset_id}</small></button>)}
    </aside><section aria-label="이미지 검토 상세">{selected ? <>
      <h2 ref={heading} tabIndex={-1}>선택 이미지 · {selected.purpose}</h2>
      <p>{selected.asset_id} · v{selected.version}</p><p className="review-quality" data-quality={selected.quality_status}>{qualityLabels[selected.quality_status] ?? selected.quality_status}</p>
      <div className="review-toolbar"><label>확대 <input aria-label="이미지 확대" type="range" min="50" max="200" step="25" value={zoom} onChange={event => setZoom(Number(event.target.value))} />{zoom}%</label>
        <label>투명도 확인 배경 <select value={backdrop} onChange={event => setBackdrop(event.target.value)}><option value="checker">체커보드</option><option value="light">밝은 배경</option><option value="dark">어두운 배경</option></select></label></div>
      <div className={'review-preview ' + backdrop} tabIndex={0} aria-label="이미지 미리보기 스크롤 영역">
        {!previewError && <img key={selected.asset_id} src={previewUrl} style={{ width: `${zoom}%` }} alt="검토 대상 생성 이미지" onLoad={() => setReady(true)} onError={() => { setReady(false); setPreviewError(true); }} />}
        {previewError && <p role="alert">이미지를 불러오지 못했습니다. 목록을 새로고침해 다시 선택하세요.</p>}</div>
      <form onSubmit={event => event.preventDefault()}><fieldset disabled={locked || !connected || selected.quality_status !== 'REVIEW_PENDING'}><legend>품질 확인 항목</legend>
        {required.map(key => <label key={key}><input type="checkbox" checked={!!checks[key]} onChange={event => setChecks(value => ({ ...value, [key]: event.target.checked }))} />{labels[key]}</label>)}
      </fieldset><label className="review-reason">검토·재생성 사유 (필수)<textarea maxLength={2000} value={reason} disabled={locked || !connected} onChange={event => setReason(event.target.value)} /></label>
      <div className="review-action-panel">
      {selected.quality_status === 'REVIEW_PENDING' && !locked && <p id="review-approval-hint" className="review-approval-hint">{missing.length ? '승인하려면 다음을 완료해 주세요: ' + missing.join(', ') : '승인 준비가 완료되었습니다.'}</p>}
      {selected.quality_status !== 'REVIEW_PENDING' && <p className="review-approval-hint">{qualityLabels[selected.quality_status] ?? selected.quality_status} · 이 버전의 검토는 완료됐습니다.</p>}
      <div className="review-actions" aria-busy={busy}><button type="button" className="review-approve" aria-describedby={selected.quality_status === 'REVIEW_PENDING' && !locked ? 'review-approval-hint' : undefined}
        disabled={locked || !connected || !ready || !reason.trim() || !required.every(key => checks[key]) || selected.quality_status !== 'REVIEW_PENDING'} onClick={() => decide('APPROVE')}>{selected.quality_status === 'ACCEPTED' ? '승인 완료' : approvalProcessing ? '승인 처리 중…' : '품질 승인'}</button>
        <button disabled={locked || !connected || !reason.trim() || selected.quality_status !== 'REVIEW_PENDING'} onClick={() => decide('REJECT')}>거절</button>
        <button disabled={locked || !connected || !reason.trim() || !['REVIEW_PENDING', 'REJECTED'].includes(selected.quality_status)} onClick={() => void perform({ kind: 'regeneration', body: { request_id: 'regen_' + crypto.randomUUID(), asset_id: selected.asset_id, expected_asset_version: selected.version, reason: reason.trim() } })}>재생성 요청 저장</button></div>
      {feedbackPanel}</div>
      <p>재생성 요청 저장은 GPU를 실행하지 않습니다. 새 문맥 커밋과 worker 연결 후 생성할 수 있습니다.</p></form>
    </> : <p>왼쪽 목록에서 검토할 이미지를 선택하세요.</p>}</section></div>
  </main>;
}
