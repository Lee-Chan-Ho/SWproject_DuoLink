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
createRoot(document.getElementById('root')!).render(<StrictMode>{operatorConsole ? <ReviewPage /> : import.meta.env.VITE_AUTH_MODE === 'firebase' ? <FirebasePortal /> : import.meta.env.VITE_GAME_API_MODE === 'backend' ? <BackendPreview /> : <PreviewApp />}</StrictMode>);
