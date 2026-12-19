import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import {
  AlertCircle,
  ArrowRight,
  Check,
  ChevronDown,
  ExternalLink,
  Eye,
  Heart,
  KeyRound,
  Loader2,
  LogOut,
  Pencil,
  Plus,
  Save,
  Search,
  Star,
  Trash2,
  X,
} from 'lucide-react';
import { api, ApiError, isAbortError } from '../lib/api';
import { assetUrl } from '../lib/asset';
import {
  clearSession,
  getSession,
  recallDraftBody,
  rememberDraftBody,
  setSession,
} from '../lib/storage';
import { getGame, gameCover, GAMES } from '../data/games';
import { formatDate, formatNumber, slugify, truncate } from '../lib/format';
import { useDialog, usePageTitle } from '../lib/hooks';
import { prefersReducedMotion } from '../lib/scroll';
import { useToast } from '../context/ToastContext';
import SmartImage from '../components/SmartImage';
import Markdown from '../components/Markdown';
import Skeleton from '../components/Skeleton';
import { EmptyState, ErrorState, InlineError } from '../components/States';
import { BeeMark, HoneycombField } from '../components/Motifs';

/* ------------------------------ form helpers ------------------------------ */

function emptyForm() {
  return {
    title: '',
    slug: '',
    excerpt: '',
    game: 'pgr',
    tags: '',
    readTime: '5',
    author: 'Nectar Desk',
    authorRole: 'Contributor',
    cover: '',
    coverAlt: '',
    status: 'draft',
    featured: false,
    body: '',
  };
}

function formFromPost(post) {
  return {
    title: post.title || '',
    slug: post.slug || '',
    excerpt: post.excerpt || '',
    game: post.game || 'pgr',
    tags: Array.isArray(post.tags) ? post.tags.join(', ') : '',
    readTime: String(post.readTime ?? 5),
    author: post.author || '',
    authorRole: post.authorRole || '',
    cover: post.cover || '',
    coverAlt: post.coverAlt || '',
    status: post.status === 'published' ? 'published' : 'draft',
    featured: Boolean(post.featured),
    body: typeof post.body === 'string' ? post.body : '',
  };
}

function parseTags(value) {
  return String(value || '')
    .split(',')
    .map((t) => t.trim())
    .filter(Boolean);
}

function buildPayload(form, { bodyLoaded = true } = {}) {
  const payload = {
    title: form.title.trim(),
    excerpt: form.excerpt.trim(),
    game: form.game,
    tags: parseTags(form.tags),
    readTime: form.readTime === '' ? null : Number(form.readTime),
    author: form.author.trim(),
    authorRole: form.authorRole.trim(),
    cover: form.cover.trim(),
    coverAlt: form.coverAlt.trim() || form.title.trim(),
    status: form.status,
    featured: Boolean(form.featured),
  };
  const slug = form.slug.trim();
  if (slug) payload.slug = slug;
  if (bodyLoaded) payload.body = form.body;
  return payload;
}

// In the static GitHub Pages build there is no Express/SQLite backend: the
// browser adapter persists Studio edits, likes and comments in localStorage.
const STATIC_MODE = import.meta.env.VITE_STATIC_MODE === 'true';

// In-memory cache of full PostDetail objects saved/opened during this session.
const postCache = new Map();

function cachePost(post) {
  if (!post || post.id == null) return;
  postCache.set(post.id, post);
  rememberDraftBody(post);
}

function FieldError({ id, message }) {
  if (!message) return null;
  return (
    <p className="field__error" id={id} role="alert">
      <AlertCircle size={13} aria-hidden="true" /> {message}
    </p>
  );
}

/* ------------------------------- Login gate ------------------------------- */

function LoginGate({ onAuthed }) {
  const toast = useToast();
  const [password, setPassword] = useState('');
  const [show, setShow] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState('');
  const inputRef = useRef(null);

  useEffect(() => {
    const t = window.setTimeout(() => inputRef.current?.focus(), 80);
    return () => window.clearTimeout(t);
  }, []);

  async function handleSubmit(event) {
    event.preventDefault();
    if (submitting) return;
    if (!password.trim()) {
      setError('Enter the passphrase to continue.');
      inputRef.current?.focus();
      return;
    }
    setSubmitting(true);
    setError('');
    try {
      const res = await api.login(password);
      if (!res || !res.token) {
        throw new ApiError('The server sent an unexpected response.', { status: 500 });
      }
      setSession({ token: res.token, expiresAt: res.expiresAt, role: res.role || 'editor' });
      toast.success('Welcome back, keeper of the keys.');
      onAuthed({ token: res.token, expiresAt: res.expiresAt, role: res.role || 'editor' });
    } catch (err) {
      if (isAbortError(err)) return;
      if (err.status === 401) setError('That passphrase did not open the door. Try again.');
      else setError(err.message || 'Could not sign in right now. Please try again.');
      window.setTimeout(() => inputRef.current?.focus(), 0);
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="studio-page studio-page--gate">
      <div className="container">
        <div className="gate">
          <div className="gate__art">
            <HoneycombField className="gate__pattern" />
            <div className="gate__art-top">
              <BeeMark size={40} className="gate__bee" />
              <span className="gate__art-label">The Hive · Studio</span>
            </div>
            <div className="gate__art-quote">
              <p className="gate__quote">
                “Every issue starts as <em>a single note.</em>”
              </p>
              <p className="gate__quote-sub">Draft it, shape it, set it loose on the wire.</p>
            </div>
            <p className="gate__art-foot">Issue 07 · The Winter Dispatch</p>
          </div>

          <div className="gate__form">
            <p className="eyebrow">The Hive · Studio</p>
            <h1 className="gate__title">
              Keeper of <em>the keys</em>
            </h1>
            <p className="gate__copy">
              Studio is where dispatches are drafted, polished and set loose. Enter the passphrase to
              pick up the pen.
            </p>

            <form onSubmit={handleSubmit} noValidate className="gate__form-el">
              <div className={`field ${error ? 'has-error' : ''}`}>
                <div className="field__label-row">
                  <label htmlFor="studio-passphrase" className="field__label">
                    Passphrase
                  </label>
                  <button
                    type="button"
                    className="link-btn link-btn--small"
                    onClick={() => setShow((s) => !s)}
                  >
                    {show ? 'Hide' : 'Show'}
                  </button>
                </div>
                <div className="gate__input-wrap">
                  <KeyRound size={17} className="gate__input-icon" aria-hidden="true" />
                  <input
                    ref={inputRef}
                    id="studio-passphrase"
                    name="password"
                    type={show ? 'text' : 'password'}
                    className="input gate__input"
                    placeholder="Whisper it like a secret"
                    value={password}
                    onChange={(e) => {
                      setPassword(e.target.value);
                      if (error) setError('');
                    }}
                    autoComplete="current-password"
                    aria-invalid={error ? 'true' : undefined}
                    aria-describedby={error ? 'studio-pass-error' : 'studio-pass-hint'}
                    disabled={submitting}
                  />
                </div>
                {error ? (
                  <p className="field__error" id="studio-pass-error" role="alert">
                    <AlertCircle size={13} aria-hidden="true" /> {error}
                  </p>
                ) : null}
              </div>

              <button type="submit" className="btn btn--ink btn--lg btn--block" disabled={submitting}>
                {submitting ? (
                  <>
                    <Loader2 size={16} className="spin" aria-hidden="true" /> Unlocking…
                  </>
                ) : (
                  <>
                    Unlock the studio <ArrowRight size={16} aria-hidden="true" />
                  </>
                )}
              </button>
            </form>

            <p className="gate__hint" id="studio-pass-hint">
              <KeyRound size={13} aria-hidden="true" /> Demo passphrase: <code>honeycomb</code>
            </p>
          </div>
        </div>
      </div>
    </div>
  );
}

/* ----------------------------- Delete dialog ------------------------------ */

function DeleteDialog({ post, deleting, error, onCancel, onConfirm }) {
  const cancelRef = useRef(null);
  const containerRef = useDialog(onCancel, cancelRef);
  const g = getGame(post.game);

  return createPortal(
    <div
      className="modal-backdrop"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget && !deleting) onCancel();
      }}
    >
      <div
        className="modal"
        ref={containerRef}
        role="alertdialog"
        aria-modal="true"
        aria-labelledby="delete-title"
        aria-describedby="delete-desc"
        tabIndex={-1}
      >
        <div className="modal__icon" aria-hidden="true">
          <Trash2 size={22} />
        </div>
        <h2 className="modal__title" id="delete-title">
          Delete this dispatch?
        </h2>
        <p className="modal__text" id="delete-desc">
          “{post.title}” will be removed from {g.shortName} along with its comments and likes. This
          cannot be undone.
        </p>
        {error ? (
          <p className="form-msg form-msg--error" role="alert">
            <AlertCircle size={14} aria-hidden="true" /> {error}
          </p>
        ) : null}
        <div className="modal__actions">
          <button
            ref={cancelRef}
            type="button"
            className="btn btn--ghost"
            onClick={onCancel}
            disabled={deleting}
          >
            Keep it
          </button>
          <button type="button" className="btn btn--danger" onClick={onConfirm} disabled={deleting}>
            {deleting ? (
              <>
                <Loader2 size={15} className="spin" aria-hidden="true" /> Deleting…
              </>
            ) : (
              <>
                <Trash2 size={14} aria-hidden="true" /> Delete dispatch
              </>
            )}
          </button>
        </div>
      </div>
    </div>,
    document.body
  );
}

/* ------------------------------ List row ---------------------------------- */

function StudioRow({ post, selected, loading, onOpen, onDelete }) {
  const g = getGame(post.game);
  return (
    <li className={`studio-row ${selected ? 'is-selected' : ''}`}>
      <button
        type="button"
        className="studio-row__main"
        onClick={() => onOpen(post)}
        aria-current={selected ? 'true' : undefined}
      >
        <span className="studio-row__thumb">
          <SmartImage src={post.cover} alt="" game={post.game} />
        </span>
        <span className="studio-row__info">
          <span className="studio-row__title">{post.title}</span>
          <span className="studio-row__pills">
            <span className={`status-pill status-pill--${post.status}`}>
              <i aria-hidden="true" />
              {post.status === 'published' ? 'Published' : 'Draft'}
            </span>
            {post.featured ? (
              <span className="flag-featured">
                <Star size={10} fill="currentColor" aria-hidden="true" /> Featured
              </span>
            ) : null}
            <span className="studio-row__game">
              <i style={{ background: g.color }} aria-hidden="true" />
              {g.shortName}
            </span>
          </span>
          <span className="studio-row__meta">
            <span>Updated {formatDate(post.updatedAt)}</span>
            <span>
              <Heart size={11} aria-hidden="true" /> {formatNumber(post.likes)}
            </span>
            <span>
              <Eye size={11} aria-hidden="true" /> {formatNumber(post.views)}
            </span>
            {loading ? (
              <span className="studio-row__loading">
                <Loader2 size={11} className="spin" aria-hidden="true" /> Opening…
              </span>
            ) : null}
          </span>
        </span>
      </button>
      <div className="studio-row__actions">
        <button type="button" className="mini-btn" onClick={() => onOpen(post)}>
          <Pencil size={12} aria-hidden="true" /> Edit
        </button>
        {post.status === 'published' ? (
          <a
            className="mini-btn"
            href={assetUrl(`/journal/${post.slug}`)}
            target="_blank"
            rel="noopener noreferrer"
          >
            <ExternalLink size={12} aria-hidden="true" /> View
          </a>
        ) : (
          <button
            type="button"
            className="mini-btn"
            disabled
            title="Publish this draft to view it live"
          >
            <ExternalLink size={12} aria-hidden="true" /> View
          </button>
        )}
        <button
          type="button"
          className="mini-btn mini-btn--danger"
          onClick={() => onDelete(post)}
        >
          <Trash2 size={12} aria-hidden="true" /> Delete
        </button>
      </div>
    </li>
  );
}

/* ----------------------------- Workspace ---------------------------------- */

function AdminWorkspace({ token, expiresAt, onLogout, onUnauthorized }) {
  const toast = useToast();
  const editorRef = useRef(null);
  const openController = useRef(null);

  const [list, setList] = useState({ status: 'loading', items: [], error: null });
  const [listTick, setListTick] = useState(0);
  const [filterText, setFilterText] = useState('');

  const [gallery, setGallery] = useState({ status: 'loading', items: [], error: null });
  const [galleryTick, setGalleryTick] = useState(0);

  const [mode, setMode] = useState('new');
  const [selectedId, setSelectedId] = useState(null);
  const [form, setForm] = useState(emptyForm);
  const [initialForm, setInitialForm] = useState(emptyForm);
  const [slugTouched, setSlugTouched] = useState(false);
  const [bodyLoaded, setBodyLoaded] = useState(true);
  const [lastSavedAt, setLastSavedAt] = useState(null);
  const [loadingPostId, setLoadingPostId] = useState(null);
  const [tab, setTab] = useState('write');
  const [saving, setSaving] = useState(false);
  const [fieldErrors, setFieldErrors] = useState({});
  const [formError, setFormError] = useState('');
  const [coverPickerOpen, setCoverPickerOpen] = useState(false);

  const [deleteTarget, setDeleteTarget] = useState(null);
  const [deleting, setDeleting] = useState(false);
  const [deleteError, setDeleteError] = useState('');

  const isNarrow = () =>
    typeof window !== 'undefined' && window.matchMedia('(max-width: 1059px)').matches;

  /* ------------------------------- loaders ------------------------------- */

  useEffect(() => {
    const controller = new AbortController();
    setList((prev) => ({ ...prev, status: prev.items.length ? prev.status : 'loading', error: null }));
    api
      .adminList(token, { signal: controller.signal })
      .then((data) => {
        setList({
          status: 'ready',
          items: Array.isArray(data?.items) ? data.items : [],
          error: null,
        });
      })
      .catch((err) => {
        if (isAbortError(err)) return;
        if (err.status === 401) {
          onUnauthorized();
          return;
        }
        setList({ status: 'error', items: [], error: err });
      });
    return () => controller.abort();
  }, [token, listTick, onUnauthorized]);

  useEffect(() => {
    const controller = new AbortController();
    setGallery({ status: 'loading', items: [], error: null });
    api
      .getGallery({}, { signal: controller.signal })
      .then((data) => {
        setGallery({
          status: 'ready',
          items: Array.isArray(data?.items) ? data.items : [],
          error: null,
        });
      })
      .catch((err) => {
        if (isAbortError(err)) return;
        setGallery({ status: 'error', items: [], error: err });
      });
    return () => controller.abort();
  }, [galleryTick]);

  useEffect(
    () => () => {
      if (openController.current) openController.current.abort();
    },
    []
  );

  const refreshList = useCallback(async () => {
    try {
      const data = await api.adminList(token);
      const items = Array.isArray(data?.items) ? data.items : [];
      setList({ status: 'ready', items, error: null });
      return items;
    } catch (err) {
      if (isAbortError(err)) return null;
      if (err.status === 401) {
        onUnauthorized();
        return null;
      }
      toast.error(err.message || 'Could not refresh the dispatch list.');
      return null;
    }
  }, [token, onUnauthorized, toast]);

  /* ------------------------------ opening ------------------------------- */

  async function fetchPostForEdit(summary, signal) {
    const cached = postCache.get(summary.id);
    if (cached && typeof cached.body === 'string') {
      const sameVersion =
        !summary.updatedAt || !cached.updatedAt || cached.updatedAt === summary.updatedAt;
      if (sameVersion || summary.status !== 'published') {
        return { detail: { ...summary, ...cached }, bodyLoaded: true };
      }
    }

    if (summary.status === 'published') {
      try {
        const post = await api.getPost(summary.slug, { signal });
        if (post && typeof post.body === 'string') return { detail: post, bodyLoaded: true };
      } catch (err) {
        if (isAbortError(err)) throw err;
      }
    }

    const stored = recallDraftBody(summary.id, summary.updatedAt);
    if (stored) return { detail: { ...summary, body: stored.body }, bodyLoaded: true };

    try {
      const res = await api.adminGetPost(summary.id, token, { signal });
      const post = res?.post || res;
      if (post && typeof post.body === 'string') {
        return { detail: { ...summary, ...post }, bodyLoaded: true };
      }
    } catch (err) {
      if (isAbortError(err)) throw err;
    }

    return { detail: { ...summary, body: '' }, bodyLoaded: false };
  }

  function scrollEditorIntoView() {
    if (!isNarrow()) return;
    window.setTimeout(() => {
      editorRef.current?.scrollIntoView({
        behavior: prefersReducedMotion() ? 'auto' : 'smooth',
        block: 'start',
      });
    }, 60);
  }

  async function openPost(summary) {
    if (openController.current) openController.current.abort();
    const controller = new AbortController();
    openController.current = controller;
    setLoadingPostId(summary.id);
    setFieldErrors({});
    setFormError('');
    setCoverPickerOpen(false);

    let result;
    try {
      result = await fetchPostForEdit(summary, controller.signal);
    } catch (err) {
      if (isAbortError(err)) return;
      if (openController.current !== controller) return;
      openController.current = null;
      setLoadingPostId(null);
      toast.error(err.message || 'Could not open that dispatch.');
      return;
    }
    if (openController.current !== controller) return;
    openController.current = null;
    setLoadingPostId(null);

    const { detail, bodyLoaded: hasBody } = result;
    const nextForm = formFromPost(detail);
    setMode('edit');
    setSelectedId(summary.id);
    setForm(nextForm);
    setInitialForm(nextForm);
    setSlugTouched(true);
    setBodyLoaded(hasBody);
    setLastSavedAt(detail.updatedAt || summary.updatedAt || null);
    setTab('write');
    if (hasBody) postCache.set(summary.id, { ...detail });
    scrollEditorIntoView();
  }

  function startNew() {
    if (openController.current) {
      openController.current.abort();
      openController.current = null;
    }
    setLoadingPostId(null);
    const blank = emptyForm();
    setMode('new');
    setSelectedId(null);
    setForm(blank);
    setInitialForm(blank);
    setSlugTouched(false);
    setBodyLoaded(true);
    setLastSavedAt(null);
    setTab('write');
    setFieldErrors({});
    setFormError('');
    setCoverPickerOpen(false);
    scrollEditorIntoView();
    window.setTimeout(() => {
      document.getElementById('f-title')?.focus({ preventScroll: true });
    }, 80);
  }

  /* ------------------------------- editing ------------------------------- */

  function clearFieldError(name) {
    setFieldErrors((prev) => {
      if (!prev[name]) return prev;
      const next = { ...prev };
      delete next[name];
      return next;
    });
    if (formError) setFormError('');
  }

  function setField(name, value) {
    setForm((prev) => {
      if (name === 'title' && mode === 'new' && !slugTouched) {
        return { ...prev, title: value, slug: slugify(value) };
      }
      return { ...prev, [name]: value };
    });
    clearFieldError(name);
  }

  function focusField(id) {
    window.setTimeout(() => {
      const el = document.getElementById(id);
      if (el && typeof el.focus === 'function') {
        el.focus({ preventScroll: false });
        if (typeof el.scrollIntoView === 'function') {
          el.scrollIntoView({ block: 'center', behavior: 'auto' });
        }
      }
    }, 30);
  }

  function focusFirstError(fields) {
    const order = [
      'title',
      'slug',
      'excerpt',
      'game',
      'readTime',
      'author',
      'authorRole',
      'tags',
      'cover',
      'coverAlt',
      'status',
      'featured',
      'body',
    ];
    const key = order.find((k) => fields[k]);
    if (!key) return;
    if (key === 'body') {
      setTab('write');
      focusField('f-body');
      return;
    }
    if (key === 'cover' || key === 'coverAlt' || key === 'featured') {
      const el = document.getElementById(key === 'featured' ? 'f-featured' : 'cover-field');
      if (el) {
        el.scrollIntoView({ block: 'center', behavior: 'auto' });
        el.focus?.({ preventScroll: true });
      }
      return;
    }
    focusField(`f-${key}`);
  }

  async function handleSave(event) {
    event.preventDefault();
    if (saving || loadingPostId != null) return;
    setSaving(true);
    setFieldErrors({});
    setFormError('');
    const wasEdit = mode === 'edit' && selectedId != null;
    const payload = buildPayload(form, { bodyLoaded });

    try {
      const res = wasEdit
        ? await api.updatePost(selectedId, payload, token)
        : await api.createPost(payload, token);
      const saved = res?.post;
      if (!saved) throw new ApiError('The server did not return the saved dispatch.', { status: 500 });

      cachePost(saved);
      const savedForm = formFromPost(saved);
      setMode('edit');
      setSelectedId(saved.id);
      setForm(savedForm);
      setInitialForm(savedForm);
      setSlugTouched(true);
      setBodyLoaded(true);
      setLastSavedAt(saved.updatedAt || new Date().toISOString());
      setFieldErrors({});
      setFormError('');
      setCoverPickerOpen(false);
      toast.success(
        wasEdit
          ? 'Dispatch saved.'
          : saved.status === 'published'
            ? 'Dispatch published.'
            : 'Draft saved.'
      );
      await refreshList();
    } catch (err) {
      if (isAbortError(err)) return;
      if (err.status === 401) {
        onUnauthorized();
        return;
      }
      const fields = err.fields && typeof err.fields === 'object' ? err.fields : null;
      if (fields && Object.keys(fields).length) {
        setFieldErrors(fields);
        setFormError('Some fields need another look — see the notes below.');
        focusFirstError(fields);
      } else if (err.code === 'SLUG_TAKEN' || err.status === 409) {
        setFieldErrors({ slug: err.message || 'That slug is already taken.' });
        setFormError('That slug is already in use — try a different one.');
        focusField('f-slug');
      } else {
        setFormError(err.message || 'Could not save this dispatch. Please try again.');
      }
      toast.error(err.message || 'Could not save this dispatch.');
    } finally {
      setSaving(false);
    }
  }

  function handleCancel() {
    if (saving) return;
    if (mode === 'edit') {
      setForm(initialForm);
      setFieldErrors({});
      setFormError('');
      setSlugTouched(true);
      setCoverPickerOpen(false);
      toast.info('Changes discarded.');
    } else {
      const blank = emptyForm();
      setForm(blank);
      setInitialForm(blank);
      setSlugTouched(false);
      setFieldErrors({});
      setFormError('');
      setCoverPickerOpen(false);
      toast.info('Draft cleared.');
    }
  }

  /* ------------------------------- deleting ------------------------------ */

  function askDelete(post) {
    setDeleteError('');
    setDeleteTarget(post);
  }

  async function confirmDelete() {
    if (!deleteTarget || deleting) return;
    setDeleting(true);
    setDeleteError('');
    const target = deleteTarget;
    try {
      await api.deletePost(target.id, token);
      setDeleteTarget(null);
      postCache.delete(target.id);
      toast.success(`“${truncate(target.title, 48)}” was deleted.`);
      if (selectedId === target.id) {
        if (openController.current) {
          openController.current.abort();
          openController.current = null;
        }
        setLoadingPostId(null);
        const blank = emptyForm();
        setMode('new');
        setSelectedId(null);
        setForm(blank);
        setInitialForm(blank);
        setSlugTouched(false);
        setBodyLoaded(true);
        setLastSavedAt(null);
        setTab('write');
        setFieldErrors({});
        setFormError('');
        setCoverPickerOpen(false);
      }
      await refreshList();
    } catch (err) {
      if (isAbortError(err)) return;
      if (err.status === 401) {
        setDeleteTarget(null);
        onUnauthorized();
        return;
      }
      if (err.status === 404) {
        setDeleteTarget(null);
        toast.info('That dispatch had already been removed.');
        await refreshList();
        return;
      }
      setDeleteError(err.message || 'Could not delete this dispatch. Please try again.');
    } finally {
      setDeleting(false);
    }
  }

  /* ------------------------------- derived ------------------------------- */

  const filteredPosts = useMemo(() => {
    const q = filterText.trim().toLowerCase();
    if (!q) return list.items;
    return list.items.filter((p) => {
      const g = getGame(p.game);
      const haystack = [
        p.title,
        p.slug,
        p.author,
        p.status,
        p.excerpt,
        g.shortName,
        g.name,
        ...(Array.isArray(p.tags) ? p.tags : []),
      ]
        .filter(Boolean)
        .join(' ')
        .toLowerCase();
      return haystack.includes(q);
    });
  }, [list.items, filterText]);

  const defaultCover = gameCover(form.game);
  const previewCover = form.cover || defaultCover;
  const usingDefaultCover = !form.cover;

  const invalid = (name) => (fieldErrors[name] ? 'true' : undefined);
  const describedBy = (name, fallback) => (fieldErrors[name] ? `f-${name}-err` : fallback);

  return (
    <div className="studio-page">
      <div className="container">
        <header className="studio-head">
          <div>
            <p className="eyebrow">
              <span className="studio-head__dash" aria-hidden="true" />
              The Hive · Content desk
            </p>
            <h1 className="studio-head__title">Studio</h1>
            <p className="studio-head__meta">
              Signed in as editor
              {expiresAt ? ` · Session until ${formatDate(expiresAt, { withTime: true })}` : ''}
            </p>
            {STATIC_MODE ? (
              <p className="studio-head__meta" style={{ marginTop: 6, maxWidth: 560 }}>
                Static demo mode — dispatches, likes and comments are stored in this browser only.
              </p>
            ) : null}
          </div>
          <div className="studio-head__actions">
            <button type="button" className="btn btn--ink" onClick={startNew}>
              <Plus size={16} aria-hidden="true" /> New dispatch
            </button>
            <button type="button" className="btn btn--ghost" onClick={onLogout}>
              <LogOut size={15} aria-hidden="true" /> Log out
            </button>
          </div>
        </header>

        <div className="studio-grid">
          {/* ------------------------------ List ------------------------------ */}
          <section className="studio-list-panel" aria-label="All dispatches">
            <div className="studio-list-head">
              <div className="studio-list-head__row">
                <h2 className="studio-list-head__title">Dispatches</h2>
                <span className="studio-list-head__count">
                  {list.status === 'ready'
                    ? filterText.trim()
                      ? `${filteredPosts.length} of ${list.items.length}`
                      : `${list.items.length} total`
                    : '—'}
                </span>
              </div>
              <div className="field-search field-search--sm">
                <Search size={15} className="field-search__icon" aria-hidden="true" />
                <label htmlFor="studio-filter" className="sr-only">
                  Filter dispatches
                </label>
                <input
                  id="studio-filter"
                  type="text"
                  className="field-search__input"
                  placeholder="Filter by title, world, status…"
                  value={filterText}
                  onChange={(e) => setFilterText(e.target.value)}
                  autoComplete="off"
                />
                {filterText ? (
                  <button
                    type="button"
                    className="field-search__clear"
                    onClick={() => setFilterText('')}
                    aria-label="Clear filter"
                  >
                    <X size={14} aria-hidden="true" />
                  </button>
                ) : null}
              </div>
            </div>

            <div className="studio-list" aria-busy={list.status === 'loading'}>
              {list.status === 'loading' ? (
                <div className="studio-rows" role="status" aria-label="Loading dispatches">
                  {[0, 1, 2, 3, 4].map((i) => (
                    <div className="studio-row studio-row--skeleton" key={i}>
                      <Skeleton style={{ width: 72, height: 54, borderRadius: 6 }} />
                      <div className="studio-row__skeleton-body">
                        <Skeleton style={{ width: '86%', height: 14 }} />
                        <Skeleton style={{ width: '54%', height: 11, marginTop: 10 }} />
                        <Skeleton style={{ width: '70%', height: 10, marginTop: 10 }} />
                      </div>
                    </div>
                  ))}
                </div>
              ) : list.status === 'error' ? (
                <ErrorState
                  compact
                  title="Dispatches could not load"
                  message={list.error?.message || 'The content desk is out of reach right now.'}
                  onRetry={() => setListTick((t) => t + 1)}
                  retryLabel="Reload list"
                />
              ) : list.items.length === 0 ? (
                <EmptyState
                  mark={false}
                  title="No dispatches yet"
                  message="The page is blank — write the first one."
                  action={
                    <button type="button" className="btn btn--ink btn--sm" onClick={startNew}>
                      <Plus size={14} aria-hidden="true" /> New dispatch
                    </button>
                  }
                />
              ) : filteredPosts.length === 0 ? (
                <div className="studio-list__none" role="status">
                  <p>No dispatches match “{filterText.trim()}”.</p>
                  <button type="button" className="link-btn" onClick={() => setFilterText('')}>
                    Clear filter
                  </button>
                </div>
              ) : (
                <ul className="studio-rows">
                  {filteredPosts.map((post) => (
                    <StudioRow
                      key={post.id ?? post.slug}
                      post={post}
                      selected={mode === 'edit' && selectedId === post.id}
                      loading={loadingPostId === post.id}
                      onOpen={openPost}
                      onDelete={askDelete}
                    />
                  ))}
                </ul>
              )}
            </div>
          </section>

          {/* ----------------------------- Editor ----------------------------- */}
          <section
            className={`studio-editor ${loadingPostId != null ? 'is-busy' : ''}`}
            ref={editorRef}
            aria-label="Dispatch editor"
            aria-busy={loadingPostId != null || saving}
          >
            <div className="editor-head">
              <div>
                <p className="eyebrow">{mode === 'edit' ? 'Editing dispatch' : 'New dispatch'}</p>
                <h2 className="editor-head__title">
                  {mode === 'edit'
                    ? form.title.trim() || 'Untitled dispatch'
                    : 'Write something worth keeping.'}
                </h2>
                <div className="editor-head__pills">
                  <span className={`status-pill status-pill--${form.status}`}>
                    <i aria-hidden="true" />
                    {form.status === 'published' ? 'Published' : 'Draft'}
                  </span>
                  {form.featured ? (
                    <span className="flag-featured">
                      <Star size={10} fill="currentColor" aria-hidden="true" /> Featured
                    </span>
                  ) : null}
                  <span className="editor-head__saved">
                    {mode === 'edit' && lastSavedAt
                      ? `Last saved ${formatDate(lastSavedAt, { withTime: true })}`
                      : 'Not saved yet'}
                  </span>
                  {loadingPostId != null ? (
                    <span className="editor-head__saved">
                      <Loader2 size={11} className="spin" aria-hidden="true" /> Loading dispatch…
                    </span>
                  ) : null}
                </div>
              </div>
              {mode === 'edit' && initialForm.status === 'published' && initialForm.slug ? (
                <a
                  className="btn btn--ghost btn--sm"
                  href={assetUrl(`/journal/${initialForm.slug}`)}
                  target="_blank"
                  rel="noopener noreferrer"
                >
                  <ExternalLink size={14} aria-hidden="true" /> View live
                </a>
              ) : null}
            </div>

            {!bodyLoaded ? (
              <div className="inline-notice" role="status">
                <AlertCircle size={16} aria-hidden="true" />
                <span>
                  This draft&rsquo;s body could not be fetched from the server. You can still update
                  its details and save — the existing body will be kept untouched.
                </span>
              </div>
            ) : null}

            <form className="editor-form" onSubmit={handleSave} noValidate>
              {formError ? (
                <div className="form-banner form-banner--error" role="alert">
                  <AlertCircle size={16} aria-hidden="true" />
                  <span>{formError}</span>
                </div>
              ) : null}

              <div className="form-grid">
                <div className={`field field--full ${fieldErrors.title ? 'has-error' : ''}`}>
                  <div className="field__label-row">
                    <label className="field__label" htmlFor="f-title">
                      Title
                    </label>
                    <span className={`field__count ${form.title.length > 140 ? 'is-over' : ''}`}>
                      {form.title.length}/140
                    </span>
                  </div>
                  <input
                    id="f-title"
                    name="title"
                    type="text"
                    className="input input--title"
                    placeholder="A headline worth pinning to the wall"
                    value={form.title}
                    onChange={(e) => setField('title', e.target.value)}
                    aria-invalid={invalid('title')}
                    aria-describedby={describedBy('title')}
                    disabled={saving}
                  />
                  <FieldError id="f-title-err" message={fieldErrors.title} />
                </div>

                <div className={`field field--full ${fieldErrors.slug ? 'has-error' : ''}`}>
                  <label className="field__label" htmlFor="f-slug">
                    Slug
                  </label>
                  <div className="input-prefix">
                    <span className="input-prefix__addon" aria-hidden="true">
                      /journal/
                    </span>
                    <input
                      id="f-slug"
                      name="slug"
                      type="text"
                      className="input input--mono"
                      placeholder="auto-generated-from-title"
                      value={form.slug}
                      onChange={(e) => {
                        setSlugTouched(true);
                        setField('slug', e.target.value);
                      }}
                      autoComplete="off"
                      autoCapitalize="off"
                      spellCheck="false"
                      aria-invalid={invalid('slug')}
                      aria-describedby={describedBy('slug', 'f-slug-hint')}
                      disabled={saving}
                    />
                  </div>
                  <FieldError id="f-slug-err" message={fieldErrors.slug} />
                  {!fieldErrors.slug ? (
                    <p className="field__hint" id="f-slug-hint">
                      {mode === 'new' && !slugTouched
                        ? 'Suggested from the title — edit it to override.'
                        : 'Lowercase letters, numbers and single hyphens, up to 80 characters.'}
                    </p>
                  ) : null}
                </div>

                <div className={`field field--full ${fieldErrors.excerpt ? 'has-error' : ''}`}>
                  <div className="field__label-row">
                    <label className="field__label" htmlFor="f-excerpt">
                      Standfirst / excerpt
                    </label>
                    <span className={`field__count ${form.excerpt.length > 300 ? 'is-over' : ''}`}>
                      {form.excerpt.length}/300
                    </span>
                  </div>
                  <textarea
                    id="f-excerpt"
                    name="excerpt"
                    className="textarea"
                    rows={2}
                    placeholder="One or two lines that make a reader lean in."
                    value={form.excerpt}
                    onChange={(e) => setField('excerpt', e.target.value)}
                    aria-invalid={invalid('excerpt')}
                    aria-describedby={describedBy('excerpt')}
                    disabled={saving}
                  />
                  <FieldError id="f-excerpt-err" message={fieldErrors.excerpt} />
                </div>

                <div className={`field ${fieldErrors.game ? 'has-error' : ''}`}>
                  <label className="field__label" htmlFor="f-game">
                    World
                  </label>
                  <div className="select-wrap">
                    <select
                      id="f-game"
                      name="game"
                      className="input select"
                      value={form.game}
                      onChange={(e) => setField('game', e.target.value)}
                      aria-invalid={invalid('game')}
                      aria-describedby={describedBy('game')}
                      disabled={saving}
                    >
                      {GAMES.map((g) => (
                        <option key={g.id} value={g.id}>
                          {g.name} ({g.shortName})
                        </option>
                      ))}
                    </select>
                    <ChevronDown size={16} className="select-wrap__icon" aria-hidden="true" />
                  </div>
                  <FieldError id="f-game-err" message={fieldErrors.game} />
                </div>

                <div className={`field ${fieldErrors.readTime ? 'has-error' : ''}`}>
                  <label className="field__label" htmlFor="f-readTime">
                    Read time (minutes)
                  </label>
                  <input
                    id="f-readTime"
                    name="readTime"
                    type="number"
                    min="1"
                    max="60"
                    step="1"
                    className="input"
                    value={form.readTime}
                    onChange={(e) => setField('readTime', e.target.value)}
                    aria-invalid={invalid('readTime')}
                    aria-describedby={describedBy('readTime', 'f-readTime-hint')}
                    disabled={saving}
                  />
                  <FieldError id="f-readTime-err" message={fieldErrors.readTime} />
                  {!fieldErrors.readTime ? (
                    <p className="field__hint" id="f-readTime-hint">
                      Between 1 and 60 minutes.
                    </p>
                  ) : null}
                </div>

                <div className={`field ${fieldErrors.author ? 'has-error' : ''}`}>
                  <label className="field__label" htmlFor="f-author">
                    Author
                  </label>
                  <input
                    id="f-author"
                    name="author"
                    type="text"
                    className="input"
                    placeholder="e.g. Mira Voss"
                    value={form.author}
                    onChange={(e) => setField('author', e.target.value)}
                    aria-invalid={invalid('author')}
                    aria-describedby={describedBy('author')}
                    disabled={saving}
                  />
                  <FieldError id="f-author-err" message={fieldErrors.author} />
                </div>

                <div className={`field ${fieldErrors.authorRole ? 'has-error' : ''}`}>
                  <label className="field__label" htmlFor="f-authorRole">
                    Author role
                  </label>
                  <input
                    id="f-authorRole"
                    name="authorRole"
                    type="text"
                    className="input"
                    placeholder="e.g. Features Writer"
                    value={form.authorRole}
                    onChange={(e) => setField('authorRole', e.target.value)}
                    aria-invalid={invalid('authorRole')}
                    aria-describedby={describedBy('authorRole')}
                    disabled={saving}
                  />
                  <FieldError id="f-authorRole-err" message={fieldErrors.authorRole} />
                </div>

                <div className={`field field--full ${fieldErrors.tags ? 'has-error' : ''}`}>
                  <div className="field__label-row">
                    <label className="field__label" htmlFor="f-tags">
                      Tags
                    </label>
                    <span className={`field__count ${parseTags(form.tags).length > 6 ? 'is-over' : ''}`}>
                      {parseTags(form.tags).length}/6
                    </span>
                  </div>
                  <input
                    id="f-tags"
                    name="tags"
                    type="text"
                    className="input"
                    placeholder="Cover Story, Narrative, PGR"
                    value={form.tags}
                    onChange={(e) => setField('tags', e.target.value)}
                    aria-invalid={invalid('tags')}
                    aria-describedby={describedBy('tags', 'f-tags-hint')}
                    disabled={saving}
                  />
                  <FieldError id="f-tags-err" message={fieldErrors.tags} />
                  {!fieldErrors.tags ? (
                    <p className="field__hint" id="f-tags-hint">
                      Comma-separated. Up to six tags, 24 characters each.
                    </p>
                  ) : null}
                </div>

                <div
                  className={`field field--full ${fieldErrors.cover || fieldErrors.coverAlt ? 'has-error' : ''}`}
                  id="cover-field"
                  tabIndex={-1}
                >
                  <div className="field__label-row">
                    <span className="field__label">Cover image</span>
                    <span className="field__count">
                      {usingDefaultCover ? 'World default' : 'From The Wall'}
                    </span>
                  </div>
                  <div className="cover-field">
                    <div className="cover-field__preview">
                      <SmartImage
                        src={previewCover}
                        alt={form.coverAlt || form.title || 'Cover preview'}
                        game={form.game}
                      />
                    </div>
                    <div className="cover-field__meta">
                      <p className="cover-field__path">{previewCover}</p>
                      <p className="field__hint">
                        {usingDefaultCover
                          ? `Using the default cover for ${getGame(form.game).shortName}. Pick one from The Wall to override it.`
                          : 'Shown on cards, the dispatch header and the home page.'}
                      </p>
                      <div className="cover-field__btns">
                        <button
                          type="button"
                          className="btn btn--ghost btn--sm"
                          onClick={() => setCoverPickerOpen((v) => !v)}
                          aria-expanded={coverPickerOpen}
                          aria-controls="cover-picker"
                        >
                          {coverPickerOpen ? 'Hide gallery' : 'Choose from The Wall'}
                        </button>
                        {!usingDefaultCover ? (
                          <button
                            type="button"
                            className="link-btn"
                            onClick={() => {
                              setForm((prev) => ({ ...prev, cover: '', coverAlt: prev.title }));
                              clearFieldError('cover');
                              clearFieldError('coverAlt');
                            }}
                          >
                            Use world default
                          </button>
                        ) : null}
                      </div>
                    </div>
                  </div>
                  <FieldError id="f-cover-err" message={fieldErrors.cover} />
                  <FieldError id="f-coverAlt-err" message={fieldErrors.coverAlt} />

                  {coverPickerOpen ? (
                    <div className="cover-picker" id="cover-picker">
                      {gallery.status === 'loading' ? (
                        <div className="cover-picker__grid" role="status" aria-label="Loading gallery">
                          {[0, 1, 2, 3, 4, 5, 6, 7].map((i) => (
                            <Skeleton key={i} className="sk-cover" />
                          ))}
                        </div>
                      ) : gallery.status === 'error' ? (
                        <InlineError
                          message={gallery.error?.message || 'Could not load the gallery.'}
                          onRetry={() => setGalleryTick((t) => t + 1)}
                          retryLabel="Retry gallery"
                        />
                      ) : gallery.items.length === 0 ? (
                        <p className="field__hint">
                          The Wall is empty right now — the world default will be used.
                        </p>
                      ) : (
                        <div
                          className="cover-picker__grid"
                          role="listbox"
                          aria-label="Choose a cover from The Wall"
                        >
                          {gallery.items.map((item) => {
                            const selected = form.cover === item.src;
                            return (
                              <button
                                key={item.id ?? item.src}
                                type="button"
                                role="option"
                                aria-selected={selected}
                                className={`cover-option ${selected ? 'is-selected' : ''}`}
                                title={`${item.title} · ${getGame(item.game).shortName}`}
                                onClick={() => {
                                  setForm((prev) => ({
                                    ...prev,
                                    cover: item.src,
                                    coverAlt: item.title || prev.coverAlt,
                                  }));
                                  clearFieldError('cover');
                                  clearFieldError('coverAlt');
                                }}
                              >
                                <SmartImage src={item.src} alt="" game={item.game} />
                                <span className="cover-option__label">{item.title}</span>
                                {selected ? (
                                  <span className="cover-option__check" aria-hidden="true">
                                    <Check size={12} strokeWidth={3} />
                                  </span>
                                ) : null}
                              </button>
                            );
                          })}
                        </div>
                      )}
                    </div>
                  ) : null}
                </div>

                <div className={`field ${fieldErrors.status ? 'has-error' : ''}`}>
                  <label className="field__label" htmlFor="f-status">
                    Status
                  </label>
                  <div className="select-wrap">
                    <select
                      id="f-status"
                      name="status"
                      className="input select"
                      value={form.status}
                      onChange={(e) => setField('status', e.target.value)}
                      aria-invalid={invalid('status')}
                      aria-describedby={describedBy('status')}
                      disabled={saving}
                    >
                      <option value="draft">Draft — only visible in Studio</option>
                      <option value="published">Published — live on the journal</option>
                    </select>
                    <ChevronDown size={16} className="select-wrap__icon" aria-hidden="true" />
                  </div>
                  <FieldError id="f-status-err" message={fieldErrors.status} />
                </div>

                <div className="field field--switch">
                  <span className="field__label" id="f-featured-label">
                    Featured
                  </span>
                  <div className="switch-row">
                    <button
                      type="button"
                      id="f-featured"
                      role="switch"
                      aria-checked={form.featured}
                      aria-labelledby="f-featured-label"
                      className={`switch ${form.featured ? 'is-on' : ''}`}
                      onClick={() => setField('featured', !form.featured)}
                      disabled={saving}
                    >
                      <span className="switch__thumb" aria-hidden="true" />
                    </button>
                    <span className="switch-row__text">
                      {form.featured
                        ? 'Eligible for the cover story slot on the home page.'
                        : 'Standard placement in the journal.'}
                    </span>
                  </div>
                  <FieldError id="f-featured-err" message={fieldErrors.featured} />
                </div>

                <div
                  className={`field field--full field--body ${fieldErrors.body ? 'has-error' : ''}`}
                >
                  <div className="field__label-row">
                    <label className="field__label" htmlFor={tab === 'write' ? 'f-body' : undefined}>
                      Body — Markdown
                    </label>
                    <div className="tabs" role="tablist" aria-label="Body editor mode">
                      <button
                        type="button"
                        role="tab"
                        id="tab-write"
                        aria-selected={tab === 'write'}
                        aria-controls="body-panel"
                        className={`tab ${tab === 'write' ? 'is-active' : ''}`}
                        onClick={() => setTab('write')}
                      >
                        Write
                      </button>
                      <button
                        type="button"
                        role="tab"
                        id="tab-preview"
                        aria-selected={tab === 'preview'}
                        aria-controls="body-panel"
                        className={`tab ${tab === 'preview' ? 'is-active' : ''}`}
                        onClick={() => setTab('preview')}
                      >
                        Preview
                      </button>
                    </div>
                  </div>

                  <div
                    id="body-panel"
                    role="tabpanel"
                    aria-labelledby={tab === 'write' ? 'tab-write' : 'tab-preview'}
                  >
                    {tab === 'write' ? (
                      <textarea
                        id="f-body"
                        name="body"
                        className="textarea textarea--body"
                        rows={16}
                        placeholder={'## A section heading\n\nStart with a scene, a question, or a small confession…'}
                        value={form.body}
                        onChange={(e) => setField('body', e.target.value)}
                        spellCheck="true"
                        disabled={saving || !bodyLoaded}
                        aria-invalid={invalid('body')}
                        aria-describedby={describedBy('body', 'f-body-hint')}
                      />
                    ) : (
                      <div className="editor-preview" tabIndex={0} aria-label="Markdown preview">
                        {form.body.trim() ? (
                          <Markdown content={form.body} game={form.game} className="prose--preview" />
                        ) : (
                          <p className="editor-preview__empty">
                            Nothing to preview yet — switch to Write and start typing.
                          </p>
                        )}
                      </div>
                    )}
                  </div>

                  <FieldError id="f-body-err" message={fieldErrors.body} />
                  {!fieldErrors.body ? (
                    <p className="field__hint" id="f-body-hint">
                      {bodyLoaded
                        ? `${form.body.length.toLocaleString('en-US')} characters · Markdown with ## headings, > quotes, lists, images and **bold**.`
                        : 'Body editing is disabled for this draft until it can be loaded.'}
                    </p>
                  ) : null}
                </div>
              </div>

              <div className="editor-actions">
                <button
                  type="submit"
                  className="btn btn--ink"
                  disabled={saving || loadingPostId != null}
                >
                  {saving ? (
                    <>
                      <Loader2 size={16} className="spin" aria-hidden="true" /> Saving…
                    </>
                  ) : (
                    <>
                      <Save size={15} aria-hidden="true" /> Save dispatch
                    </>
                  )}
                </button>
                <button
                  type="button"
                  className="btn btn--ghost"
                  onClick={handleCancel}
                  disabled={saving}
                >
                  Cancel
                </button>
                <span className="editor-actions__note">
                  {mode === 'edit'
                    ? `Editing #${selectedId} · ${form.status === 'published' ? 'live on the journal' : 'draft, hidden from readers'}`
                    : 'New dispatches stay drafts unless you publish them.'}
                </span>
              </div>
            </form>
          </section>
        </div>
      </div>

      {deleteTarget ? (
        <DeleteDialog
          post={deleteTarget}
          deleting={deleting}
          error={deleteError}
          onCancel={() => {
            if (!deleting) {
              setDeleteTarget(null);
              setDeleteError('');
            }
          }}
          onConfirm={confirmDelete}
        />
      ) : null}
    </div>
  );
}

/* --------------------------------- Page ----------------------------------- */

export default function StudioPage() {
  usePageTitle('Studio');
  const toast = useToast();
  const [auth, setAuth] = useState({ status: 'checking', token: null, expiresAt: null, role: 'editor' });

  useEffect(() => {
    const session = getSession();
    if (!session?.token) {
      setAuth({ status: 'anon', token: null, expiresAt: null, role: 'editor' });
      return undefined;
    }
    const controller = new AbortController();
    api
      .me(session.token, { signal: controller.signal })
      .then((res) => {
        setAuth({
          status: 'authed',
          token: session.token,
          expiresAt: res?.expiresAt || session.expiresAt,
          role: res?.role || session.role || 'editor',
        });
      })
      .catch((err) => {
        if (isAbortError(err)) return;
        clearSession();
        setAuth({ status: 'anon', token: null, expiresAt: null, role: 'editor' });
      });
    return () => controller.abort();
  }, []);

  const handleAuthed = useCallback((session) => {
    setAuth({
      status: 'authed',
      token: session.token,
      expiresAt: session.expiresAt || null,
      role: session.role || 'editor',
    });
  }, []);

  const handleUnauthorized = useCallback(() => {
    clearSession();
    setAuth({ status: 'anon', token: null, expiresAt: null, role: 'editor' });
    toast.error('Your session has expired. Please sign in again.');
  }, [toast]);

  const handleLogout = useCallback(() => {
    clearSession();
    setAuth({ status: 'anon', token: null, expiresAt: null, role: 'editor' });
    toast.info('Signed out of the studio.');
  }, [toast]);

  if (auth.status === 'checking') {
    return (
      <div className="studio-page studio-page--checking">
        <div className="container studio-checking" role="status" aria-live="polite">
          <span className="studio-checking__mark">
            <BeeMark size={44} />
          </span>
          <p className="studio-checking__text">
            <Loader2 size={16} className="spin" aria-hidden="true" /> Checking your key…
          </p>
        </div>
      </div>
    );
  }

  if (auth.status === 'anon') {
    return <LoginGate onAuthed={handleAuthed} />;
  }

  return (
    <AdminWorkspace
      key={auth.token}
      token={auth.token}
      expiresAt={auth.expiresAt}
      onLogout={handleLogout}
      onUnauthorized={handleUnauthorized}
    />
  );
}
