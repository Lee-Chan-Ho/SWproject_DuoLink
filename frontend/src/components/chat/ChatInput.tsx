import { useEffect, useRef } from 'react';
import { LineIcon } from '../LineIcon';

type Props = { value: string; locked: boolean; onChange: (value: string) => void; onSubmit: () => void };
export function ChatInput({ value, locked, onChange, onSubmit }: Props) {
  const composing = useRef(false);
  const input = useRef<HTMLTextAreaElement>(null);
  useEffect(() => { if (!locked) input.current?.focus({ preventScroll: true }); }, [locked]);
  return <form className="chat-form" onSubmit={event => { event.preventDefault(); if (!locked && value.trim()) onSubmit(); }}>
    <label htmlFor="dialogue-input">당신의 대사</label>
    <div className="input-row">
      <textarea ref={input} id="dialogue-input" value={value} readOnly={locked} maxLength={4000} rows={3}
        placeholder="하고 싶은 말을 자유롭게 입력해 주세요."
        aria-describedby="input-help" onChange={event => onChange(event.target.value)}
        onCompositionStart={() => { composing.current = true; }} onCompositionEnd={() => { composing.current = false; }}
        onKeyDown={event => {
          if (composing.current || event.nativeEvent.isComposing || event.keyCode === 229) return;
          if (event.key === 'Enter' && !event.shiftKey && !event.altKey && !event.ctrlKey && !event.metaKey) {
            event.preventDefault(); if (!locked && value.trim()) onSubmit();
          }
        }} />
      <button type="submit" className="send-button" disabled={locked || !value.trim()}>대사 보내기 <LineIcon name="arrow" /></button>
    </div>
    <div id="input-help" className="input-help"><span>Enter 전송 · Shift+Enter 줄바꿈</span><span>{value.length.toLocaleString()} / 4,000</span></div>
  </form>;
}
