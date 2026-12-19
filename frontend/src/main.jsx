import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';

import '@fontsource-variable/fraunces/full.css';
import '@fontsource-variable/fraunces/full-italic.css';
import '@fontsource-variable/manrope/index.css';
import '@fontsource-variable/jetbrains-mono/index.css';

import './styles/tokens.css';
import './styles/base.css';
import './styles/components.css';
import './styles/markdown.css';
import './styles/home.css';
import './styles/journal.css';
import './styles/article.css';
import './styles/gallery.css';
import './styles/studio.css';
import './styles/notfound.css';

import App from './App.jsx';

createRoot(document.getElementById('root')).render(
  <StrictMode>
    <App />
  </StrictMode>
);
