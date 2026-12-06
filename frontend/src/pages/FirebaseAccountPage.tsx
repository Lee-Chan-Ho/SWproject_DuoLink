import { useEffect, useState } from 'react';
import { roleLabels, type MockAccount } from '../services/mockAuth';
import {requestUpdatesEmailVerification, updatesPreference} from '../services/firebaseAuth';
import './assets.css';

export function FirebaseAccountPage({ account, expiresAt }: { account: MockAccount; expiresAt: number }) {
  const [subscribed,setSubscribed]=useState<boolean|null>(null);
  const [busy,setBusy]=useState(false),[status,setStatus]=useState('');
  useEffect(()=>{
    const abort=new AbortController();
    setSubscribed(null); setStatus('');
    void updatesPreference('GET',abort.signal).then(value=>{if(!abort.signal.aborted)setSubscribed(value);})
      .catch(()=>{if(!abort.signal.aborted)setStatus('수신 설정을 확인하지 못했습니다.');});
    return ()=>abort.abort();
  },[account.id]);
  async function change(action: 'stop'|'verify') {
    if (busy) return;
    setBusy(true);setStatus('');
    try {
      if(action==='stop') {setSubscribed(await updatesPreference('DELETE'));setStatus('업데이트 소식 받기를 해지했습니다.');}
      else setStatus(await requestUpdatesEmailVerification());
    } catch {setStatus('요청을 처리하지 못했습니다. 잠시 뒤 다시 시도해 주세요.');}
    finally {setBusy(false);}
  }
  return <main className="account-page"><h1>내 계정</h1>
    <section aria-label="로그인 계정 정보"><h2>로그인 정보</h2><dl>
      <dt>이름</dt><dd>{account.name}</dd><dt>이메일</dt><dd>{account.email || '등록 정보 없음'}</dd>
      <dt>역할</dt><dd>{roleLabels[account.role]}</dd><dt>사용자 ID</dt><dd>{account.id}</dd>
      <dt>인증 유효 시간</dt><dd>{new Date(expiresAt * 1000).toLocaleString('ko-KR')}</dd>
    </dl><p>접근 권한은 서버에서 확인한 현재 계정의 역할을 따릅니다.</p></section>
    <section aria-label="콘텐츠 보관 안내"><h2>내 콘텐츠</h2>
      <p>현재 개발용 게임 대화는 이 브라우저에 계정별로 저장됩니다. 다른 기기로 자동 동기화되지 않습니다.</p>
      <p>등록된 이미지 파일은 현재 실행 서버에 보관됩니다. 내 자산에서 조회할 수 있습니다.</p>
      <p>계정 간 콘텐츠 이전과 계정·콘텐츠 삭제 기능은 아직 제공하지 않습니다.</p>
    </section>
    <section aria-label="업데이트 이메일 설정"><h2>업데이트 이메일</h2>
      {subscribed !== null && <p>{subscribed ? '업데이트 소식 받기에 동의했습니다. 주소 확인이 끝난 이메일로 소식을 보냅니다.' : '업데이트 소식을 신청하지 않았습니다.'}</p>}
      {subscribed && <div className="voice-actions">
        <button type="button" className="secondary-button" disabled={busy} onClick={()=>void change('verify')}>이메일 주소 확인</button>
        <button type="button" className="secondary-button" disabled={busy} onClick={()=>void change('stop')}>수신 해지</button>
      </div>}
      {status && <p role="status">{status}</p>}
    </section>
  </main>;
}
