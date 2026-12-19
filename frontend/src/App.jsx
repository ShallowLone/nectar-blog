import { BrowserRouter, Route, Routes } from 'react-router-dom';
import { ROUTER_BASENAME } from './lib/asset';
import { GamesProvider } from './context/GamesContext';
import { ToastProvider } from './context/ToastContext';
import Layout from './components/Layout';
import HomePage from './pages/Home';
import JournalPage from './pages/Journal';
import ArticlePage from './pages/Article';
import GalleryPage from './pages/Gallery';
import StudioPage from './pages/Studio';
import NotFoundPage from './pages/NotFound';

export default function App() {
  return (
    <BrowserRouter basename={ROUTER_BASENAME} future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
      <GamesProvider>
        <ToastProvider>
          <Routes>
            <Route element={<Layout />}>
              <Route path="/" element={<HomePage />} />
              <Route path="/journal" element={<JournalPage />} />
              <Route path="/journal/:slug" element={<ArticlePage />} />
              <Route path="/gallery" element={<GalleryPage />} />
              <Route path="/studio" element={<StudioPage />} />
              <Route path="*" element={<NotFoundPage />} />
            </Route>
          </Routes>
        </ToastProvider>
      </GamesProvider>
    </BrowserRouter>
  );
}
