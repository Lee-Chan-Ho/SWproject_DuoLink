import { BackendPreview } from './BackendPreview';
import './backend-game.css';
import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import './game.css';
import './school-theme.css';
import { ReviewPage } from './pages/ReviewPage';
import { PreviewApp } from './PreviewApp';
import { FirebasePortal } from './FirebasePortal';

// Validate the selected transport at startup; never switch to mock after an HTTP failure.
const operatorConsole = document.querySelector('meta[name="duolink-console"]')?.getAttribute('content') === 'local-operator';
const unifiedPreview = import.meta.env.VITE_GAME_API_MODE === 'unified-preview';
const localPreview = import.meta.env.DEV && location.hostname === '127.0.0.1';
createRoot(document.getElementById('root')!).render(<StrictMode>{
  operatorConsole ? <ReviewPage />
    : unifiedPreview ? localPreview ? <PreviewApp /> : <main>통합 미리보기는 로컬 개발 환경에서만 열 수 있습니다.</main>
      : import.meta.env.VITE_GAME_API_MODE === 'firebase-final' ? <FirebasePortal finalStory />
        : import.meta.env.VITE_AUTH_MODE === 'firebase' ? <FirebasePortal />
        : import.meta.env.VITE_GAME_API_MODE === 'backend' ? <BackendPreview /> : <PreviewApp />
}</StrictMode>);
