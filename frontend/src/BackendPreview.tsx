import { FinalGamePage } from './pages/FinalGamePage';
import { GameBootstrap } from './components/RecoveryScreen';
import { GamePage } from './pages/GamePage';
import { createGameApi } from './services/game/client';
import { GameStore } from './state/gameStore';

// A separate local entry: never attach game capability tokens to Firebase UID or mock accounts.
export function BackendPreview() {
  return <GameBootstrap initialize={() => new URLSearchParams(location.search).get('scenario') === 'director_demo' ? <GamePage store={new GameStore(createGameApi('backend'))} mode="backend" /> : <FinalGamePage />} />;
}
