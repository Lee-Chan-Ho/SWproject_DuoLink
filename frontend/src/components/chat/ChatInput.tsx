import { useEffect, useRef } from 'react';
import { LineIcon } from '../LineIcon';

type Props = { value: string; locked: boolean; onChange: (value: string) => void; onSubmit: () => void;
  id?: string; label?: string; maxLength?: number; focusOnUnlock?: boolean };
export function ChatInput({ value, locked, onChange, onSubmit, id = 'dialogue-input', label = '당신의 대사',
  maxLength = 4000, focusOnUnlock = true }: Props) {
  const composing = useRef(false);
  const input = useRef<HTMLTextAreaElement>(null);
  const helpId = id === 'dialogue-input' ? 'input-help' : id + '-help';
  useEffect(() => { if (!locked && focusOnUnlock) input.current?.focus({ preventScroll: true }); }, [locked, focusOnUnlock]);
  return <form className="chat-form" onSubmit={event => { event.preventDefault(); if (!locked && value.trim()) onSubmit(); }}>
    <label htmlFor={id}>{label}</label>
    <div className="input-row">
      <textarea ref={input} id={id} value={value} readOnly={locked} maxLength={maxLength} rows={3}
        placeholder="하고 싶은 말을 자유롭게 입력해 주세요."
        aria-describedby={helpId} onChange={event => onChange(event.target.value)}
        onCompositionStart={() => { composing.current = true; }} onCompositionEnd={() => { composing.current = false; }}
        onKeyDown={event => {
          if (composing.current || event.nativeEvent.isComposing || event.keyCode === 229) return;
          if (event.key === 'Enter' && !event.shiftKey && !event.altKey && !event.ctrlKey && !event.metaKey) {
            event.preventDefault(); if (!locked && value.trim()) onSubmit();
          }
        }} />
      <button type="submit" className="send-button" disabled={locked || !value.trim()}>대사 보내기 <LineIcon name="arrow" /></button>
    </div>
    <div id={helpId} className="input-help"><span>Enter 전송 · Shift+Enter 줄바꿈</span><span>{value.length.toLocaleString()} / {maxLength.toLocaleString()}</span></div>
  </form>;
}
