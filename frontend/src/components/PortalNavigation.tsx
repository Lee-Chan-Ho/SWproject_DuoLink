import { useEffect, useRef, useState } from 'react';
import { canReview, canVisit, roleLabels, type MockAccount } from '../services/mockAuth';
import { LineIcon } from './LineIcon';

export function PortalNavigation({ account, path, mode, onNavigate, onLogout, onHome, accountMenu = false, voiceTargetRef }: {
  account: MockAccount; path: string; mode: 'firebase' | 'mock'; onNavigate(path: string): void; onLogout(): void; onHome?(): void; accountMenu?: boolean; voiceTargetRef?(target: HTMLElement | null): void;
}) {
  const [menuPath, setMenuPath] = useState<string | null>(null);
  const [voiceOpen, setVoiceOpen] = useState(false);
  const menuOpen = accountMenu && menuPath === path;
  function closeMenu() { setMenuPath(null); setVoiceOpen(false); }
  const voiceMenu = useRef<HTMLDivElement>(null);
  const avatar = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (!menuOpen) return;
    function outside(event: PointerEvent) {
      if (event.target instanceof Node && !voiceMenu.current?.contains(event.target)) closeMenu();
    }
    function escape(event: KeyboardEvent) {
      if (event.key !== 'Escape') return;
      closeMenu();
      avatar.current?.focus();
    }
    document.addEventListener('pointerdown', outside);
    document.addEventListener('keydown', escape);
    return () => {
      document.removeEventListener('pointerdown', outside);
      document.removeEventListener('keydown', escape);
    };
  }, [menuOpen]);
  const accountArea = ['/account', '/assets'].includes(path) || (accountMenu && path === '/account/voice');
  const managementArea = ['/admin', '/review', '/admin/audit'].includes(path);
  const managementPath = account.role === 'ADMIN' ? '/admin' : '/review';
  const main = canReview(account) ? [
    { path: '/game', title: '사용자 화면', active: path === '/game' },
    { path: managementPath, title: '관리 화면', active: managementArea },
  ] : [];
  const section = accountArea ? [{ path: '/account', title: '계정 정보' },
    ...(accountMenu ? [{ path: '/account/voice', title: '음성 설정' }] : []),
    ...(canVisit(account, '/assets') ? [{ path: '/assets', title: '내 자산' }] : [])]
    : managementArea && canVisit(account, path) ? [...(account.role === 'ADMIN' ? [{ path: '/admin', title: '자산 관리' }] : []), { path: '/review', title: '품질 검토' },
      ...(account.role === 'ADMIN' ? [{ path: '/admin/audit', title: '원본 접근 이력' }] : [])] : [];
  return <>
    <nav className="account-nav" aria-label="계정 메뉴"><a href="/game" aria-label="DUOLINK 홈" onClick={event => {
      event.preventDefault(); closeMenu();
      if (onHome) onHome(); else onNavigate('/game');
    }}>DUOLINK</a>
      {main.length > 0 && <div className="account-links">{main.map(item => <a key={item.path} href={item.path} aria-current={item.active ? 'page' : undefined}
        onClick={event => { event.preventDefault(); onNavigate(item.path); }}>{item.title}</a>)}</div>}
      <div className="account-controls">{account.role !== 'PLAYER' && <span>{roleLabels[account.role]}</span>}{mode === 'mock' && <span className="preview-pill">목 계정</span>}
        <button onClick={onLogout}>로그아웃</button>
        <div className="final-menu" ref={voiceMenu}>
          <button type="button" ref={avatar} className="account-avatar" aria-label={accountMenu ? '사용자 메뉴' : '계정 화면 열기'}
            title={accountMenu ? '사용자 메뉴' : '계정 화면'} aria-current={accountArea ? 'page' : undefined}
            aria-expanded={accountMenu ? menuOpen : undefined} aria-controls={menuOpen ? 'account-menu-panel' : undefined}
            onClick={() => { if (!accountMenu) onNavigate('/account'); else if (menuOpen) closeMenu(); else setMenuPath(path); }}><LineIcon name="user" /></button>
          {menuOpen && <nav id="account-menu-panel" className="final-menu-panel account-menu-panel" aria-label="사용자 메뉴">
            <a href="/account" onClick={event => { event.preventDefault(); closeMenu(); onNavigate('/account'); }}>계정 정보</a>
            {voiceTargetRef && <>
              <button type="button" aria-expanded={voiceOpen} aria-controls={voiceOpen ? 'account-voice-toggles' : undefined}
                onClick={() => setVoiceOpen(open => !open)}>음성 설정</button>
              {voiceOpen && <div id="account-voice-toggles" className="account-voice-toggles" ref={voiceTargetRef} />}
            </>}
          </nav>}
        </div>
      </div>
    </nav>
    {section.length > 0 && <nav className="workspace-nav" aria-label={accountArea ? '계정 화면 메뉴' : '관리 화면 메뉴'}>
      {accountArea && <span>계정 화면</span>}
      {section.map(item => <a key={item.path} href={item.path} aria-current={path === item.path ? 'page' : undefined}
        onClick={event => { event.preventDefault(); onNavigate(item.path); }}>{item.title}</a>)}
    </nav>}
  </>;
}
