import { Component, useState, type ReactNode } from 'react';

export function RecoveryScreen({ onReload = () => window.location.reload() }: { onReload?: () => void }) {
  return <main className="recovery-screen">
    <section className="recovery-panel" role="alert" aria-labelledby="recovery-title">
      <p className="eyebrow">DUOLINK · RECOVERY</p>
      <h1 id="recovery-title">화면을 표시하지 못했어요.</h1>
      <p>예상하지 못한 오류로 진행을 멈췄습니다. 화면을 다시 열어 주세요.</p>
      <p>복구 버튼은 저장된 대화를 삭제하지 않습니다. 다시 열린 시작 화면에서 이어하기를 확인해 주세요.</p>
      <p className="recovery-hint">아직 저장되지 않은 입력은 사라질 수 있습니다. 전송 중이던 요청은 이어하기 후 처리 결과를 먼저 확인해 주세요.</p>
      <button className="secondary-button" onClick={onReload}>화면 다시 열기</button>
      <p className="recovery-hint">같은 오류가 반복되면 잠시 후 다시 시도해 주세요.</p>
    </section>
  </main>;
}

// API failures keep their existing local recovery UI. This boundary handles rendering failures.
export class GameErrorBoundary extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError() { return { failed: true }; }
  render() { return this.state.failed ? <RecoveryScreen /> : this.props.children; }
}

// Initialization errors occur before React can catch them; keep them inside the same recovery shell.
export function GameBootstrap({ initialize }: { initialize: () => ReactNode }) {
  // The portal may refresh the same account's credentials without leaving the
  // game. Keep its runtime/draft until this keyed account boundary is unmounted.
  const [runtime] = useState(() => {
    try { return { content: initialize(), failed: false }; }
    catch { return { content: null, failed: true }; }
  });
  return runtime.failed ? <RecoveryScreen /> : <GameErrorBoundary>{runtime.content}</GameErrorBoundary>;
}
