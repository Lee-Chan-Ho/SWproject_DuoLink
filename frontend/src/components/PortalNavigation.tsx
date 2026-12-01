import { canReview, canVisit, roleLabels, type MockAccount } from '../services/mockAuth';
import { LineIcon } from './LineIcon';

export function PortalNavigation({ account, path, mode, onNavigate, onLogout }: {
  account: MockAccount; path: string; mode: 'firebase' | 'mock'; onNavigate(path: string): void; onLogout(): void;
}) {
  const accountArea = ['/account', '/assets'].includes(path);
  const managementArea = ['/admin', '/review', '/admin/audit'].includes(path);
  const managementPath = account.role === 'ADMIN' ? '/admin' : '/review';
  const main = [{ path: '/game', title: '사용자 화면', active: path === '/game' },
    ...(canReview(account) ? [{ path: managementPath, title: '관리 화면', active: managementArea }] : [])];
  const section = accountArea ? [{ path: '/account', title: '계정 정보' }, { path: '/assets', title: '내 자산' }]
    : managementArea && canVisit(account, path) ? [...(account.role === 'ADMIN' ? [{ path: '/admin', title: '자산 관리' }] : []), { path: '/review', title: '품질 검토' },
      ...(account.role === 'ADMIN' ? [{ path: '/admin/audit', title: '원본 접근 이력' }] : [])] : [];
  return <>
    <nav className="account-nav" aria-label="계정 메뉴"><a href="/game" aria-label="DUOLINK 홈" onClick={event => { event.preventDefault(); onNavigate('/game'); }}>DUOLINK</a>
      <div className="account-links">{main.map(item => <a key={item.path} href={item.path} aria-current={item.active ? 'page' : undefined}
        onClick={event => { event.preventDefault(); onNavigate(item.path); }}>{item.title}</a>)}</div>
      <div className="account-controls">{account.role !== 'PLAYER' && <span>{roleLabels[account.role]}</span>}<span className="preview-pill">{mode === 'firebase' ? 'Firebase 인증' : '목 계정'}</span>
        <button onClick={onLogout}>로그아웃</button>
        <button className="account-avatar" aria-label="계정 화면 열기" title="계정 화면" aria-current={accountArea ? 'page' : undefined}
          onClick={() => onNavigate('/account')}><LineIcon name="user" /></button>
      </div>
    </nav>
    {section.length > 0 && <nav className="workspace-nav" aria-label={accountArea ? '계정 화면 메뉴' : '관리 화면 메뉴'}>
      {accountArea && <span>계정 화면</span>}
      {section.map(item => <a key={item.path} href={item.path} aria-current={path === item.path ? 'page' : undefined}
        onClick={event => { event.preventDefault(); onNavigate(item.path); }}>{item.title}</a>)}
    </nav>}
  </>;
}
