import { Link } from 'react-router-dom';
import { ArrowUp } from 'lucide-react';
import Logo from './Logo';
import NewsletterForm from './NewsletterForm';
import { HexGlyph } from './Motifs';
import { useGames } from '../context/GamesContext';
import { useScrollTop } from '../lib/hooks';
import { ISSUE } from '../lib/format';

export default function Footer() {
  const { games } = useGames();
  const scrollTop = useScrollTop();

  return (
    <footer className="site-footer" role="contentinfo">
      <div className="container">
        <div className="site-footer__top">
          <div className="site-footer__brand">
            <Logo tone="light" size="lg" asLink={false} />
            <p className="site-footer__tagline">
              Field notes from the worlds we get lost in. An independent, fan-made journal for people
              who keep logging back in.
            </p>
            <div className="site-footer__news">
              <p className="site-footer__news-title">
                <HexGlyph size={9} /> The NECTAR letter
              </p>
              <NewsletterForm variant="dark" idPrefix="footer-newsletter" />
            </div>
          </div>

          <div className="site-footer__cols">
            <div className="site-footer__col">
              <h3 className="site-footer__col-title">The worlds</h3>
              <ul className="site-footer__list">
                {games.map((g) => (
                  <li key={g.id}>
                    <Link
                      to={`/journal?game=${g.id}`}
                      className="footer-link"
                      style={{ '--accent': g.color }}
                    >
                      <i className="footer-link__dot" aria-hidden="true" />
                      {g.name}
                    </Link>
                  </li>
                ))}
              </ul>
            </div>

            <div className="site-footer__col">
              <h3 className="site-footer__col-title">Departments</h3>
              <ul className="site-footer__list">
                <li>
                  <Link className="footer-link" to="/journal">
                    The Journal
                  </Link>
                </li>
                <li>
                  <Link className="footer-link" to="/gallery">
                    The Wall — visual archive
                  </Link>
                </li>
                <li>
                  <Link className="footer-link" to="/studio">
                    The Hive Studio
                  </Link>
                </li>
                <li>
                  <Link className="footer-link" to="/#worlds">
                    Worlds index
                  </Link>
                </li>
                <li>
                  <Link className="footer-link" to="/#newsletter">
                    Join the hive
                  </Link>
                </li>
              </ul>
            </div>

            <div className="site-footer__col site-footer__col--issue">
              <h3 className="site-footer__col-title">This issue</h3>
              <p className="site-footer__issue">
                Issue {ISSUE.number}
                <em>{ISSUE.name}</em>
              </p>
              <p className="site-footer__issue-meta">
                Twelve dispatches
                <br />
                Five worlds
                <br />
                {ISSUE.season}
              </p>
            </div>
          </div>
        </div>

        <div className="site-footer__wordmark" aria-hidden="true">
          NECTAR
        </div>

        <div className="site-footer__bottom">
          <p className="site-footer__credits">
            Fan-made editorial project. Game art © their respective publishers — Kuro Games, HoYoverse.
            NECTAR is unofficial and not affiliated with or endorsed by them.
          </p>
          <div className="site-footer__meta">
            <span>© 2026 NECTAR Field Journal</span>
            <button type="button" className="footer-top-btn" onClick={scrollTop}>
              Back to top <ArrowUp size={14} aria-hidden="true" />
            </button>
          </div>
        </div>
      </div>
    </footer>
  );
}
