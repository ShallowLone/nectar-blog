import { useEffect, useRef, useState } from 'react';
import { Link, NavLink, useLocation } from 'react-router-dom';
import { Search, Menu, X, ArrowRight, ArrowUpRight } from 'lucide-react';
import Logo from './Logo';
import { useGames } from '../context/GamesContext';
import { useDialog } from '../lib/hooks';
import { scrollToId } from '../lib/scroll';

const NAV = [
  { to: '/journal', label: 'Journal', index: '01' },
  { to: '/#worlds', label: 'Worlds', index: '02', section: 'worlds' },
  { to: '/gallery', label: 'Gallery', index: '03' },
  { to: '/studio', label: 'Studio', index: '04' },
];

function MobileMenu({ onClose, onOpenSearch }) {
  const closeRef = useRef(null);
  const containerRef = useDialog(onClose, closeRef);
  const location = useLocation();
  const { games } = useGames();

  function handleSection(e, id) {
    if (location.pathname === '/' && location.hash === `#${id}`) {
      // Already on that hash — re-scroll manually, otherwise Link is a no-op.
      e.preventDefault();
      onClose();
      window.setTimeout(() => scrollToId(id), 40);
    } else {
      // Let the Link navigate; ScrollToTop smooth-scrolls same-page hashes.
      onClose();
    }
  }

  return (
    <div
      className="mobile-menu"
      role="dialog"
      aria-modal="true"
      aria-label="Site menu"
      ref={containerRef}
      tabIndex={-1}
    >
      <div className="mobile-menu__top container">
        <Logo />
        <button
          ref={closeRef}
          type="button"
          className="icon-btn"
          onClick={onClose}
          aria-label="Close menu"
        >
          <X size={24} aria-hidden="true" />
        </button>
      </div>

      <nav className="mobile-menu__nav container" aria-label="Mobile primary">
        {NAV.map((item) =>
          item.section ? (
            <Link
              key={item.to}
              to={item.to}
              className="mobile-menu__link"
              onClick={(e) => handleSection(e, item.section)}
            >
              <span className="mobile-menu__num">{item.index}</span>
              <span className="mobile-menu__label">{item.label}</span>
              <ArrowUpRight size={24} aria-hidden="true" />
            </Link>
          ) : (
            <NavLink
              key={item.to}
              to={item.to}
              className={({ isActive }) => `mobile-menu__link ${isActive ? 'is-active' : ''}`}
              onClick={onClose}
            >
              <span className="mobile-menu__num">{item.index}</span>
              <span className="mobile-menu__label">{item.label}</span>
              <ArrowUpRight size={24} aria-hidden="true" />
            </NavLink>
          )
        )}
      </nav>

      <div className="mobile-menu__extra container">
        <div className="mobile-menu__cta">
          <button
            type="button"
            className="btn btn--ghost"
            onClick={() => {
              onClose();
              window.setTimeout(() => onOpenSearch(), 40);
            }}
          >
            <Search size={16} aria-hidden="true" /> Search
          </button>
          <Link
            to="/#newsletter"
            className="btn btn--ink"
            onClick={(e) => handleSection(e, 'newsletter')}
          >
            Join the hive <ArrowRight size={16} aria-hidden="true" />
          </Link>
        </div>
        <div className="mobile-menu__worlds">
          <span className="eyebrow">The worlds</span>
          <div className="mobile-menu__world-links">
            {games.map((g) => (
              <Link
                key={g.id}
                to={`/journal?game=${g.id}`}
                className="mobile-world-link"
                style={{ '--accent': g.color }}
                onClick={onClose}
              >
                <i aria-hidden="true" />
                {g.shortName}
              </Link>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}

export default function Header({ onOpenSearch }) {
  const location = useLocation();
  const [scrolled, setScrolled] = useState(false);
  const [menuOpen, setMenuOpen] = useState(false);
  const burgerRef = useRef(null);

  useEffect(() => {
    const onScroll = () => setScrolled(window.scrollY > 10);
    onScroll();
    window.addEventListener('scroll', onScroll, { passive: true });
    return () => window.removeEventListener('scroll', onScroll);
  }, []);

  useEffect(() => {
    setMenuOpen(false);
  }, [location.pathname, location.search, location.hash]);

  function handleSectionLink(event, id) {
    if (location.pathname === '/' && location.hash === `#${id}`) {
      event.preventDefault();
      scrollToId(id);
    }
  }

  return (
    <>
      <header className={`site-header ${scrolled || menuOpen ? 'is-solid' : ''}`}>
        <div className="container site-header__inner">
          <Logo />

          <nav className="site-nav" aria-label="Primary">
            <NavLink
              to="/journal"
              className={({ isActive }) => `nav-link ${isActive ? 'is-active' : ''}`}
            >
              Journal
            </NavLink>
            <Link
              to="/#worlds"
              className={`nav-link ${location.pathname === '/' && location.hash === '#worlds' ? 'is-active' : ''}`}
              onClick={(e) => handleSectionLink(e, 'worlds')}
            >
              Worlds
            </Link>
            <NavLink
              to="/gallery"
              className={({ isActive }) => `nav-link ${isActive ? 'is-active' : ''}`}
            >
              Gallery
            </NavLink>
            <NavLink
              to="/studio"
              className={({ isActive }) => `nav-link ${isActive ? 'is-active' : ''}`}
            >
              Studio
            </NavLink>
          </nav>

          <div className="site-header__actions">
            <button
              type="button"
              className="search-trigger"
              onClick={onOpenSearch}
              aria-label="Search dispatches"
              aria-haspopup="dialog"
            >
              <Search size={17} aria-hidden="true" />
              <span className="search-trigger__label">Search</span>
              <kbd className="search-trigger__kbd" aria-hidden="true">
                /
              </kbd>
            </button>
            <Link
              to="/#newsletter"
              className="btn btn--ink btn--sm header-join"
              onClick={(e) => handleSectionLink(e, 'newsletter')}
            >
              Join the hive <ArrowUpRight size={14} aria-hidden="true" />
            </Link>
            <button
              ref={burgerRef}
              type="button"
              className="icon-btn burger"
              aria-label="Open menu"
              aria-expanded={menuOpen}
              aria-controls="site-mobile-menu"
              onClick={() => setMenuOpen((v) => !v)}
            >
              <Menu size={24} aria-hidden="true" />
            </button>
          </div>
        </div>
      </header>

      {menuOpen ? (
        <div id="site-mobile-menu">
          <MobileMenu onClose={() => setMenuOpen(false)} onOpenSearch={onOpenSearch} />
        </div>
      ) : null}
    </>
  );
}
