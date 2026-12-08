import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from 'react';
import { GameStore, mergeMessages } from '../../state/gameStore';
import { messagePageSchema } from '../../types/game';
import type { GameMessage } from '../../types/game';
import type { TimelineEntry } from '../../types/finalTimeline';
import { checkedTimelinePage } from '../../services/game/finalBackend';

type TimelinePage = {
  session_id: string; state_version: number; entries: TimelineEntry[]; next_before: number | null;
};
type TimelineSource = {
  stateVersion: number; initialPage: TimelinePage; loadPage: (before?: number) => Promise<TimelinePage>;
};

export function LogDialog({ store, sessionId, onClose, characterName = '캐릭터', opening, timeline }: {
  store: Pick<GameStore, 'listMessages'>;
  sessionId: string;
  onClose: () => void;
  characterName?: string;
  opening?: { content: string; action: ReactNode };
  timeline?: TimelineSource;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const scroll = useRef<HTMLDivElement>(null);
  const closeButton = useRef<HTMLButtonElement>(null);
  const alive = useRef(false), busy = useRef(false), generation = useRef(0);
  const lastCursor = useRef<string | number | undefined>(undefined);
  const scrollAnchor = useRef<{ height: number; top: number } | null>(null);
  const loadedCursors = useRef(new Set<string | number>());
  const firstPage = useRef(true);
  const messagesRef = useRef<GameMessage[]>([]), entriesRef = useRef<TimelineEntry[]>([]);
  const [messages, setMessages] = useState<GameMessage[]>([]);
  const [entries, setEntries] = useState<TimelineEntry[]>([]);
  const [cursor, setCursor] = useState<string | number | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  // Compare identity primitives, not the optional prop object rebuilt by the parent.
  const source = {store, sessionId, timeline};
  const latest = useRef(source); latest.current = source;
  const displayed = useRef<typeof source | null>(null);
  function sameSource(a: typeof source | null, b: typeof source) {
    return a !== null && a.store === b.store && a.sessionId === b.sessionId &&
      Boolean(a.timeline) === Boolean(b.timeline) && a.timeline?.stateVersion === b.timeline?.stateVersion;
  }
  const current = sameSource(displayed.current, source);
  const shownMessages = current ? messages : [];
  const shownEntries = current ? entries : [];
  const shownCursor = current ? cursor : null;
  const count = timeline ? shownEntries.length : shownMessages.length;

  async function load(before?: string | number) {
    if (busy.current || !alive.current) return;
    busy.current = true; lastCursor.current = before;
    const token = ++generation.current, requested = latest.current;
    const valid = () => alive.current && token === generation.current && sameSource(requested, latest.current);
    setLoading(true); setError(null);
    if (before !== undefined && scroll.current) scrollAnchor.current = { height: scroll.current.scrollHeight, top: scroll.current.scrollTop };
    try {
      if (before !== undefined && loadedCursors.current.has(before)) throw new Error('Repeated cursor');
      if (requested.timeline) {
        if (before !== undefined && typeof before !== 'number') throw new Error('Invalid timeline cursor');
        const raw = before === undefined ? requested.timeline.initialPage : await requested.timeline.loadPage(before);
        if (!valid()) return;
        const page = checkedTimelinePage(raw, requested.sessionId, before, requested.timeline.stateVersion);
        if (page.next_before !== null && (page.next_before === before || loadedCursors.current.has(page.next_before))) throw new Error('Repeated cursor');
        const combined = new Map<number, TimelineEntry>();
        for (const entry of [...(before === undefined ? [] : entriesRef.current), ...page.entries]) {
          const existing = combined.get(entry.order);
          if (existing && (existing.turn_id !== entry.turn_id || existing.kind !== entry.kind || existing.content !== entry.content)) throw new Error('Conflicting timeline order');
          combined.set(entry.order, entry);
        }
        const ordered = [...combined.values()].sort((a, b) => a.order - b.order);
        if (before !== undefined) loadedCursors.current.add(before);
        entriesRef.current = ordered; setEntries(ordered); setCursor(page.next_before);
      } else {
        if (before !== undefined && typeof before !== 'string') throw new Error('Invalid legacy cursor');
        const page = messagePageSchema.parse(await requested.store.listMessages(requested.sessionId, before));
        if (!valid()) return;
        if (page.next_before !== null && (page.next_before === before || loadedCursors.current.has(page.next_before))) throw new Error('Repeated cursor');
        // Legacy DTO, string cursor and duplicate validation remain independent of Timeline.
        const combined = mergeMessages(before === undefined ? [] : messagesRef.current, page.messages);
        if (before !== undefined) loadedCursors.current.add(before);
        messagesRef.current = combined; setMessages(combined); setCursor(page.next_before);
      }
    } catch {
      if (valid()) setError('기록을 불러오지 못했어요. 현재 대화는 그대로 유지됩니다.');
    } finally {
      if (valid()) { busy.current = false; setLoading(false); }
    }
  }

  useEffect(() => {
    const previousFocus = document.activeElement as HTMLElement | null;
    const element = dialog.current;
    if (element?.showModal) element.showModal(); else element?.setAttribute('open', '');
    closeButton.current?.focus();
    return () => {
      alive.current = false; generation.current++; busy.current = false;
      if (element?.close) element.close();
      previousFocus?.focus({ preventScroll: true });
    };
  }, []);
  const timelineMode = Boolean(timeline), timelineVersion = timeline?.stateVersion;
  useEffect(() => {
    generation.current++; alive.current = true; busy.current = false;
    displayed.current = latest.current;
    loadedCursors.current.clear(); lastCursor.current = undefined;
    firstPage.current = true; scrollAnchor.current = null;
    messagesRef.current = []; entriesRef.current = [];
    setMessages([]); setEntries([]); setCursor(null);
    void load();
    return () => { alive.current = false; generation.current++; busy.current = false; };
    // Draft changes and fresh prop-object identities must not restart a LOG read.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [store, sessionId, timelineMode, timelineVersion]);
  useLayoutEffect(() => {
    if (!scroll.current || loading) return;
    if (scrollAnchor.current) {
      scroll.current.scrollTop = scrollAnchor.current.top + scroll.current.scrollHeight - scrollAnchor.current.height;
      scrollAnchor.current = null;
    } else if (firstPage.current) { scroll.current.scrollTop = scroll.current.scrollHeight; firstPage.current = false; }
  }, [messages, entries, loading]);

  function close() { alive.current = false; generation.current++; onClose(); }
  // Opening is an explicit presentation, not a fabricated persisted turn. In
  // Timeline mode it belongs before the true start, never inside a partial page.
  const showOpening = opening && (!timeline || (current && !loading && !error && shownCursor === null));
  return <dialog ref={dialog} className="log-dialog" aria-labelledby="log-title"
    onCancel={event => { event.preventDefault(); close(); }}
    onKeyDown={event => { if (event.key === 'Escape') { event.preventDefault(); close(); } }}>
    <div className="log-shell">
      <header className="log-header"><div><span className="eyebrow">CONVERSATION LOG</span><h2 id="log-title">우리의 대화 기록</h2></div>
        <button ref={closeButton} className="log-close" onClick={close} aria-label="대화 기록 닫기">닫기 <span aria-hidden="true">×</span></button></header>
      <p className="log-description">확정된 대화{timeline ? '와 상황 묘사' : ''}를 시간순으로 표시합니다. 기록을 읽어도 이야기는 바뀌지 않습니다.</p>
      <div className="log-scroll" ref={scroll} aria-busy={loading} tabIndex={0} aria-label="대화 기록 목록">
        {shownCursor !== null && <button className="secondary-button log-more" disabled={loading} onClick={() => void load(shownCursor)}>이전 대화 더 보기</button>}
        {!loading && !error && shownCursor === null && count > 0 && <p className="log-boundary">대화 기록의 시작입니다.</p>}
        {loading && <p role="status" className="log-boundary">대화 기록을 불러오고 있어요…</p>}
        {current && error && <div className="notice" role="alert">{error}<button className="secondary-button" disabled={loading} onClick={() => void load(lastCursor.current)}>다시 불러오기</button></div>}
        {!loading && !error && count === 0 && <p className="log-boundary">아직 저장된 대화 기록이 없어요.</p>}
        <ol className="log-messages">
          {showOpening && <li className="log-message log-character">
            <span className="speaker">{characterName}</span><div><p>{opening.content}</p>{opening.action}</div>
          </li>}
          {timeline ? shownEntries.map(entry => entry.kind === 'NARRATION'
            ? <li key={entry.order} className="log-message log-narration" aria-label="상황 묘사"><p>{entry.content}</p></li>
            : <li key={entry.order} className={'log-message log-' + entry.kind.toLowerCase()}>
              <span className="speaker">{entry.kind === 'PLAYER' ? '나' : characterName}</span><p>{entry.content}</p>
            </li>)
            : shownMessages.map(message => <li key={message.message_id} className={'log-message log-' + message.speaker.toLowerCase()}>
              <span className="speaker">{message.speaker === 'PLAYER' ? '나' : characterName}</span><p>{message.content}</p>
            </li>)}
        </ol>
      </div>
      <footer className="log-footer">불러온 {timeline ? '기록' : '대화'} {count.toLocaleString()}개 · Esc로 닫기</footer>
    </div>
  </dialog>;
}
