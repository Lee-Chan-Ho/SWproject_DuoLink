import { useEffect, useRef, useState, type FormEvent } from 'react';
import { AccountEntryLayout } from './LoginPage';
import { firebaseSignup, loadSignupPolicy, type SignupPolicy } from '../services/firebaseAuth';

const draftNotice = {
  purpose: '회원 계정 생성과 로그인 인증', items: '이메일 주소, 비밀번호',
  retention: '회원 탈퇴 시까지. 관련 법령에 따른 보존 의무가 있는 경우에는 해당 기간까지.',
  refusal: '동의를 거부할 수 있습니다. 동의하지 않으면 회원가입이 제한됩니다.',
};
const draftUpdates = {
  purpose: 'DUOLINK의 출시 및 기능 업데이트 소식 발송', items: '가입에 사용한 이메일 주소',
  retention: '수신 동의를 철회하거나 계정을 탈퇴할 때까지',
  refusal: '동의하지 않아도 가입할 수 있습니다. 언제든 내 계정에서 수신을 해지할 수 있습니다.',
};

function ConsentDetails({id, notice}: {id: string; notice: typeof draftNotice}) {
  return <dl id={id}>
    <div><dt>수집·이용 목적</dt><dd>{notice.purpose}</dd></div>
    <div><dt>수집 항목</dt><dd>{notice.items}</dd></div>
    <div><dt>보유·이용 기간</dt><dd>{notice.retention}</dd></div>
    <div><dt>동의 거부 권리</dt><dd>{notice.refusal}</dd></div>
  </dl>;
}

export function SignupPage({ firebase = false }: {firebase?: boolean}) {
  const [confirmation, setConfirmation] = useState<'idle' | 'mismatch' | 'ready' | 'registered' | 'already_registered'>('idle');
  const [policy, setPolicy] = useState<SignupPolicy | false | null>(null);
  const [error, setError] = useState('');
  const [updatesSelected, setUpdatesSelected] = useState(false);
  const [busy, setBusy] = useState(false), locked = useRef(false);
  const notice = policy ? policy.notice : draftNotice;
  const complete = confirmation === 'registered' || confirmation === 'already_registered';

  useEffect(() => {
    if (!firebase) return;
    const controller = new AbortController();
    void loadSignupPolicy(controller.signal).then(result => {
      if (!controller.signal.aborted) setPolicy(result.enabled ? result : false);
    }).catch(() => {
      if (!controller.signal.aborted) setPolicy(false);
    });
    return () => controller.abort();
  }, [firebase]);

  async function checkForm(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    if (locked.current || complete || !form.checkValidity() || (firebase && !policy)) return;
    const data = new FormData(form);
    if (data.get('password') !== data.get('passwordConfirmation')) {
      setConfirmation('mismatch');
      return;
    }
    if (!policy) {
      form.reset();
      setConfirmation('ready');
      return;
    }
    locked.current = true;
    setBusy(true);
    setError('');
    try {
      const updates = data.has('updates');
      const result = await firebaseSignup(String(data.get('email')).trim(), String(data.get('password')), policy.version, updates);
      form.reset();
      setUpdatesSelected(updates);
      setConfirmation(result);
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : '회원가입을 완료하지 못했습니다.');
    } finally {
      locked.current = false;
      setBusy(false);
    }
  }

  return <AccountEntryLayout signup>
    <h2 id="login-title">회원가입</h2>
    {!firebase && <p>가입 화면 미리보기입니다. 테스트 정보만 입력해 주세요. 입력값은 전송하거나 저장하지 않습니다.</p>}
    {firebase && policy === null && <p role="status">회원가입 안내를 확인하고 있습니다.</p>}
    {firebase && policy === false && <p role="status">현재 회원가입 접수가 열려 있지 않습니다.</p>}
    {complete && <p role="status">{confirmation === 'registered' ? '회원가입이 완료됐습니다. 가입한 계정으로 로그인해 주세요.' : '이미 등록된 계정입니다. 로그인해 주세요.'}</p>}
    {confirmation === 'registered' && updatesSelected && <p>로그인 후 내 계정의 업데이트 이메일 메뉴에서 이메일 주소를 확인해 주세요.</p>}
    {!complete && <form method="post" onSubmit={checkForm} onChange={() => { setConfirmation('idle'); setError(''); }}>
      <label>이메일<input name="email" type="email" autoComplete={policy ? 'username' : 'off'} disabled={busy || (firebase && !policy)} required maxLength={254} placeholder="name@example.com" /></label>
      <label>비밀번호<input name="password" type="password" autoComplete="new-password" disabled={busy || (firebase && !policy)} required minLength={8} maxLength={128} aria-describedby="signup-password-hint" /></label>
      <small id="signup-password-hint">8자 이상 입력해 주세요.</small>
      <label>비밀번호 확인<input name="passwordConfirmation" type="password" autoComplete="new-password" disabled={busy || (firebase && !policy)} required minLength={8} maxLength={128}
        aria-invalid={confirmation === 'mismatch'} aria-describedby={confirmation === 'mismatch' ? 'signup-password-error' : undefined} /></label>
      {confirmation === 'mismatch' && <p id="signup-password-error" role="alert">비밀번호와 비밀번호 확인이 일치하지 않습니다.</p>}
      <fieldset className="signup-privacy">
        <legend>개인정보 수집·이용 안내 {!policy && <span>운영 문구 초안</span>}</legend>
        <ConsentDetails id="signup-privacy-notice" notice={notice} />
        <label className="signup-consent"><input name="consent" type="checkbox" disabled={busy || (firebase && !policy)} required aria-describedby="signup-privacy-notice"
          onInvalid={() => setError('가입하려면 개인정보 수집·이용에 동의해 주세요.')} />
          <span><strong>필수</strong> 개인정보 수집·이용에 동의합니다.</span></label>
      </fieldset>
      <fieldset className="signup-privacy">
        <legend>업데이트 소식 받기</legend>
        <ConsentDetails id="signup-updates-notice" notice={policy ? policy.updates : draftUpdates} />
        <p>가입 이메일의 주소 확인이 끝나면 소식을 받을 수 있습니다.</p>
        <label className="signup-consent"><input name="updates" type="checkbox" disabled={busy || (firebase && !policy)} aria-describedby="signup-updates-notice" />
          <span><strong>선택</strong> 가입 이메일로 업데이트 소식을 받겠습니다.</span></label>
      </fieldset>
      {error && <p role="alert">{error}</p>}
      <button className="portal-primary" type="submit" disabled={busy || (firebase && !policy)}>{busy ? '계정을 등록하고 있어요…' : firebase ? '회원가입' : '입력 내용 확인'} <span aria-hidden="true">↗</span></button>
      {confirmation === 'ready' && <p role="status">입력과 동의 항목을 확인했습니다. 미리보기에서는 계정이 생성되지 않습니다.</p>}
    </form>}
    <p className="account-entry-switch">이미 계정이 있나요? <a href="/login">로그인</a></p>
  </AccountEntryLayout>;
}
