import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { ArrowDown, Loader2, Search, X } from 'lucide-react';
import { api, isAbortError } from '../lib/api';
import { useGames } from '../context/GamesContext';
import { usePageTitle } from '../lib/hooks';
import { ISSUE } from '../lib/format';
import PostCard from '../components/PostCard';
import { PostCardSkeleton } from '../components/Skeleton';
import { EmptyState, ErrorState, InlineError } from '../components/States';
import { HexGlyph } from '../components/Motifs';

const PAGE_SIZE = 9;

const SORTS = [
  { id: 'latest', label: 'Latest' },
  { id: 'popular', label: 'Most loved' },
  { id: 'quick', label: 'Quick reads' },
];

export default function JournalPage() {
  usePageTitle('The Journal');
  const { games } = useGames();
  const [searchParams, setSearchParams] = useSearchParams();
  const searchInputRef = useRef(null);

  const urlQ = searchParams.get('q') || '';
  const game = searchParams.get('game') || '';
  const sortRaw = searchParams.get('sort') || 'latest';
  const sort = SORTS.some((s) => s.id === sortRaw) ? sortRaw : 'latest';

  const [queryInput, setQueryInput] = useState(urlQ);
  const lastPushedQ = useRef(urlQ);

  const [state, setState] = useState({ items: [], total: 0, loading: true, error: null });
  const [loadingMore, setLoadingMore] = useState(false);
  const [moreError, setMoreError] = useState(null);
  const [reloadTick, setReloadTick] = useState(0);
  const moreController = useRef(null);

  // Keep the input in sync when the URL changes from outside (back/forward,
  // header links, etc.) without clobbering what the visitor is typing.
  useEffect(() => {
    if (urlQ === lastPushedQ.current) return;
    lastPushedQ.current = urlQ;
    setQueryInput(urlQ);
  }, [urlQ]);

  // Debounced search -> URL (?q=).
  useEffect(() => {
    const trimmed = queryInput.trim();
    if (trimmed === urlQ) return undefined;
    const timer = window.setTimeout(() => {
      lastPushedQ.current = trimmed;
      const next = new URLSearchParams(searchParams);
      if (trimmed) next.set('q', trimmed);
      else next.delete('q');
      setSearchParams(next, { replace: true });
    }, 300);
    return () => window.clearTimeout(timer);
  }, [queryInput, urlQ, searchParams, setSearchParams]);

  const filters = useMemo(
    () => ({ q: urlQ || undefined, game: game || undefined, sort }),
    [urlQ, game, sort]
  );

  // Main list fetch — aborts the previous request whenever filters change.
  useEffect(() => {
    const controller = new AbortController();
    if (moreController.current) {
      moreController.current.abort();
      moreController.current = null;
    }
    setLoadingMore(false);
    setMoreError(null);
    setState((prev) => ({ items: [], total: prev.total, loading: true, error: null }));

    api
      .getPosts({ ...filters, limit: PAGE_SIZE, offset: 0 }, { signal: controller.signal })
      .then((data) => {
        setState({
          items: Array.isArray(data?.items) ? data.items : [],
          total: typeof data?.total === 'number' ? data.total : 0,
          loading: false,
          error: null,
        });
      })
      .catch((err) => {
        if (isAbortError(err)) return;
        setState({ items: [], total: 0, loading: false, error: err });
      });

    return () => controller.abort();
  }, [filters, reloadTick]);

  useEffect(
    () => () => {
      if (moreController.current) moreController.current.abort();
    },
    []
  );

  const updateParam = useCallback(
    (key, value) => {
      const next = new URLSearchParams(searchParams);
      const drop = value === '' || value === null || value === undefined || (key === 'sort' && value === 'latest');
      if (drop) next.delete(key);
      else next.set(key, value);
      setSearchParams(next);
    },
    [searchParams, setSearchParams]
  );

  const clearQuery = useCallback(() => {
    setQueryInput('');
    lastPushedQ.current = '';
    const next = new URLSearchParams(searchParams);
    next.delete('q');
    setSearchParams(next, { replace: true });
    searchInputRef.current?.focus();
  }, [searchParams, setSearchParams]);

  const clearAll = useCallback(() => {
    lastPushedQ.current = '';
    setQueryInput('');
    setSearchParams(new URLSearchParams());
  }, [setSearchParams]);

  const loadMore = useCallback(async () => {
    if (loadingMore || state.loading) return;
    if (moreController.current) moreController.current.abort();
    const controller = new AbortController();
    moreController.current = controller;
    setLoadingMore(true);
    setMoreError(null);
    try {
      const data = await api.getPosts(
        { ...filters, limit: PAGE_SIZE, offset: state.items.length },
        { signal: controller.signal }
      );
      if (moreController.current !== controller) return;
      const incoming = Array.isArray(data?.items) ? data.items : [];
      setState((prev) => {
        const seen = new Set(prev.items.map((p) => p.slug));
        const merged = [...prev.items, ...incoming.filter((p) => !seen.has(p.slug))];
        return {
          ...prev,
          items: merged,
          total: typeof data?.total === 'number' ? data.total : prev.total,
        };
      });
    } catch (err) {
      if (isAbortError(err)) return;
      if (moreController.current !== controller) return;
      setMoreError(err);
    } finally {
      if (moreController.current === controller) {
        moreController.current = null;
        setLoadingMore(false);
      }
    }
  }, [filters, loadingMore, state.loading, state.items.length]);

  const activeGame = games.find((g) => g.id === game) || null;
  const hasActiveFilters = Boolean(urlQ || game || sort !== 'latest');

  let activeSummary = '';
  if (hasActiveFilters) {
    const parts = [];
    if (urlQ) parts.push(`matching “${urlQ}”`);
    if (game) parts.push(activeGame ? `in ${activeGame.name}` : `in “${game}”`);
    if (sort !== 'latest') parts.push(`sorted by ${SORTS.find((s) => s.id === sort)?.label}`);
    activeSummary = parts.join(' · ');
  }

  const emptyMessage = hasActiveFilters
    ? 'Try a different world, a shorter search, or clear the filters to see every dispatch.'
    : 'The journal is empty for now. Check back soon — the hive is writing.';

  return (
    <div className="journal-page">
      <header className="journal-head">
        <div className="container">
          <div className="journal-head__top">
            <p className="eyebrow">
              <span className="journal-head__dash" aria-hidden="true" />
              The Journal · Issue {ISSUE.number}
            </p>
            <p className="journal-head__meta">
              {ISSUE.name} · {ISSUE.season}
            </p>
          </div>
          <h1 className="journal-head__title">
            The <em>Journal</em>
          </h1>
          <div className="journal-head__bottom">
            <p className="journal-head__desc">
              Dispatches from five worlds — criticism, field guides, style notes and love letters to
              games that keep us up past midnight.
            </p>
            <p className="journal-head__count">
              <strong>{state.loading ? '—' : state.total}</strong>
              <span>{state.total === 1 ? 'dispatch' : 'dispatches'} in the index</span>
            </p>
          </div>
        </div>
      </header>

      <div className="container">
        <div className="journal-toolbar">
          <div className="journal-toolbar__row">
            <div className="chips" role="group" aria-label="Filter by world">
              <button
                type="button"
                className={`chip ${!game ? 'is-active' : ''}`}
                aria-pressed={!game}
                onClick={() => updateParam('game', '')}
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
                  onClick={() => updateParam('game', game === g.id ? '' : g.id)}
                >
                  <i className="chip__dot" aria-hidden="true" />
                  {g.shortName}
                </button>
              ))}
            </div>

            <div className="journal-toolbar__controls">
              <div className="field-search">
                <Search size={17} className="field-search__icon" aria-hidden="true" />
                <label htmlFor="journal-search" className="sr-only">
                  Search the journal
                </label>
                <input
                  id="journal-search"
                  ref={searchInputRef}
                  type="text"
                  className="field-search__input"
                  placeholder="Search dispatches…"
                  value={queryInput}
                  onChange={(e) => setQueryInput(e.target.value)}
                  autoComplete="off"
                  autoCorrect="off"
                  spellCheck="false"
                />
                {queryInput ? (
                  <button
                    type="button"
                    className="field-search__clear"
                    onClick={clearQuery}
                    aria-label="Clear search"
                  >
                    <X size={15} aria-hidden="true" />
                  </button>
                ) : null}
              </div>

              <div className="segmented" role="group" aria-label="Sort dispatches">
                {SORTS.map((s) => (
                  <button
                    key={s.id}
                    type="button"
                    className={`segmented__btn ${sort === s.id ? 'is-active' : ''}`}
                    aria-pressed={sort === s.id}
                    onClick={() => updateParam('sort', s.id === 'latest' ? '' : s.id)}
                  >
                    {s.label}
                  </button>
                ))}
              </div>
            </div>
          </div>

          <div className="journal-toolbar__status">
            <p className="journal-toolbar__count" aria-live="polite">
              {state.loading ? (
                'Gathering dispatches…'
              ) : state.error ? (
                'Could not load dispatches'
              ) : (
                <>
                  Showing <strong>{state.items.length}</strong> of <strong>{state.total}</strong>{' '}
                  {state.total === 1 ? 'dispatch' : 'dispatches'}
                  {activeSummary ? <span className="journal-toolbar__active"> · {activeSummary}</span> : null}
                </>
              )}
            </p>
            {hasActiveFilters ? (
              <button type="button" className="link-btn" onClick={clearAll}>
                <X size={13} aria-hidden="true" /> Clear filters
              </button>
            ) : null}
          </div>
        </div>

        {state.loading ? (
          <div className="journal-grid" aria-busy="true" aria-label="Loading dispatches">
            {[0, 1, 2, 3, 4, 5].map((i) => (
              <PostCardSkeleton key={i} />
            ))}
          </div>
        ) : state.error ? (
          <ErrorState
            title="The journal shelves are out of reach"
            message={state.error.message || 'We could not load the journal just now.'}
            onRetry={() => setReloadTick((t) => t + 1)}
            retryLabel="Reload the journal"
          />
        ) : state.items.length === 0 ? (
          <EmptyState
            title="Nothing in this corner of the hive"
            message={emptyMessage}
            action={
              hasActiveFilters ? (
                <button type="button" className="btn btn--ink" onClick={clearAll}>
                  Clear filters &amp; start over
                </button>
              ) : null
            }
          />
        ) : (
          <>
            <div className="journal-grid">
              {state.items.map((post) => (
                <PostCard
                  key={post.id ?? post.slug}
                  post={post}
                  showExcerpt
                  showTags
                  headingLevel="h2"
                />
              ))}
            </div>

            <div className="journal-more">
              {state.items.length < state.total ? (
                <>
                  {moreError ? (
                    <InlineError
                      message={moreError.message || 'Could not load more dispatches.'}
                      onRetry={loadMore}
                      retryLabel="Try again"
                    />
                  ) : null}
                  <button
                    type="button"
                    className="btn btn--ghost journal-more__btn"
                    onClick={loadMore}
                    disabled={loadingMore}
                  >
                    {loadingMore ? (
                      <>
                        <Loader2 size={16} className="spin" aria-hidden="true" /> Loading…
                      </>
                    ) : (
                      <>
                        Load more dispatches <ArrowDown size={15} aria-hidden="true" />
                      </>
                    )}
                  </button>
                  <p className="journal-more__meta">
                    Showing {state.items.length} of {state.total}
                  </p>
                </>
              ) : (
                <p className="journal-more__done">
                  <HexGlyph size={9} /> End of the trail · {state.total}{' '}
                  {state.total === 1 ? 'dispatch' : 'dispatches'}
                </p>
              )}
            </div>
          </>
        )}
      </div>
    </div>
  );
}
