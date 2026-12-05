import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from 'react';
import { GameStore, mergeMessages } from '../../state/gameStore';
import { messagePageSchema } from '../../types/game';
import type { GameMessage } from '../../types/game';

export function LogDialog({ store, sessionId, onClose, characterName = '캐릭터', opening }: {
  store: Pick<GameStore, 'listMessages'>;
  sessionId: string;
  onClose: () => void;
  characterName?: string;
  opening?: { content: string; action: ReactNode };
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const scroll = useRef<HTMLDivElement>(null);
  const closeButton = useRef<HTMLButtonElement>(null);
  const alive = useRef(false), busy = useRef(false), generation = useRef(0);
  const lastCursor = useRef<string | undefined>(undefined);
  const scrollAnchor = useRef<{ height: number; top: number } | null>(null);
  const loadedCursors = useRef(new Set<string>());
  const firstPage = useRef(true);
  const [messages, setMessages] = useState<GameMessage[]>([]);
  const [cursor, setCursor] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  async function load(before?: string) {
    if (busy.current) return;
    busy.current = true; lastCursor.current = before;
    const token = ++generation.current;
    setLoading(true); setError(null);
    if (before !== undefined && scroll.current) scrollAnchor.current = { height: scroll.current.scrollHeight, top: scroll.current.scrollTop };
    try {
      const page = messagePageSchema.parse(await store.listMessages(sessionId, before));
      if (!alive.current || token !== generation.current) return;
      if (page.next_before !== null && (page.next_before === before || loadedCursors.current.has(page.next_before))) throw new Error('Repeated cursor');
      // Check duplicates before scheduling state, so malformed history stays a LOG-only failure.
      const combined = mergeMessages(before === undefined ? [] : messages, page.messages);
      if (before !== undefined) loadedCursors.current.add(before);
      setMessages(combined); setCursor(page.next_before);
    } catch {
      if (alive.current && token === generation.current) setError('기록을 불러오지 못했어요. 현재 대화는 그대로 유지됩니다.');
    } finally {
      if (alive.current && token === generation.current) { busy.current = false; setLoading(false); }
    }
  }

  useEffect(() => {
    alive.current = true; busy.current = false;
    const previousFocus = document.activeElement as HTMLElement | null;
    const element = dialog.current;
    if (element?.showModal) element.showModal(); else element?.setAttribute('open', '');
    closeButton.current?.focus();
    void load();
    return () => {
      alive.current = false; generation.current++; busy.current = false;
      if (element?.close) element.close();
      previousFocus?.focus({ preventScroll: true });
    };
    // The store/session are stable. Loading a page never depends on the game's draft or turn state.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [store, sessionId]);
  useLayoutEffect(() => {
    if (!scroll.current || loading) return;
    if (scrollAnchor.current) {
      scroll.current.scrollTop = scrollAnchor.current.top + scroll.current.scrollHeight - scrollAnchor.current.height;
      scrollAnchor.current = null;
    } else if (firstPage.current) { scroll.current.scrollTop = scroll.current.scrollHeight; firstPage.current = false; }
  }, [messages, loading]);

  return <dialog ref={dialog} className="log-dialog" aria-labelledby="log-title"
    onCancel={event => { event.preventDefault(); onClose(); }}
    onKeyDown={event => { if (event.key === 'Escape') { event.preventDefault(); onClose(); } }}>
    <div className="log-shell">
      <header className="log-header"><div><span className="eyebrow">CONVERSATION LOG</span><h2 id="log-title">우리의 대화 기록</h2></div>
        <button ref={closeButton} className="log-close" onClick={onClose} aria-label="대화 기록 닫기">닫기 <span aria-hidden="true">×</span></button></header>
      <p className="log-description">확정된 대화를 시간순으로 표시합니다. 기록을 읽어도 이야기는 바뀌지 않습니다.</p>
      <div className="log-scroll" ref={scroll} aria-busy={loading} tabIndex={0} aria-label="대화 기록 목록">
        {cursor !== null && <button className="secondary-button log-more" disabled={loading} onClick={() => void load(cursor)}>이전 대화 더 보기</button>}
        {!loading && !error && cursor === null && messages.length > 0 && <p className="log-boundary">대화 기록의 시작입니다.</p>}
        {loading && <p role="status" className="log-boundary">대화 기록을 불러오고 있어요…</p>}
        {error && <div className="notice" role="alert">{error}<button className="secondary-button" disabled={loading} onClick={() => void load(lastCursor.current)}>다시 불러오기</button></div>}
        {!loading && !error && messages.length === 0 && <p className="log-boundary">아직 저장된 대화 기록이 없어요.</p>}
        <ol className="log-messages">
          {opening && <li className="log-message log-character">
            <span className="speaker">{characterName}</span><div><p>{opening.content}</p>{opening.action}</div>
          </li>}
          {messages.map(message => <li key={message.message_id} className={'log-message log-' + message.speaker.toLowerCase()}>
            <span className="speaker">{message.speaker === 'PLAYER' ? '나' : characterName}</span><p>{message.content}</p>
          </li>)}
        </ol>
      </div>
      <footer className="log-footer">불러온 대화 {messages.length.toLocaleString()}개 · Esc로 닫기</footer>
    </div>
  </dialog>;
}
