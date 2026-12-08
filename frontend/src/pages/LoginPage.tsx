import { useState, type ReactNode } from 'react';
import { demoPassword, loginMock, mockAccounts, roleLabels, type MockAccount } from '../services/mockAuth';

export function AccountEntryLayout({ children, signup = false }: { children: ReactNode; signup?: boolean }) {
  return <main className="login-page">
    <section className="login-story" aria-label="DUOLINK 소개"><a href="/login" className="login-brand">DUOLINK<span>A STORY BETWEEN TWO</span></a>
      <div><p className="portal-kicker">YOUR WORDS. OUR NEXT SCENE.</p><h1>우리의 다음 장면은,<br />당신에게서 시작됩니다.</h1><p>어느 평범한 오후, 새로운 인연.<br />당신의 대화로 이어지는 이야기를 만나보세요.</p></div><small>DUOLINK / CAMPUS CHAPTER</small></section>
    <section className={signup ? 'login-panel signup-panel' : 'login-panel'} aria-labelledby="login-title">
      <div className="login-form-wrap">{children}</div><footer>DUOLINK · YOUR WORDS, OUR STORY</footer>
    </section>
  </main>;
}

export function LoginPage({ onLogin, onAuthenticate, notice, onDismissNotice, demo = true }: { onLogin?: (account: MockAccount) => void; onAuthenticate?: (email: string, password: string) => Promise<void>; notice?: string; onDismissNotice?(): void; demo?: boolean }) {
  const [email, setEmail] = useState(''), [password, setPassword] = useState(''), [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const message = error || notice;
  return <AccountEntryLayout>
      {message && <aside className="login-error"><div role="alert"><strong>{demo ? '로그인할 수 없습니다.' : '서버에 로그인할 수 없습니다.'}</strong><p>{message}</p></div>
        <button type="button" aria-label="로그인 오류 닫기" onClick={() => { setError(''); onDismissNotice?.(); }}>×</button></aside>}
      {demo && <span className="preview-pill">목 데이터 미리보기</span>}<h2 id="login-title">다시 만나 반가워요.</h2><p>계정에 로그인하고 이야기를 이어가세요.</p>
      <form onSubmit={async event => { event.preventDefault(); if (busy) return; setBusy(true); setError(''); try { if (onAuthenticate) await onAuthenticate(email, password); else onLogin?.(loginMock(email, password)); } catch (failure) { setError(failure instanceof Error ? failure.message : '로그인할 수 없습니다.'); } finally { setBusy(false); } }}>
        <label>이메일<input type="email" autoComplete="username" required value={email} onChange={event => setEmail(event.target.value)} placeholder={demo ? 'name@duolink.test' : undefined} /></label>
        <label>비밀번호<input type="password" autoComplete="current-password" required value={password} onChange={event => setPassword(event.target.value)} placeholder="비밀번호를 입력하세요" /></label>
        <button className="portal-primary" type="submit" disabled={busy}>{busy ? '로그인 확인 중…' : '로그인'} <span aria-hidden="true">↗</span></button>
      </form><p className="account-entry-switch">처음이신가요? <a href="/signup">회원가입</a></p>{demo && <div className="demo-accounts"><h3>테스트 계정으로 둘러보기</h3><p>아래 계정을 선택하면 로그인 정보가 채워집니다.</p>
        <div>{mockAccounts.map(account => <button key={account.id} type="button" onClick={() => { setEmail(account.email); setPassword(demoPassword); setError(''); }}>{roleLabels[account.role]}</button>)}</div>
        <small>공통 비밀번호: {demoPassword}<br />실제 서비스의 계정이나 비밀번호를 입력하지 마세요.</small></div>}
  </AccountEntryLayout>;
}
