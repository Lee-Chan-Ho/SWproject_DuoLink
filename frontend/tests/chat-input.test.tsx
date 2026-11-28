// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { ChatInput } from '../src/components/chat/ChatInput';

afterEach(cleanup);
describe('Korean free-text input', () => {
  it('does not submit while an IME composition is active or key code 229 is emitted', () => {
    const submit = vi.fn(); render(<ChatInput value="안녕" locked={false} onChange={() => {}} onSubmit={submit} />);
    const input = screen.getByLabelText('당신의 대사');
    fireEvent.compositionStart(input); fireEvent.keyDown(input, { key: 'Enter' });
    fireEvent.compositionEnd(input); fireEvent.keyDown(input, { key: 'Enter', keyCode: 229 });
    fireEvent.keyDown(input, { key: 'Enter', isComposing: true });
    expect(submit).not.toHaveBeenCalled();
    fireEvent.keyDown(input, { key: 'Enter' }); expect(submit).toHaveBeenCalledOnce();
  });
  it('leaves Shift+Enter for newline and submits through the button', () => {
    const submit = vi.fn(); render(<ChatInput value="첫 줄\n둘째 줄" locked={false} onChange={() => {}} onSubmit={submit} />);
    fireEvent.keyDown(screen.getByLabelText('당신의 대사'), { key: 'Enter', shiftKey: true });
    expect(submit).not.toHaveBeenCalled(); fireEvent.click(screen.getByRole('button', { name: /대사 보내기/ }));
    expect(submit).toHaveBeenCalledOnce();
  });
  it('blocks empty and locked input from keyboard and form submission', () => {
    const submit = vi.fn(); const view = render(<ChatInput value="   " locked={false} onChange={() => {}} onSubmit={submit} />);
    fireEvent.keyDown(screen.getByLabelText('당신의 대사'), { key: 'Enter' });
    view.rerender(<ChatInput value="보관할 말" locked={true} onChange={() => {}} onSubmit={submit} />);
    fireEvent.keyDown(screen.getByLabelText('당신의 대사'), { key: 'Enter' });
    expect(submit).not.toHaveBeenCalled(); expect((screen.getByLabelText('당신의 대사') as HTMLTextAreaElement).value).toBe('보관할 말');
  });
});
