import { MockMediaApi } from '../services/mockMedia';
import { mockAccounts, roleLabels } from '../services/mockAuth';
import { AssetsPage } from './AssetsPage';
import { useState } from 'react';

export function AdminPage({ api, onReview }: { api: MockMediaApi; onReview: () => void }) {
  const [, update] = useState(0);
  const stats = api.overview();
  return <main className="admin-home"><div className="admin-intro"><p className="portal-kicker">DUOLINK WORKSPACE</p><h1>관리 홈</h1><p>목 데이터로 검색·검토·공유 차단 흐름을 확인하세요.</p><span className="preview-pill">실제 서버 관리 권한과 별도인 미리보기</span></div>
    <section className="admin-stats" aria-label="데모 현황"><article><span>검토 대기</span><strong>{stats.pending}</strong></article><article><span>품질 승인</span><strong>{stats.approved}</strong></article><article><span>샘플 계정</span><strong>{mockAccounts.length}</strong></article></section>
    <button className="portal-primary" onClick={onReview}>검토 화면 열기 ↗</button>
    <AssetsPage api={api} administrator onChanged={() => update(value => value + 1)} />
    <section className="admin-accounts"><h2>샘플 계정과 접근 범위</h2><p>실제 계정 생성·수정과 권한 부여는 연결 전입니다.</p><table><thead><tr><th>계정</th><th>권한</th><th>접근 화면</th></tr></thead><tbody>{mockAccounts.map(value => <tr key={value.id}><td>{value.email}</td><td>{roleLabels[value.role]}</td><td>{value.role === 'PLAYER' ? '게임 · 내 자산 · 내 계정' : value.role === 'REVIEWER' ? '게임 · 내 자산 · 품질 검토' : '게임 · 자산 · 품질 검토 · 관리 홈'}</td></tr>)}</tbody></table></section>
  </main>;
}
