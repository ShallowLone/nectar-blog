import { Link } from 'react-router-dom';
import { ArrowRight } from 'lucide-react';
import { usePageTitle } from '../lib/hooks';
import { HiveMark, HoneycombField } from '../components/Motifs';

export default function NotFoundPage() {
  usePageTitle('Page not found');
  return (
    <div className="notfound">
      <HoneycombField className="notfound__pattern" />
      <div className="container notfound__inner">
        <p className="notfound__code" aria-hidden="true">
          404
        </p>
        <div className="notfound__mark" aria-hidden="true">
          <HiveMark size={108} />
        </div>
        <p className="eyebrow">Error 404 — Off the map</p>
        <h1 className="notfound__title">
          Even bees get <em>lost sometimes.</em>
        </h1>
        <p className="notfound__text">
          This page has flown off the trail. The journal, the worlds and The Wall are all still right
          where you left them.
        </p>
        <div className="notfound__actions">
          <Link to="/" className="btn btn--ink">
            Back to the hive <ArrowRight size={15} aria-hidden="true" />
          </Link>
          <Link to="/journal" className="btn btn--ghost">
            Open the Journal
          </Link>
        </div>
        <div className="notfound__links">
          <span className="eyebrow">Or wander to</span>
          <div className="notfound__link-row">
            <Link to="/gallery" className="link-arrow">
              The Wall
            </Link>
            <Link to="/journal?game=pgr" className="link-arrow">
              Gray Raven
            </Link>
            <Link to="/studio" className="link-arrow">
              Studio
            </Link>
          </div>
        </div>
      </div>
    </div>
  );
}
