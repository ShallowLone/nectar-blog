import { useEffect, useMemo, useRef, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { ArrowRight, ArrowUp, Bookmark, Heart, Link as LinkIcon } from 'lucide-react';
import { api, isAbortError } from '../lib/api';
import { useToast } from '../context/ToastContext';
import { getGame } from '../data/games';
import {
  getClientId,
  isBookmarked,
  setLikedFlag,
  toggleBookmark,
  wasLiked,
} from '../lib/storage';
import { formatDate, formatNumber, extractHeadings, ISSUE } from '../lib/format';
import { prefersReducedMotion, copyToClipboard } from '../lib/scroll';
import SmartImage from '../components/SmartImage';
import GamePill from '../components/GamePill';
import Monogram from '../components/Monogram';
import PostCard from '../components/PostCard';
import Markdown from '../components/Markdown';
import Comments from '../components/Comments';
import Skeleton from '../components/Skeleton';
import { ErrorState } from '../components/States';
import { HiveMark, HoneycombField } from '../components/Motifs';

function ReadingProgress() {
  const [progress, setProgress] = useState(0);

  useEffect(() => {
    let raf = 0;
    const update = () => {
      raf = 0;
      const doc = document.documentElement;
      const max = doc.scrollHeight - window.innerHeight;
      const y = window.scrollY || doc.scrollTop || 0;
      const next = max > 0 ? Math.min(1, Math.max(0, y / max)) : 0;
      setProgress(next);
    };
    const onScroll = () => {
      if (!raf) raf = window.requestAnimationFrame(update);
    };
    update();
    window.addEventListener('scroll', onScroll, { passive: true });
    window.addEventListener('resize', onScroll);
    return () => {
      window.removeEventListener('scroll', onScroll);
      window.removeEventListener('resize', onScroll);
      if (raf) window.cancelAnimationFrame(raf);
    };
  }, []);

  return (
    <div className="reading-progress" aria-hidden="true">
      <div className="reading-progress__bar" style={{ transform: `scaleX(${progress})` }} />
    </div>
  );
}

function ArticleSkeleton() {
  return (
    <div className="article-page" aria-busy="true" aria-label="Loading dispatch">
      <div className="container">
        <div className="article-skeleton">
          <Skeleton style={{ width: 260, height: 12 }} />
          <Skeleton style={{ width: 180, height: 12, marginTop: 26 }} />
          <Skeleton style={{ width: '88%', height: 68, marginTop: 22 }} />
          <Skeleton style={{ width: '62%', height: 68, marginTop: 12 }} />
          <Skeleton style={{ width: '78%', height: 20, marginTop: 28 }} />
          <Skeleton style={{ width: '60%', height: 20, marginTop: 10 }} />
          <div className="article-skeleton__byline">
            <Skeleton style={{ width: 44, height: 44, borderRadius: '50%' }} />
            <Skeleton style={{ width: 200, height: 14 }} />
          </div>
          <Skeleton className="article-skeleton__cover" />
          <div className="article-skeleton__body">
            {[100, 96, 98, 72, 94, 90, 97, 64].map((w, i) => (
              <Skeleton key={i} style={{ width: `${w}%`, height: 15 }} />
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}

function ArticleMissing() {
  return (
    <div className="article-missing">
      <div className="container article-missing__inner">
        <div className="article-missing__art" aria-hidden="true">
          <HoneycombField className="article-missing__pattern" />
          <HiveMark size={120} />
        </div>
        <p className="eyebrow">404 — Dispatch not found</p>
        <h1 className="article-missing__title">
          This dispatch has <em>drifted off the wire.</em>
        </h1>
        <p className="article-missing__text">
          The story you were looking for may have been moved, unpublished, or never filed at all.
          The rest of the issue is still waiting for you.
        </p>
        <div className="article-missing__actions">
          <Link to="/journal" className="btn btn--ink">
            Back to the Journal <ArrowRight size={15} aria-hidden="true" />
          </Link>
          <Link to="/" className="btn btn--ghost">
            Return home
          </Link>
        </div>
      </div>
    </div>
  );
}

function ArticleView({ slug }) {
  const toast = useToast();

  const [state, setState] = useState({ status: 'loading', post: null, gallery: [], error: null });
  const [reloadTick, setReloadTick] = useState(0);
  const [related, setRelated] = useState([]);

  const [bookmarked, setBookmarked] = useState(false);
  const [liked, setLiked] = useState(false);
  const [likes, setLikes] = useState(0);
  const [likePending, setLikePending] = useState(false);
  const likeLock = useRef(false);
  const [activeHeading, setActiveHeading] = useState('');

  // New slug -> start at the top.
  useEffect(() => {
    window.scrollTo(0, 0);
  }, [slug]);

  useEffect(() => {
    const controller = new AbortController();
    setState({ status: 'loading', post: null, gallery: [], error: null });
    setRelated([]);

    Promise.allSettled([
      api.getPost(slug, { signal: controller.signal }),
      api.getGallery({}, { signal: controller.signal }),
    ]).then(([postRes, galleryRes]) => {
      if (controller.signal.aborted) return;
      if (postRes.status === 'rejected') {
        const err = postRes.reason;
        if (isAbortError(err)) return;
        setState({ status: 'error', post: null, gallery: [], error: err });
        return;
      }
      const post = postRes.value;
      const gallery =
        galleryRes.status === 'fulfilled' && Array.isArray(galleryRes.value?.items)
          ? galleryRes.value.items
          : [];
      setState({ status: 'ready', post, gallery, error: null });
      setLikes(Number(post.likes) || 0);
      setLiked(wasLiked(post.slug));
      setBookmarked(isBookmarked(post.slug));
    });

    return () => controller.abort();
  }, [slug, reloadTick]);

  // Document title
  useEffect(() => {
    if (state.post) document.title = `${state.post.title} — NECTAR`;
    else if (state.status === 'error') {
      document.title =
        state.error?.status === 404 ? 'Dispatch not found — NECTAR' : 'Dispatch unavailable — NECTAR';
    }
  }, [state.post, state.status, state.error]);

  const post = state.post;
  const body = post?.body || '';
  const headings = useMemo(() => extractHeadings(body), [body]);

  const coverMeta = useMemo(() => {
    if (!post?.cover) return null;
    const base = post.cover.split('/').pop();
    return state.gallery.find((item) => item.file === base || item.src === post.cover) || null;
  }, [post, state.gallery]);

  // Related: same world first, then the rest, excluding the current dispatch.
  useEffect(() => {
    if (state.status !== 'ready' || !post) return undefined;
    const controller = new AbortController();
    api
      .getPosts({ limit: 50, sort: 'latest' }, { signal: controller.signal })
      .then((data) => {
        const items = (Array.isArray(data?.items) ? data.items : []).filter(
          (p) => p.slug !== post.slug
        );
        const same = items.filter((p) => p.game === post.game);
        const others = items.filter((p) => p.game !== post.game);
        setRelated([...same, ...others].slice(0, 3));
      })
      .catch(() => {
        setRelated([]);
      });
    return () => controller.abort();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [state.status, post?.slug]);

  // Scroll-spy for the table of contents.
  useEffect(() => {
    if (state.status !== 'ready' || !headings.length) return undefined;
    let raf = 0;
    const update = () => {
      raf = 0;
      let current = headings[0].id;
      for (const heading of headings) {
        const el = document.getElementById(heading.id);
        if (el && el.getBoundingClientRect().top <= 160) current = heading.id;
      }
      setActiveHeading(current);
    };
    const onScroll = () => {
      if (!raf) raf = window.requestAnimationFrame(update);
    };
    update();
    window.addEventListener('scroll', onScroll, { passive: true });
    return () => {
      window.removeEventListener('scroll', onScroll);
      if (raf) window.cancelAnimationFrame(raf);
    };
  }, [state.status, headings]);

  function handleBookmark() {
    const next = toggleBookmark(slug);
    setBookmarked(next);
    if (next) toast.success('Saved to your reading list.');
    else toast.info('Removed from your reading list.');
  }

  async function handleLike() {
    if (likeLock.current) return;
    likeLock.current = true;
    setLikePending(true);
    try {
      const res = await api.likePost(slug, getClientId());
      const nowLiked = Boolean(res?.liked);
      setLiked(nowLiked);
      if (typeof res?.likes === 'number') setLikes(res.likes);
      setLikedFlag(slug, nowLiked);
      if (nowLiked) toast.success('Added your love to the tally.');
      else toast.info('Like removed.');
    } catch (err) {
      if (!isAbortError(err)) toast.error(err.message || 'Could not register your like. Try again.');
    } finally {
      likeLock.current = false;
      setLikePending(false);
    }
  }

  async function handleCopy() {
    const ok = await copyToClipboard(window.location.href);
    if (ok) toast.success('Link copied to clipboard.');
    else toast.error('Could not copy the link — please copy it from the address bar.');
  }

  function handleTocClick(event, id) {
    event.preventDefault();
    const el = document.getElementById(id);
    if (!el) return;
    el.scrollIntoView({
      behavior: prefersReducedMotion() ? 'auto' : 'smooth',
      block: 'start',
    });
    setActiveHeading(id);
  }

  if (state.status === 'loading') return <ArticleSkeleton />;

  if (state.status === 'error') {
    if (state.error?.status === 404) return <ArticleMissing />;
    return (
      <div className="article-page">
        <div className="container article-error">
          <h1 className="sr-only">Dispatch unavailable</h1>
          <ErrorState
            title="This dispatch would not load"
            message={state.error?.message || 'We could not fetch this story just now.'}
            onRetry={() => setReloadTick((t) => t + 1)}
            retryLabel="Reload dispatch"
          />
          <p className="article-error__back">
            <Link to="/journal" className="link-arrow">
              Back to the Journal <ArrowRight size={14} aria-hidden="true" />
            </Link>
          </p>
        </div>
      </div>
    );
  }

  if (!post) return <ArticleMissing />;

  const g = getGame(post.game);
  const tags = Array.isArray(post.tags) ? post.tags : [];

  return (
    <div className="article-page">
      <ReadingProgress />

      <header className="article-header">
        <div className="container">
          <div className="article-header__inner">
            <nav className="breadcrumb" aria-label="Breadcrumb">
              <Link to="/journal">Journal</Link>
              <span className="breadcrumb__sep" aria-hidden="true">
                /
              </span>
              <Link to={`/journal?game=${post.game}`}>{g.shortName}</Link>
              <span className="breadcrumb__sep" aria-hidden="true">
                /
              </span>
              <span className="breadcrumb__current" aria-current="page">
                {post.title}
              </span>
            </nav>

            <div className="article-meta">
              <GamePill game={post.game} />
              <span className="article-meta__sep" aria-hidden="true">
                ·
              </span>
              <time dateTime={post.createdAt}>{formatDate(post.createdAt)}</time>
              <span className="article-meta__sep" aria-hidden="true">
                ·
              </span>
              <span>{post.readTime} min read</span>
              <span className="article-meta__sep" aria-hidden="true">
                ·
              </span>
              <span>Issue {ISSUE.number}</span>
            </div>

            <h1 className="article-title">{post.title}</h1>
            <p className="article-standfirst">{post.excerpt}</p>

            <div className="article-byline">
              <div className="article-byline__author">
                <Monogram name={post.author} game={post.game} size="md" />
                <div className="article-byline__text">
                  <p className="article-byline__name">{post.author}</p>
                  <p className="article-byline__role">{post.authorRole}</p>
                </div>
              </div>

              <div className="article-actions" role="group" aria-label="Dispatch actions">
                <button
                  type="button"
                  className={`action-btn ${liked ? 'is-liked' : ''}`}
                  onClick={handleLike}
                  disabled={likePending}
                  aria-pressed={liked}
                  aria-label={`${liked ? 'Unlike' : 'Like'} this dispatch — ${formatNumber(likes)} likes`}
                >
                  <Heart size={16} fill={liked ? 'currentColor' : 'none'} aria-hidden="true" />
                  <span>{liked ? 'Liked' : 'Like'}</span>
                  <span className="action-btn__count">{formatNumber(likes)}</span>
                </button>
                <button
                  type="button"
                  className={`action-btn ${bookmarked ? 'is-saved' : ''}`}
                  onClick={handleBookmark}
                  aria-pressed={bookmarked}
                >
                  <Bookmark size={16} fill={bookmarked ? 'currentColor' : 'none'} aria-hidden="true" />
                  <span>{bookmarked ? 'Saved' : 'Save'}</span>
                </button>
                <button type="button" className="action-btn" onClick={handleCopy}>
                  <LinkIcon size={16} aria-hidden="true" />
                  <span>Copy link</span>
                </button>
              </div>
            </div>
          </div>
        </div>
      </header>

      <figure className="article-cover">
        <div className="container">
          <div className="article-cover__frame">
            <div className="article-cover__media">
              <SmartImage
                src={post.cover}
                alt={post.coverAlt || post.title}
                game={post.game}
                eager
                position="center 38%"
              />
            </div>
            {coverMeta ? (
              <figcaption className="article-cover__caption">
                <span className="article-cover__caption-title">{coverMeta.title}</span>
                <span className="article-cover__caption-credit">{coverMeta.credit}</span>
              </figcaption>
            ) : null}
          </div>
        </div>
      </figure>

      <div className="container article-layout">
        <div className="article-main">
          <div id="article-body">
            <Markdown content={post.body} game={post.game} />
          </div>

          {tags.length ? (
            <div className="article-tags">
              <span className="article-tags__label">Filed under</span>
              {tags.map((tag) => (
                <Link key={tag} to={`/journal?q=${encodeURIComponent(tag)}`} className="tag-chip">
                  {tag}
                </Link>
              ))}
            </div>
          ) : null}

          <div className="article-share">
            <p className="article-share__text">Enjoyed this dispatch? Pass it along.</p>
            <div className="article-share__actions">
              <button type="button" className="btn btn--ghost btn--sm" onClick={handleCopy}>
                <LinkIcon size={14} aria-hidden="true" /> Copy link
              </button>
              <button
                type="button"
                className="btn btn--ghost btn--sm"
                onClick={() =>
                  window.scrollTo({ top: 0, behavior: prefersReducedMotion() ? 'auto' : 'smooth' })
                }
              >
                <ArrowUp size={14} aria-hidden="true" /> Back to top
              </button>
            </div>
          </div>

          <aside className="author-card" aria-label="About the author">
            <Monogram name={post.author} game={post.game} size="lg" />
            <div className="author-card__body">
              <p className="eyebrow">Written by</p>
              <h2 className="author-card__name">{post.author}</h2>
              <p className="author-card__role">{post.authorRole} · NECTAR Field Journal</p>
              <p className="author-card__bio">
                {post.author} is a {post.authorRole.toLowerCase()} at NECTAR, writing about the worlds
                we get lost in and the details that make us stay.
              </p>
              <Link
                to={`/journal?q=${encodeURIComponent(post.author)}`}
                className="link-arrow author-card__link"
              >
                More from {post.author} <ArrowRight size={14} aria-hidden="true" />
              </Link>
            </div>
          </aside>

          <Comments slug={post.slug} />
        </div>

        <aside className="article-aside" aria-label="In this dispatch">
          <div className="article-aside__sticky">
            {headings.length ? (
              <nav className="toc" aria-label="Table of contents">
                <p className="eyebrow toc__title">In this dispatch</p>
                <ol className="toc__list">
                  {headings.map((h) => (
                    <li key={h.id} className={`toc__item toc__item--h${h.level}`}>
                      <a
                        href={`#${h.id}`}
                        className={`toc__link ${activeHeading === h.id ? 'is-active' : ''}`}
                        onClick={(e) => handleTocClick(e, h.id)}
                        aria-current={activeHeading === h.id ? 'location' : undefined}
                      >
                        {h.text}
                      </a>
                    </li>
                  ))}
                </ol>
              </nav>
            ) : null}

            <div className="dispatch-info">
              <p className="eyebrow toc__title">Dispatch details</p>
              <dl className="dispatch-info__list">
                <div>
                  <dt>World</dt>
                  <dd>
                    <span className="dispatch-info__dot" style={{ background: g.color }} aria-hidden="true" />
                    {g.name}
                  </dd>
                </div>
                <div>
                  <dt>Author</dt>
                  <dd>{post.author}</dd>
                </div>
                <div>
                  <dt>Reading time</dt>
                  <dd>{post.readTime} min</dd>
                </div>
                <div>
                  <dt>Published</dt>
                  <dd>{formatDate(post.createdAt)}</dd>
                </div>
                <div>
                  <dt>Loves</dt>
                  <dd>{formatNumber(likes)}</dd>
                </div>
              </dl>
            </div>
          </div>
        </aside>
      </div>

      {related.length ? (
        <section className="container article-related" aria-label="Related dispatches">
          <div className="related-head">
            <div>
              <p className="eyebrow">
                <span className="related-head__dash" aria-hidden="true" />
                Keep reading
              </p>
              <h2 className="related-head__title">
                More from <em>the hive</em>
              </h2>
            </div>
            <Link to="/journal" className="link-arrow">
              All dispatches <ArrowRight size={15} aria-hidden="true" />
            </Link>
          </div>
          <div className="related-grid">
            {related.map((p) => (
              <PostCard key={p.id ?? p.slug} post={p} showExcerpt showTags />
            ))}
          </div>
        </section>
      ) : null}
    </div>
  );
}

export default function ArticlePage() {
  const { slug } = useParams();
  return <ArticleView key={slug} slug={slug} />;
}
