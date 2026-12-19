import { useEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { ArrowRight, CornerDownLeft, Loader2, Search, X } from 'lucide-react';
import { api, isAbortError } from '../lib/api';
import { useDialog } from '../lib/hooks';
import SmartImage from './SmartImage';
import GamePill from './GamePill';
import Skeleton from './Skeleton';
import { ErrorState } from './States';

const SUGGESTIONS = [
  'Penacony',
  'Gray Raven',
  'Wuthering Waves',
  'Style',
  'Combat',
  'Mira Voss',
];

const GAME_QUICK = [
  { id: 'pgr', label: 'PGR' },
  { id: 'wuwa', label: 'WuWa' },
  { id: 'genshin', label: 'Genshin' },
  { id: 'hsr', label: 'HSR' },
  { id: 'zzz', label: 'ZZZ' },
];

export default function SearchOverlay({ onClose }) {
  const navigate = useNavigate();
  const inputRef = useRef(null);
  const containerRef = useDialog(onClose, inputRef);
  const listRef = useRef(null);

  const [query, setQuery] = useState('');
  const [status, setStatus] = useState('idle'); // idle | loading | done | error
  const [items, setItems] = useState([]);
  const [error, setError] = useState(null);
  const [active, setActive] = useState(-1);
  const [retryTick, setRetryTick] = useState(0);

  // Debounced live search with abort of the previous request.
  useEffect(() => {
    const q = query.trim();
    if (!q) {
      setStatus('idle');
      setItems([]);
      setError(null);
      setActive(-1);
      return undefined;
    }
    setStatus('loading');
    setItems([]);
    setError(null);
    setActive(-1);
    const controller = new AbortController();
    const timer = window.setTimeout(() => {
      api
        .getPosts({ q, limit: 5, sort: 'latest' }, { signal: controller.signal })
        .then((data) => {
          setItems(Array.isArray(data?.items) ? data.items : []);
          setStatus('done');
        })
        .catch((err) => {
          if (isAbortError(err)) return;
          setError(err);
          setStatus('error');
        });
    }, 260);
    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [query, retryTick]);

  const optionCount = status === 'done' ? items.length + 1 : 0;

  useEffect(() => {
    if (active < 0 || !listRef.current) return;
    const node = listRef.current.querySelector(`[data-option="${active}"]`);
    if (node && typeof node.scrollIntoView === 'function') {
      node.scrollIntoView({ block: 'nearest' });
    }
  }, [active]);

  function go(path) {
    onClose();
    navigate(path);
  }

  function submit() {
    const q = query.trim();
    if (active >= 0 && active < items.length) {
      go(`/journal/${items[active].slug}`);
      return;
    }
    go(q ? `/journal?q=${encodeURIComponent(q)}` : '/journal');
  }

  function onKeyDown(event) {
    if (event.key === 'ArrowDown') {
      event.preventDefault();
      if (optionCount > 0) setActive((a) => (a + 1) % optionCount);
    } else if (event.key === 'ArrowUp') {
      event.preventDefault();
      if (optionCount > 0) setActive((a) => (a <= 0 ? optionCount - 1 : a - 1));
    } else if (event.key === 'Enter') {
      event.preventDefault();
      submit();
    }
  }

  function applySuggestion(value) {
    setQuery(value);
    inputRef.current?.focus();
  }

  const trimmed = query.trim();
  const seeAllActive = active === items.length && status === 'done';

  return (
    <div
      className="search-overlay"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) onClose();
      }}
    >
      <div
        className="search-panel"
        ref={containerRef}
        role="dialog"
        aria-modal="true"
        aria-label="Search dispatches"
        tabIndex={-1}
      >
        <div className="search-panel__bar">
          <Search size={20} aria-hidden="true" className="search-panel__icon" />
          <input
            ref={inputRef}
            className="search-panel__input"
            type="text"
            placeholder="Search dispatches, worlds, writers…"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={onKeyDown}
            role="combobox"
            aria-expanded="true"
            aria-controls="search-results"
            aria-autocomplete="list"
            aria-activedescendant={active >= 0 ? `search-opt-${active}` : undefined}
            aria-label="Search dispatches"
            autoComplete="off"
            autoCorrect="off"
            spellCheck="false"
          />
          {status === 'loading' ? (
            <Loader2 size={17} className="spin search-panel__spinner" aria-hidden="true" />
          ) : null}
          {query ? (
            <button
              type="button"
              className="search-panel__clear"
              onClick={() => {
                setQuery('');
                inputRef.current?.focus();
              }}
              aria-label="Clear search"
            >
              <X size={15} aria-hidden="true" />
            </button>
          ) : null}
          <kbd className="search-panel__esc" aria-hidden="true">
            Esc
          </kbd>
          <button
            type="button"
            className="icon-btn search-panel__close"
            onClick={onClose}
            aria-label="Close search"
          >
            <X size={20} aria-hidden="true" />
          </button>
        </div>

        <div className="search-panel__body" id="search-results" role="listbox" aria-label="Search results" ref={listRef}>
          {status === 'idle' ? (
            <div className="search-suggest">
              <p className="eyebrow">Try a world, a writer, a mood</p>
              <div className="search-suggest__chips">
                {GAME_QUICK.map((g) => (
                  <button
                    key={g.id}
                    type="button"
                    className="search-suggest__chip"
                    onClick={() => go(`/journal?game=${g.id}`)}
                  >
                    {g.label}
                  </button>
                ))}
              </div>
              <p className="eyebrow search-suggest__label">Or search for</p>
              <div className="search-suggest__chips">
                {SUGGESTIONS.map((s) => (
                  <button
                    key={s}
                    type="button"
                    className="search-suggest__chip search-suggest__chip--soft"
                    onClick={() => applySuggestion(s)}
                  >
                    {s}
                  </button>
                ))}
              </div>
            </div>
          ) : null}

          {status === 'loading' ? (
            <div className="search-loading" aria-label="Searching" role="status">
              {[0, 1, 2].map((i) => (
                <div className="search-result search-result--skeleton" key={i}>
                  <Skeleton className="search-result__thumb" />
                  <div className="search-result__body">
                    <Skeleton style={{ width: 62, height: 10 }} />
                    <Skeleton style={{ width: '78%', height: 18, marginTop: 10 }} />
                    <Skeleton style={{ width: '46%', height: 11, marginTop: 10 }} />
                  </div>
                </div>
              ))}
              <span className="sr-only">Searching dispatches…</span>
            </div>
          ) : null}

          {status === 'error' ? (
            <ErrorState
              compact
              title="Search is taking a nap"
              message={error?.message || 'We could not reach the archive just now.'}
              onRetry={() => setRetryTick((t) => t + 1)}
              retryLabel="Retry search"
            />
          ) : null}

          {status === 'done' ? (
            <>
              {items.length === 0 ? (
                <div className="search-empty">
                  <p className="search-empty__title">No dispatches match “{trimmed}”.</p>
                  <p className="search-empty__text">
                    Try a shorter phrase, or browse the full journal instead.
                  </p>
                </div>
              ) : (
                items.map((post, i) => (
                  <button
                    key={post.id ?? post.slug}
                    type="button"
                    id={`search-opt-${i}`}
                    role="option"
                    aria-selected={active === i}
                    data-option={i}
                    className={`search-result ${active === i ? 'is-active' : ''}`}
                    onMouseEnter={() => setActive(i)}
                    onClick={() => go(`/journal/${post.slug}`)}
                  >
                    <span className="search-result__thumb">
                      <SmartImage src={post.cover} alt={post.coverAlt || post.title} game={post.game} />
                    </span>
                    <span className="search-result__body">
                      <span className="search-result__kicker">
                        <GamePill game={post.game} />
                        <span className="search-result__meta">
                          {post.author} · {post.readTime} min read
                        </span>
                      </span>
                      <span className="search-result__title">{post.title}</span>
                    </span>
                    <ArrowRight size={17} aria-hidden="true" className="search-result__arrow" />
                  </button>
                ))
              )}

              <button
                type="button"
                id={`search-opt-${items.length}`}
                role="option"
                aria-selected={seeAllActive}
                data-option={items.length}
                className={`search-all ${seeAllActive ? 'is-active' : ''}`}
                onMouseEnter={() => setActive(items.length)}
                onClick={() => go(`/journal?q=${encodeURIComponent(trimmed)}`)}
              >
                <span>
                  Search the journal for <strong>“{trimmed}”</strong>
                </span>
                <CornerDownLeft size={15} aria-hidden="true" />
              </button>
            </>
          ) : null}
        </div>

        <div className="search-panel__foot" aria-hidden="true">
          <span>
            <kbd>↑</kbd>
            <kbd>↓</kbd> browse
          </span>
          <span>
            <kbd>↵</kbd> open
          </span>
          <span>
            <kbd>esc</kbd> close
          </span>
          <span className="search-panel__foot-brand">NECTAR — Field Journal</span>
        </div>
      </div>
    </div>
  );
}
