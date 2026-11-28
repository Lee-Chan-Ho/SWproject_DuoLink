// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { GameBootstrap, GameErrorBoundary, RecoveryScreen } from '../src/components/RecoveryScreen';
import { BrowserSessionArchive } from '../src/services/game/sessionArchive';
import { MockGameApi } from '../src/services/game/mock';
import { GameStore } from '../src/state/gameStore';

afterEach(() => { cleanup(); localStorage.clear(); vi.restoreAllMocks(); });
function BrokenScene(): never { throw new Error('private server details must not appear'); }

describe('full-screen recovery', () => {
  it('contains rendering failures and preserves the archive for continue', async () => {
    vi.spyOn(console, 'error').mockImplementation(() => {});
    const archive = new BrowserSessionArchive('mock', localStorage);
    const api = new MockGameApi(0, undefined, 'mock', archive);
    const store = new GameStore(api);
    await store.start();
    const saved = localStorage.getItem('duolink.dev-conversation.v1.mock');
    expect(saved).toBeTruthy();
    render(<GameErrorBoundary><BrokenScene /></GameErrorBoundary>);
    expect(screen.getByRole('alert').textContent).toContain('화면을 표시하지 못했어요.');
    expect(screen.queryByText(/private server details/)).toBeNull();
    expect(localStorage.getItem('duolink.dev-conversation.v1.mock')).toBe(saved);
    const restored = new GameStore(new MockGameApi(0, undefined, 'mock', new BrowserSessionArchive('mock', localStorage)));
    await restored.resume();
    expect(restored.getSnapshot().snapshot).toEqual(store.getSnapshot().snapshot);
  });

  it('shows the same recovery UI for startup failures without changing transport', () => {
    const initialize = vi.fn(() => { throw new Error('invalid configuration'); });
    render(<GameBootstrap initialize={initialize} />);
    expect(screen.getByRole('button', { name: '화면 다시 열기' })).toBeTruthy();
    expect(screen.queryByText(/invalid configuration/)).toBeNull();
    expect(initialize).toHaveBeenCalledTimes(1);
  });

  it('reloads only on explicit action and does not delete a pending checkpoint', () => {
    const pending = '{"pending":"checkpoint"}';
    localStorage.setItem('duolink.dev-conversation.v1.ollama', pending);
    const reload = vi.fn();
    render(<RecoveryScreen onReload={reload} />);
    expect(reload).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole('button', { name: '화면 다시 열기' }));
    expect(reload).toHaveBeenCalledTimes(1);
    expect(localStorage.getItem('duolink.dev-conversation.v1.ollama')).toBe(pending);
  });

  it('leaves healthy content visible', () => {
    render(<GameBootstrap initialize={() => <p>정상 게임 화면</p>} />);
    expect(screen.getByText('정상 게임 화면')).toBeTruthy();
    expect(screen.queryByRole('alert')).toBeNull();
  });
});
