import { useEffect, useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { ArrowRight } from 'lucide-react';
import { api, isAbortError } from '../lib/api';
import { useGames } from '../context/GamesContext';
import { gameCover, getGame } from '../data/games';
import { usePageTitle } from '../lib/hooks';
import { formatDate, ISSUE, pad2 } from '../lib/format';
import SmartImage from '../components/SmartImage';
import GamePill from '../components/GamePill';
import Monogram from '../components/Monogram';
import PostCard from '../components/PostCard';
import SectionHead from '../components/SectionHead';
import NewsletterForm from '../components/NewsletterForm';
import Reveal from '../components/Reveal';
import Skeleton, { PostCardSkeleton } from '../components/Skeleton';
import { EmptyState, ErrorState } from '../components/States';
import { HiveMark, HoneycombField, FlightTrail, HexGlyph } from '../components/Motifs';

const BENTO_LIMIT = 7;

function HomeSkeleton() {
  return (
    <div className="home-page" aria-busy="true" aria-label="Loading the latest issue">
      <section className="hero container">
        <div className="hero__grid">
          <div className="hero-card hero-card--skeleton">
            <Skeleton dark className="sk-fill" />
          </div>
          <div className="hero-rail">
            <div className="buzz buzz--skeleton">
              {[0, 1, 2, 3].map((i) => (
                <PostCardSkeleton key={i} variant="compact" />
              ))}
            </div>
            <Skeleton dark className="sk-note" />
          </div>
        </div>
      </section>
      <section className="section container">
        <Skeleton style={{ width: 220, height: 12 }} />
        <Skeleton style={{ width: '46%', height: 48, marginTop: 18 }} />
        <div className="worlds__grid worlds__grid--skeleton">
          {[0, 1, 2, 3, 4].map((i) => (
            <Skeleton key={i} className="sk-world" />
          ))}
        </div>
      </section>
      <section className="section container">
        <Skeleton style={{ width: 240, height: 12 }} />
        <Skeleton style={{ width: '38%', height: 48, marginTop: 18, marginBottom: 30 }} />
        <div className="bento">
          <PostCardSkeleton variant="wide" />
          <PostCardSkeleton />
          <PostCardSkeleton />
          <PostCardSkeleton />
        </div>
      </section>
    </div>
  );
}

export default function HomePage() {
  usePageTitle('Field notes from the worlds we get lost in');
  const { games } = useGames();

  const [home, setHome] = useState({
    status: 'loading',
    latest: [],
    popular: [],
    wall: [],
    error: null,
  });
  const [reloadTick, setReloadTick] = useState(0);

  const [dispatchGame, setDispatchGame] = useState('all');
  const [dispatchState, setDispatchState] = useState({ status: 'idle', items: [], error: null });
  const [dispatchTick, setDispatchTick] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    setHome((prev) => ({ ...prev, status: 'loading', error: null }));
    Promise.all([
      api.getPosts({ sort: 'latest', limit: 9 }, { signal: controller.signal }),
      api.getPosts({ sort: 'popular', limit: 4 }, { signal: controller.signal }),
      api.getGallery({ featured: 'true' }, { signal: controller.signal }),
    ])
      .then(([latest, popular, wall]) => {
        setHome({
          status: 'ready',
          latest: Array.isArray(latest?.items) ? latest.items : [],
          popular: Array.isArray(popular?.items) ? popular.items : [],
          wall: Array.isArray(wall?.items) ? wall.items : [],
          error: null,
        });
      })
      .catch((err) => {
        if (isAbortError(err)) return;
        setHome((prev) => ({ ...prev, status: 'error', error: err }));
      });
    return () => controller.abort();
  }, [reloadTick]);

  useEffect(() => {
    if (dispatchGame === 'all') return undefined;
    const controller = new AbortController();
    setDispatchState({ status: 'loading', items: [], error: null });
    api
      .getPosts({ game: dispatchGame, sort: 'latest', limit: 8 }, { signal: controller.signal })
      .then((data) => {
        setDispatchState({
          status: 'ready',
          items: Array.isArray(data?.items) ? data.items : [],
          error: null,
        });
      })
      .catch((err) => {
        if (isAbortError(err)) return;
        setDispatchState({ status: 'error', items: [], error: err });
      });
    return () => controller.abort();
  }, [dispatchGame, dispatchTick]);

  const hero = useMemo(() => {
    const list = home.latest || [];
    return list.find((p) => p.featured) || list[0] || null;
  }, [home.latest]);

  const isAllDispatches = dispatchGame === 'all';

  const dispatchItems = useMemo(() => {
    if (dispatchGame === 'all') {
      return home.latest.filter((p) => p.slug !== hero?.slug).slice(0, BENTO_LIMIT);
    }
    if (dispatchState.status !== 'ready') return [];
    return dispatchState.items.filter((p) => p.slug !== hero?.slug).slice(0, BENTO_LIMIT);
  }, [dispatchGame, dispatchState, home.latest, hero]);

  const wallItems = (home.wall || []).slice(0, 6);

  if (home.status === 'loading') return <HomeSkeleton />;

  if (home.status === 'error') {
    return (
      <div className="home-page">
        <div className="container home-error">
          <h1 className="sr-only">NECTAR — Field notes from the worlds we get lost in</h1>
          <ErrorState
            title="The hive is quiet right now"
            message={home.error?.message || 'We could not load the latest issue. Check your connection and try again.'}
            onRetry={() => setReloadTick((t) => t + 1)}
            retryLabel="Reload the issue"
          />
        </div>
      </div>
    );
  }

  if (!hero) {
    return (
      <div className="home-page">
        <div className="container home-error">
          <h1 className="sr-only">NECTAR — Field notes from the worlds we get lost in</h1>
          <EmptyState
            title="The first issue is still being written"
            message="There are no dispatches yet. Check back soon — or subscribe below and we will tell you when the presses roll."
            action={
              <Link to="/#newsletter" className="btn btn--ink">
                Join the hive <ArrowRight size={15} aria-hidden="true" />
              </Link>
            }
          />
          <div className="newsletter-section" id="newsletter" style={{ marginTop: 48 }}>
            <NewsletterPanel />
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="home-page">
      {/* ------------------------------ Hero ------------------------------ */}
      <section className="hero container" aria-label="Cover story and most read">
        <div className="hero__grid">
          <article className="hero-card">
            <div className="hero-card__media">
              <SmartImage
                src={hero.cover}
                alt={hero.coverAlt || hero.title}
                game={hero.game}
                eager
                position="center 32%"
              />
            </div>
            <div className="hero-card__scrim" aria-hidden="true" />
            <div className="hero-card__content">
              <div className="hero-card__eyebrow">
                <GamePill game={hero.game} tone="dark" />
                <span className="hero-card__kicker">Cover Story</span>
                <span className="hero-card__issue">Issue {ISSUE.number}</span>
              </div>
              <h1 className="hero-card__title">
                <Link to={`/journal/${hero.slug}`} className="hero-card__link">
                  {hero.title}
                </Link>
              </h1>
              <p className="hero-card__excerpt">{hero.excerpt}</p>
              <div className="hero-card__foot">
                <div className="hero-card__byline">
                  <Monogram name={hero.author} size="md" tone="light" />
                  <div className="hero-card__byline-text">
                    <span className="hero-card__author">{hero.author}</span>
                    <span className="hero-card__meta">
                      {hero.authorRole} · {hero.readTime} min read · {formatDate(hero.createdAt)}
                    </span>
                  </div>
                </div>
                <span className="hero-card__cta" aria-hidden="true">
                  Read the story
                  <span className="hero-card__cta-circle">
                    <ArrowRight size={18} />
                  </span>
                </span>
              </div>
            </div>
          </article>

          <aside className="hero-rail" aria-label="The Hive Buzz and editor's note">
            <section className="buzz" aria-label="The Hive Buzz — most read dispatches">
              <div className="buzz__head">
                <h2 className="buzz__title">The Hive Buzz</h2>
                <span className="buzz__meta">Most read · {pad2(home.popular.length)}</span>
              </div>
              {home.popular.length ? (
                <ol className="buzz__list">
                  {home.popular.map((post, i) => (
                    <li key={post.id ?? post.slug}>
                      <PostCard post={post} variant="compact" index={i + 1} />
                    </li>
                  ))}
                </ol>
              ) : (
                <p className="buzz__empty">The buzz is still warming up.</p>
              )}
            </section>

            <div className="rail-trail" aria-hidden="true">
              <FlightTrail className="rail-trail__svg" />
              <p className="rail-trail__note">Twelve dispatches · Five worlds · One swarm</p>
            </div>

            <div className="editor-note">
              <HoneycombField className="editor-note__pattern" />
              <div className="editor-note__top">
                <HiveMark size={62} tone="light" />
                <p className="eyebrow editor-note__eyebrow">Editor's note</p>
              </div>
              <p className="editor-note__text">
                Winter is for long nights and longer worlds. This issue is about the quiet machinery
                beneath the spectacle — the tenderness buried in Gray Raven's snow, the salt-worn calm
                of WuWa, the neon ache of Penacony.
              </p>
              <p className="editor-note__sign">— Mira Voss, Editor-at-Large</p>
            </div>
          </aside>
        </div>
      </section>

      {/* ----------------------------- Worlds ----------------------------- */}
      <section className="section worlds" id="worlds" aria-label="The five worlds">
        <div className="container">
          <Reveal>
            <SectionHead
              index="01"
              eyebrow="The Worlds"
              title={
                <>
                  Five worlds, <em>one swarm.</em>
                </>
              }
              description="From the snowbound towers of Babylonia to the late-night corners of New Eridu — pick a world and wander in."
            />
          </Reveal>
          <Reveal className="worlds__rail">
            <div className="worlds__grid">
              {games.map((g, i) => (
                <Link
                  key={g.id}
                  to={`/journal?game=${g.id}`}
                  className="world-tile"
                  style={{ '--accent': g.color }}
                >
                  <div className="world-tile__media">
                    <SmartImage src={gameCover(g.id)} alt={`${g.name} artwork`} game={g.id} />
                  </div>
                  <div className="world-tile__scrim" aria-hidden="true" />
                  <div className="world-tile__top">
                    <span className="world-tile__index">{pad2(i + 1)}</span>
                    <span className="world-tile__count">
                      {typeof g.postCount === 'number'
                        ? `${g.postCount} ${g.postCount === 1 ? 'dispatch' : 'dispatches'}`
                        : 'Dispatches'}
                    </span>
                  </div>
                  <div className="world-tile__body">
                    <span className="world-tile__studio">
                      {g.studio} · {g.year}
                    </span>
                    <h3 className="world-tile__name">{g.shortName}</h3>
                    <p className="world-tile__full">{g.name}</p>
                    <span className="world-tile__cta">
                      Enter the world
                      <span className="world-tile__arrow">
                        <ArrowRight size={14} aria-hidden="true" />
                      </span>
                    </span>
                  </div>
                </Link>
              ))}
            </div>
          </Reveal>
        </div>
      </section>

      {/* -------------------------- Latest dispatches -------------------------- */}
      <section className="section dispatches" aria-label="Latest dispatches">
        <div className="container">
          <Reveal>
            <SectionHead
              index="02"
              eyebrow="Fresh from the hive"
              title={
                <>
                  Latest <em>dispatches.</em>
                </>
              }
            />
            <div className="chips dispatches__chips" role="group" aria-label="Filter dispatches by world">
              <button
                type="button"
                className={`chip ${dispatchGame === 'all' ? 'is-active' : ''}`}
                aria-pressed={dispatchGame === 'all'}
                onClick={() => setDispatchGame('all')}
              >
                All
              </button>
              {games.map((g) => (
                <button
                  key={g.id}
                  type="button"
                  className={`chip ${dispatchGame === g.id ? 'is-active' : ''}`}
                  aria-pressed={dispatchGame === g.id}
                  onClick={() => setDispatchGame(g.id)}
                  style={{ '--accent': g.color }}
                >
                  <i className="chip__dot" aria-hidden="true" />
                  {g.shortName}
                </button>
              ))}
            </div>
          </Reveal>

          <Reveal>
            {!isAllDispatches && dispatchState.status === 'loading' ? (
              <div className="bento" aria-busy="true" aria-label="Loading dispatches">
                <PostCardSkeleton />
                <PostCardSkeleton />
                <PostCardSkeleton />
              </div>
            ) : null}

            {!isAllDispatches && dispatchState.status === 'error' ? (
              <ErrorState
                compact
                title="Those dispatches are out of reach"
                message={dispatchState.error?.message || 'Please try loading this world again.'}
                onRetry={() => setDispatchTick((t) => t + 1)}
              />
            ) : null}

            {isAllDispatches && dispatchItems.length === 0 ? (
              <EmptyState
                mark={false}
                title="No dispatches yet"
                message="The presses are rolling. Check the full journal soon."
                action={
                  <Link to="/journal" className="btn btn--ink btn--sm">
                    Open the journal
                  </Link>
                }
              />
            ) : null}

            {!isAllDispatches && dispatchState.status === 'ready' && dispatchItems.length === 0 ? (
              <EmptyState
                mark={false}
                title="Nothing filed under this world yet"
                message="The hive is still writing about it. Try another world in the meantime."
                action={
                  <button type="button" className="btn btn--ghost btn--sm" onClick={() => setDispatchGame('all')}>
                    Show all dispatches
                  </button>
                }
              />
            ) : null}

            {isAllDispatches && dispatchItems.length > 0 ? (
              <div className="bento">
                {dispatchItems.map((post, i) => (
                  <PostCard
                    key={post.id ?? post.slug}
                    post={post}
                    variant={i === 0 ? 'wide' : 'vertical'}
                    showExcerpt
                  />
                ))}
                <Link to="/journal" className="bento__promo">
                  <HoneycombField className="bento__promo-pattern" />
                  <HiveMark size={60} tone="light" />
                  <div className="bento__promo-copy">
                    <p className="eyebrow">The full journal</p>
                    <p className="bento__promo-title">There is more where this came from.</p>
                  </div>
                  <span className="bento__promo-link">
                    Open the full journal
                    <span className="bento__promo-arrow">
                      <ArrowRight size={16} aria-hidden="true" />
                    </span>
                  </span>
                </Link>
              </div>
            ) : null}

            {!isAllDispatches && dispatchState.status === 'ready' && dispatchItems.length > 0 ? (
              <div className="bento bento--filtered">
                {dispatchItems.map((post) => (
                  <PostCard key={post.id ?? post.slug} post={post} variant="vertical" showExcerpt />
                ))}
              </div>
            ) : null}
          </Reveal>
        </div>
      </section>

      {/* ----------------------------- Interlude ----------------------------- */}
      <section className="interlude" aria-label="A note from the editors">
        <div className="interlude__bg" aria-hidden="true">
          <SmartImage src="/images/gallery/wuwa-world.jpg" alt="" game="wuwa" />
        </div>
        <div className="interlude__scrim" aria-hidden="true" />
        <HoneycombField className="interlude__pattern" />
        <Reveal className="container interlude__content">
          <p className="interlude__eyebrow">
            <span className="interlude__line" aria-hidden="true" />
            <HexGlyph size={9} />
            From the editors
            <span className="interlude__line" aria-hidden="true" />
          </p>
          <blockquote className="interlude__quote">
            “We keep returning to these worlds not because they let us escape our own, but because they
            hand us <em>better words</em> for it.”
          </blockquote>
          <p className="interlude__byline">
            The NECTAR editors · Issue {ISSUE.number} — {ISSUE.name}
          </p>
        </Reveal>
      </section>

      {/* ---------------------------- The Wall ---------------------------- */}
      <section className="section wall-preview" aria-label="The Wall — visual archive preview">
        <div className="container">
          <Reveal>
            <SectionHead
              index="03"
              eyebrow="The Wall"
              title={
                <>
                  Art we couldn't <em>stop looking at.</em>
                </>
              }
              description="A rotating wall of key art, skies and quiet corners from the five worlds we cover."
              action={
                <Link to="/gallery" className="link-arrow">
                  Enter the visual archive <ArrowRight size={15} aria-hidden="true" />
                </Link>
              }
            />
          </Reveal>
        </div>

        {wallItems.length ? (
          <Reveal className="wall-strip-wrap">
            <div className="container">
              <div className="wall-strip">
                {wallItems.map((item, i) => {
                  const g = getGame(item.game);
                  return (
                    <Link
                      key={item.id ?? item.src}
                      to={item.id != null ? `/gallery?image=${item.id}` : '/gallery'}
                      className="wall-strip__item"
                      style={{ '--accent': g.color }}
                      aria-label={`${item.title} — open in The Wall`}
                    >
                      <SmartImage src={item.src} alt={item.caption || item.title} game={item.game} />
                      <span className="wall-strip__overlay">
                        <span className="wall-strip__index">{pad2(i + 1)}</span>
                        <span className="wall-strip__title">{item.title}</span>
                        <span className="wall-strip__game">{g.shortName}</span>
                      </span>
                    </Link>
                  );
                })}
              </div>
            </div>
          </Reveal>
        ) : (
          <div className="container">
            <EmptyState
              mark={false}
              title="The wall is being hung"
              message="Featured artwork will appear here as soon as the curators pin it up."
              action={
                <Link to="/gallery" className="btn btn--ghost btn--sm">
                  Visit The Wall
                </Link>
              }
            />
          </div>
        )}
      </section>

      {/* ---------------------------- Newsletter ---------------------------- */}
      <section className="newsletter-section" id="newsletter" aria-label="The NECTAR letter">
        <div className="container">
          <Reveal>
            <div className="newsletter-panel">
              <div className="newsletter-panel__left">
                <HoneycombField className="newsletter-panel__pattern" />
                <FlightTrail className="newsletter-panel__trail" />
                <p className="eyebrow newsletter-panel__eyebrow">
                  <HexGlyph size={9} /> The NECTAR Letter
                </p>
                <h2 className="newsletter-panel__title">
                  A letter worth <em>opening.</em>
                </h2>
                <p className="newsletter-panel__copy">
                  One email per issue. New dispatches, gallery drops and the occasional love letter to a
                  fictional city — written by the editors, sealed with honey.
                </p>
                <ul className="newsletter-panel__perks">
                  <li>
                    <HexGlyph size={8} /> One letter per issue, never more
                  </li>
                  <li>
                    <HexGlyph size={8} /> Unsubscribe with a single click
                  </li>
                  <li>
                    <HexGlyph size={8} /> No noise, no spam — ever
                  </li>
                </ul>
              </div>
              <div className="newsletter-panel__right">
                <p className="newsletter-panel__form-eyebrow">Join the hive</p>
                <h3 className="newsletter-panel__form-title">The next dispatch lands in your inbox.</h3>
                <NewsletterForm variant="panel" idPrefix="home-newsletter" />
                <p className="newsletter-panel__meta">
                  Issue {ISSUE.number} · {ISSUE.name} · Free
                </p>
              </div>
            </div>
          </Reveal>
        </div>
      </section>
    </div>
  );
}

function NewsletterPanel() {
  return (
    <div className="newsletter-panel">
      <div className="newsletter-panel__left">
        <HoneycombField className="newsletter-panel__pattern" />
        <p className="eyebrow newsletter-panel__eyebrow">
          <HexGlyph size={9} /> The NECTAR Letter
        </p>
        <h2 className="newsletter-panel__title">
          A letter worth <em>opening.</em>
        </h2>
        <p className="newsletter-panel__copy">
          One email per issue. New dispatches, gallery drops and the occasional love letter to a
          fictional city.
        </p>
      </div>
      <div className="newsletter-panel__right">
        <p className="newsletter-panel__form-eyebrow">Join the hive</p>
        <NewsletterForm variant="panel" idPrefix="home-newsletter-empty" />
      </div>
    </div>
  );
}
