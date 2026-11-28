import { roleLabels, type MockAccount } from '../services/mockAuth';
import './assets.css';

export function FirebaseAccountPage({ account, expiresAt }: { account: MockAccount; expiresAt: number }) {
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
  </main>;
}
