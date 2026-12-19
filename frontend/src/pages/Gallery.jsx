import { useEffect, useMemo, useRef, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { Maximize2, Star } from 'lucide-react';
import { api, isAbortError } from '../lib/api';
import { useGames } from '../context/GamesContext';
import { getGame } from '../data/games';
import { usePageTitle } from '../lib/hooks';
import SmartImage from '../components/SmartImage';
import Lightbox from '../components/Lightbox';
import Skeleton from '../components/Skeleton';
import { EmptyState, ErrorState } from '../components/States';

const SKELETON_RATIOS = ['4 / 3', '3 / 4', '4 / 3', '3 / 4', '3 / 4', '4 / 3', '4 / 3', '3 / 4', '3 / 4', '4 / 3', '3 / 4', '4 / 3'];

export default function GalleryPage() {
  usePageTitle('The Wall — Visual archive');
  const { games } = useGames();
  const [searchParams, setSearchParams] = useSearchParams();

  const game = searchParams.get('game') || '';
  const imageParam = searchParams.get('image');

  const [state, setState] = useState({ status: 'loading', items: [], total: 0, error: null });
  const [reloadTick, setReloadTick] = useState(0);
  const [lightboxIndex, setLightboxIndex] = useState(-1);

  useEffect(() => {
    const controller = new AbortController();
    setState((prev) => ({ ...prev, status: 'loading', error: null }));
    api
      .getGallery(game ? { game } : {}, { signal: controller.signal })
      .then((data) => {
        const items = Array.isArray(data?.items) ? data.items : [];
        setState({
          status: 'ready',
          items,
          total: typeof data?.total === 'number' ? data.total : items.length,
          error: null,
        });
      })
      .catch((err) => {
        if (isAbortError(err)) return;
        setState({ status: 'error', items: [], total: 0, error: err });
      });
    return () => controller.abort();
  }, [game, reloadTick]);

  // Deep link from the home page: /gallery?image=<id> opens the lightbox once.
  // (Handled via a ref so closing the lightbox can never re-trigger it while
  // the URL update is still settling.)
  const deepLinkHandled = useRef(false);
  useEffect(() => {
    if (state.status !== 'ready' || deepLinkHandled.current) return;
    deepLinkHandled.current = true;
    if (imageParam === null || imageParam === '') return;
    const idx = state.items.findIndex((it) => String(it.id) === String(imageParam));
    if (idx >= 0) {
      setLightboxIndex(idx);
    } else {
      const next = new URLSearchParams(searchParams);
      next.delete('image');
      setSearchParams(next, { replace: true });
    }
  }, [state.status, state.items, imageParam, searchParams, setSearchParams]);

  const activeGame = useMemo(() => games.find((g) => g.id === game) || null, [games, game]);

  function updateGame(id) {
    const next = new URLSearchParams(searchParams);
    next.delete('image');
    if (id) next.set('game', id);
    else next.delete('game');
    setSearchParams(next);
  }

  function syncImageParam(index) {
    const item = state.items[index];
    if (!item || item.id == null) return;
    const next = new URLSearchParams(searchParams);
    next.set('image', String(item.id));
    setSearchParams(next, { replace: true });
  }

  function openAt(index) {
    setLightboxIndex(index);
    syncImageParam(index);
  }

  function closeLightbox() {
    setLightboxIndex(-1);
    const next = new URLSearchParams(searchParams);
    next.delete('image');
    setSearchParams(next, { replace: true });
  }

  function navigateLightbox(nextIndex) {
    setLightboxIndex(nextIndex);
    syncImageParam(nextIndex);
  }

  return (
    <div className="wall-page">
      <header className="wall-head">
        <div className="container">
          <div className="wall-head__top">
            <p className="eyebrow">
              <span className="wall-head__dash" aria-hidden="true" />
              The Wall · Visual archive
            </p>
            <p className="wall-head__meta">Hanging by the NECTAR hive</p>
          </div>
          <div className="wall-head__main">
            <h1 className="wall-head__title">
              The <em>Wall</em>
            </h1>
            <div className="wall-head__aside">
              <p className="wall-head__note">
                Key art, skies and quiet corners from the five worlds we cover. Every piece belongs to
                its maker — follow the source link on each image back to the original publisher.
              </p>
              <p className="wall-head__ownership">
                Artwork © Kuro Games and HoYoverse. NECTAR is an unofficial fan journal and claims no
                ownership of the art shown here.
              </p>
            </div>
          </div>
        </div>
      </header>

      <div className="container">
        <div className="wall-toolbar">
          <div className="chips" role="group" aria-label="Filter artwork by world">
            <button
              type="button"
              className={`chip ${!game ? 'is-active' : ''}`}
              aria-pressed={!game}
              onClick={() => updateGame('')}
            >
              All worlds
            </button>
            {games.map((g) => (
              <button
                key={g.id}
                type="button"
                className={`chip ${game === g.id ? 'is-active' : ''}`}
                aria-pressed={game === g.id}
                style={{ '--accent': g.color }}
                onClick={() => updateGame(game === g.id ? '' : g.id)}
              >
                <i className="chip__dot" aria-hidden="true" />
                {g.shortName}
              </button>
            ))}
          </div>
          <p className="wall-toolbar__count" aria-live="polite">
            {state.status === 'loading' ? (
              'Hanging artwork…'
            ) : state.status === 'error' ? (
              '—'
            ) : (
              <>
                <strong>{state.total}</strong> {state.total === 1 ? 'work' : 'works'}
                {activeGame ? ` · ${activeGame.shortName}` : ''}
              </>
            )}
          </p>
        </div>

        {state.status === 'loading' ? (
          <div className="wall-grid wall-grid--loading" aria-busy="true" aria-label="Loading artwork">
            {SKELETON_RATIOS.map((ratio, i) => (
              <Skeleton key={i} className="sk-wall" style={{ aspectRatio: ratio }} />
            ))}
          </div>
        ) : state.status === 'error' ? (
          <ErrorState
            title="The wall is out of reach"
            message={state.error?.message || 'We could not load the visual archive just now.'}
            onRetry={() => setReloadTick((t) => t + 1)}
            retryLabel="Reload the wall"
          />
        ) : state.items.length === 0 ? (
          <EmptyState
            title="No artwork pinned here yet"
            message={
              game
                ? 'Nothing is hanging under this world right now. Try another wall.'
                : 'The curators are still choosing pieces. Check back soon.'
            }
            action={
              game ? (
                <button type="button" className="btn btn--ink" onClick={() => updateGame('')}>
                  Show all artwork
                </button>
              ) : null
            }
          />
        ) : (
          <div className="wall-grid">
            {state.items.map((item, index) => {
              const g = getGame(item.game);
              const portrait = item.orientation === 'portrait';
              return (
                <button
                  key={item.id ?? item.src}
                  type="button"
                  className={`wall-card ${portrait ? 'wall-card--portrait' : 'wall-card--landscape'}`}
                  onClick={() => openAt(index)}
                  aria-label={`Open image: ${item.title}${item.game ? ` — ${g.shortName}` : ''}`}
                >
                  <span className="wall-card__media">
                    <SmartImage
                      src={item.src}
                      alt={item.caption || item.title}
                      game={item.game}
                      position={portrait ? 'center 28%' : 'center 45%'}
                    />
                  </span>
                  {item.featured ? (
                    <span className="wall-card__featured">
                      <Star size={10} fill="currentColor" aria-hidden="true" /> Featured
                    </span>
                  ) : null}
                  <span className="wall-card__overlay">
                    <span className="wall-card__text">
                      <span className="wall-card__title">{item.title}</span>
                      <span className="wall-card__game">
                        <i style={{ background: g.color }} aria-hidden="true" />
                        {g.shortName}
                      </span>
                    </span>
                    <span className="wall-card__zoom" aria-hidden="true">
                      <Maximize2 size={15} />
                    </span>
                  </span>
                </button>
              );
            })}
          </div>
        )}
      </div>

      {lightboxIndex >= 0 && state.items[lightboxIndex] ? (
        <Lightbox
          items={state.items}
          index={lightboxIndex}
          onClose={closeLightbox}
          onIndexChange={navigateLightbox}
        />
      ) : null}
    </div>
  );
}
