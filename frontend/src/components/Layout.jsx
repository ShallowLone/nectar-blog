import { useEffect, useState } from 'react';
import { Outlet } from 'react-router-dom';
import Ticker from './Ticker';
import Header from './Header';
import Footer from './Footer';
import SearchOverlay from './SearchOverlay';
import ScrollToTop from './ScrollToTop';

function isTypingTarget(target) {
  if (!target || !(target instanceof Element)) return false;
  const tag = target.tagName;
  return (
    tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || target.isContentEditable === true
  );
}

export default function Layout() {
  const [searchOpen, setSearchOpen] = useState(false);

  useEffect(() => {
    function onKeyDown(event) {
      if (event.defaultPrevented) return;
      const key = event.key;
      const mod = event.metaKey || event.ctrlKey;
      if (mod && !event.altKey && (key === 'k' || key === 'K')) {
        event.preventDefault();
        setSearchOpen(true);
        return;
      }
      if (key === '/' && !mod && !event.altKey && !isTypingTarget(event.target)) {
        event.preventDefault();
        setSearchOpen(true);
      }
    }
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, []);

  return (
    <div className="site">
      <a className="skip-link" href="#main">
        Skip to content
      </a>
      <ScrollToTop />
      <Ticker />
      <Header onOpenSearch={() => setSearchOpen(true)} />
      <main id="main" className="site-main" tabIndex={-1}>
        <Outlet />
      </main>
      <Footer />
      {searchOpen ? <SearchOverlay onClose={() => setSearchOpen(false)} /> : null}
    </div>
  );
}
