import { useState } from 'react';
import { MockMediaApi } from '../services/mockMedia';
import { mockExpiryKey, roleLabels, type MockAccount } from '../services/mockAuth';
import './assets.css';

export function AccountPage({ api, account, onAssets, onLogout }: { api: MockMediaApi; account: MockAccount; onAssets?: () => void; onLogout: () => void }) {
  const [status, setStatus] = useState(() => api.accountStatus()), [notice, setNotice] = useState('');
  const expires = Number(sessionStorage.getItem(mockExpiryKey));
  return <main className="account-page"><p className="portal-kicker">MY DUOLINK</p><h1>내 계정·콘텐츠</h1><p>목 계정 미리보기 · 실제 계정 DB와 연결하지 않았습니다.</p>
    <section><h2>{account.name}</h2><dl><dt>이메일</dt><dd>{account.email}</dd><dt>역할</dt><dd>{roleLabels[account.role]}</dd><dt>목 로그인 만료</dt><dd>{new Date(expires).toLocaleString('ko-KR', { timeZone: 'Asia/Seoul' })}</dd></dl><button onClick={onLogout}>로그아웃</button></section>
    {onAssets && <><section><h2>개인 콘텐츠 상태</h2><div className="account-counts"><p>내 샘플 자산 <strong>{status.owned}</strong></p><p>사용 가능 <strong>{status.available}</strong></p><p>삭제 대기 <strong>{status.deleting}</strong></p></div><button onClick={onAssets}>내 자산 열기</button></section>
    <section><h2>샘플 콘텐츠 삭제 흐름</h2><p>내 샘플 자산을 삭제 대기로 전환하고 공유 목록에서 숨깁니다. 실제 파일·계정·저장 대화는 삭제하지 않습니다. 새로고침하면 데모가 초기화됩니다.</p><button disabled={!status.available} onClick={() => { try { api.hideOwnSamples(); setStatus(api.accountStatus()); setNotice('내 샘플 자산을 삭제 대기로 전환했습니다. 실제 파일은 변경하지 않았습니다.'); } catch { setNotice('로그인 상태를 다시 확인해 주세요.'); } }}>내 샘플 자산 삭제 요청</button>{notice && <p role="status">{notice}</p>}</section></>}
    <section><h2>다른 계정으로 이전</h2><p>계정 연결과 양쪽 계정 확인 절차를 연동한 뒤 이용할 수 있습니다.</p><button disabled>계정 이전 · 연동 대기</button></section>
  </main>;
}
