// Static (GitHub Pages) implementation of the NECTAR API.
//
// GitHub Pages can only serve files, so this adapter emulates every REST
// endpoint in the browser:
//   • Reads come from the build-time snapshot (data/static-seed.json), which
//     scripts/export-static-data.mjs exports from backend/data/nectar.db.
//   • Writes (likes, comments, newsletter sign-ups, Studio edits) are kept in
//     localStorage for this browser. They are a local demo, not shared state —
//     publishing for everyone still needs the real Express + SQLite backend.
//
// Response shapes, validation rules and error codes mirror backend/src/app.js
// so the React pages work unchanged.

import seed from '../data/static-seed.json';
import { ApiError } from './apiError';

const STORAGE_KEY = 'nectar.pages.state.v1';
const TOKENS_KEY = 'nectar.pages.tokens.v1';
const STATIC_PASSWORD = import.meta.env.VITE_STUDIO_PASSWORD || 'honeycomb';
const TOKEN_TTL_MS = 12 * 60 * 60 * 1000;
const API_VERSION = '1.0.0';

const SLUG_RE = /^[a-z0-9]+(?:-[a-z0-9]+)*$/;
const EMAIL_RE =
  /^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)+$/;

const GAME_IDS = new Set(seed.games.map((g) => g.id));

/* -------------------------------------------------------------------------- */
/* Persistence helpers                                                         */
/* -------------------------------------------------------------------------- */

function clone(value) {
  return JSON.parse(JSON.stringify(value));
}

function freshState() {
  const maxPostId = seed.posts.reduce((max, p) => Math.max(max, p.id), 0);
  const maxCommentId = seed.comments.reduce((max, c) => Math.max(max, c.id), 0);
  const slugToId = new Map(seed.posts.map((p) => [p.slug, p.id]));
  return {
    seedStamp: seed.generatedAt,
    posts: clone(seed.posts),
    comments: seed.comments
      .filter((c) => slugToId.has(c.postSlug))
      .map((c) => ({
        id: c.id,
        postId: slugToId.get(c.postSlug),
        author: c.author,
        body: c.body,
        createdAt: c.createdAt,
      })),
    likesByPostId: {},
    subscribers: [],
    nextPostId: maxPostId + 1,
    nextCommentId: maxCommentId + 1,
  };
}

let stateCache = null;

function readStorage(key) {
  try {
    return window.localStorage.getItem(key);
  } catch {
    return null;
  }
}

function writeStorage(key, value) {
  try {
    window.localStorage.setItem(key, value);
  } catch {
    /* private mode / quota — keep working from memory */
  }
}

function loadState() {
  if (stateCache) return stateCache;
  const raw = readStorage(STORAGE_KEY);
  if (raw) {
    try {
      const parsed = JSON.parse(raw);
      if (
        parsed &&
        parsed.seedStamp === seed.generatedAt &&
        Array.isArray(parsed.posts) &&
        Array.isArray(parsed.comments)
      ) {
        stateCache = {
          likesByPostId: {},
          subscribers: [],
          nextPostId: seed.posts.length + 1,
          nextCommentId: seed.comments.length + 1,
          ...parsed,
        };
        return stateCache;
      }
    } catch {
      /* fall through to a fresh snapshot */
    }
  }
  stateCache = freshState();
  persist();
  return stateCache;
}

function persist() {
  if (!stateCache) return;
  try {
    writeStorage(STORAGE_KEY, JSON.stringify(stateCache));
  } catch {
    /* ignore */
  }
}

function readTokens() {
  const raw = readStorage(TOKENS_KEY);
  if (!raw) return {};
  try {
    const parsed = JSON.parse(raw);
    return parsed && typeof parsed === 'object' && !Array.isArray(parsed) ? parsed : {};
  } catch {
    return {};
  }
}

function writeTokens(tokens) {
  writeStorage(TOKENS_KEY, JSON.stringify(tokens));
}

/* -------------------------------------------------------------------------- */
/* Errors & async plumbing                                                     */
/* -------------------------------------------------------------------------- */

function fail(message, { status = 400, code = null, fields = null } = {}) {
  throw new ApiError(message, { status, code, fields });
}

function validationError(fields) {
  const keys = Object.keys(fields);
  const first = keys.length ? fields[keys[0]] : 'Validation failed';
  fail(first, { status: 400, code: 'VALIDATION_ERROR', fields });
}

function postNotFound() {
  fail('Post not found', { status: 404, code: 'POST_NOT_FOUND' });
}

function makeAbortError() {
  const err = new Error('Request aborted.');
  err.name = 'AbortError';
  err.code = 'ABORTED';
  return err;
}

// Small async hop so AbortController (used by every page loader and by React
// StrictMode's double-mount) behaves like a real network request.
function respond(opts, fn) {
  const signal = opts && opts.signal;
  return new Promise((resolve, reject) => {
    if (signal && signal.aborted) {
      reject(makeAbortError());
      return;
    }
    let settled = false;
    const onAbort = () => {
      if (settled) return;
      settled = true;
      clearTimeout(timer);
      reject(makeAbortError());
    };
    const timer = setTimeout(() => {
      if (settled) return;
      settled = true;
      if (signal) signal.removeEventListener('abort', onAbort);
      try {
        resolve(fn());
      } catch (err) {
        reject(err);
      }
    }, 12);
    if (signal) signal.addEventListener('abort', onAbort, { once: true });
  });
}

/* -------------------------------------------------------------------------- */
/* Mapping helpers (mirror backend/src/app.js)                                 */
/* -------------------------------------------------------------------------- */

function commentCount(state, postId) {
  let n = 0;
  for (const c of state.comments) if (c.postId === postId) n += 1;
  return n;
}

function toSummary(state, post) {
  const { body, ...rest } = post;
  return { ...rest, tags: Array.isArray(post.tags) ? [...post.tags] : [], commentCount: commentCount(state, post.id) };
}

function toDetail(state, post) {
  return { ...toSummary(state, post), body: post.body };
}

function toComment(post, comment) {
  return {
    id: comment.id,
    postSlug: post.slug,
    author: comment.author,
    body: comment.body,
    createdAt: comment.createdAt,
  };
}

function defaultCover(game) {
  return `/images/gallery/${game}-cover.jpg`;
}

function slugify(title) {
  const base = String(title)
    .normalize('NFKD')
    .replace(/[\u0300-\u036f]/g, '')
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-+|-+$/g, '')
    .slice(0, 80)
    .replace(/-+$/g, '');
  return base || 'post';
}

function slugExists(state, slug, excludeId = null) {
  return state.posts.some((p) => p.slug === slug && p.id !== excludeId);
}

function uniqueSlug(state, base, excludeId = null) {
  const root = base.slice(0, 80) || 'post';
  if (!slugExists(state, root, excludeId)) return root;
  for (let n = 2; n < 100000; n += 1) {
    const suffix = `-${n}`;
    const stem = root.slice(0, 80 - suffix.length).replace(/-+$/g, '');
    const candidate = `${stem}${suffix}`;
    if (!slugExists(state, candidate, excludeId)) return candidate;
  }
  return `${root.slice(0, 60)}-${Date.now().toString(36)}`;
}

function hasOwn(obj, key) {
  return Object.prototype.hasOwnProperty.call(obj, key) && obj[key] !== undefined;
}

function str(raw) {
  return typeof raw === 'string' ? raw : '';
}

function clampInt(raw, fallback, min, max) {
  if (raw === undefined || raw === null || raw === '') return fallback;
  const n = Number(raw);
  if (!Number.isFinite(n)) return fallback;
  return Math.min(max, Math.max(min, Math.trunc(n)));
}

/* -------------------------------------------------------------------------- */
/* Post validation (ported from backend/src/app.js)                            */
/* -------------------------------------------------------------------------- */

function validatePostFields(raw, { partial }) {
  const fields = {};
  const values = {};

  if (hasOwn(raw, 'title') || !partial) {
    const v = raw.title;
    if (typeof v !== 'string' || v.trim() === '') fields.title = 'title is required';
    else if (v.trim().length < 4 || v.trim().length > 140)
      fields.title = 'title must be between 4 and 140 characters';
    else values.title = v.trim();
  }

  if (hasOwn(raw, 'excerpt') || !partial) {
    const v = raw.excerpt;
    if (typeof v !== 'string' || v.trim() === '') fields.excerpt = 'excerpt is required';
    else if (v.trim().length < 10 || v.trim().length > 300)
      fields.excerpt = 'excerpt must be between 10 and 300 characters';
    else values.excerpt = v.trim();
  }

  if (hasOwn(raw, 'body') || !partial) {
    const v = raw.body;
    if (typeof v !== 'string' || v.trim() === '') fields.body = 'body is required';
    else if (v.trim().length < 40 || v.trim().length > 30000)
      fields.body = 'body must be between 40 and 30000 characters';
    else values.body = v.trim();
  }

  if (hasOwn(raw, 'game') || !partial) {
    const g = typeof raw.game === 'string' ? raw.game.trim() : '';
    if (!g) fields.game = 'game is required';
    else if (!GAME_IDS.has(g)) fields.game = `game must be one of: ${[...GAME_IDS].join(', ')}`;
    else values.game = g;
  }

  if (partial) {
    if (hasOwn(raw, 'slug')) {
      if (typeof raw.slug !== 'string') fields.slug = 'slug must be a string';
      else {
        const s = raw.slug.trim();
        if (s === '') values.slug = null;
        else if (s.length > 80 || !SLUG_RE.test(s))
          fields.slug =
            'slug must be lowercase letters and numbers separated by single hyphens (max 80 characters)';
        else values.slug = s;
      }
    }
  } else if (raw.slug !== undefined && raw.slug !== null) {
    if (typeof raw.slug !== 'string') fields.slug = 'slug must be a string';
    else {
      const s = raw.slug.trim();
      if (s === '') values.slug = null;
      else if (s.length > 80 || !SLUG_RE.test(s))
        fields.slug =
          'slug must be lowercase letters and numbers separated by single hyphens (max 80 characters)';
      else values.slug = s;
    }
  } else {
    values.slug = null;
  }

  if (hasOwn(raw, 'cover')) {
    if (typeof raw.cover !== 'string') fields.cover = 'cover must be a string';
    else {
      const c = raw.cover.trim();
      if (c === '') values.cover = null;
      else if (
        c.length <= '/images/'.length ||
        c.length > 300 ||
        !c.startsWith('/images/') ||
        /[\s\u0000-\u001f\u007f]/.test(c) ||
        c.includes('..')
      )
        fields.cover = 'cover must be a local path starting with /images/';
      else values.cover = c;
    }
  } else if (!partial) {
    values.cover = null;
  }

  if (hasOwn(raw, 'coverAlt')) {
    if (typeof raw.coverAlt !== 'string') fields.coverAlt = 'coverAlt must be a string';
    else {
      const a = raw.coverAlt.trim();
      if (a === '') values.coverAlt = null;
      else if (a.length > 200) fields.coverAlt = 'coverAlt must be 200 characters or fewer';
      else values.coverAlt = a;
    }
  } else if (!partial) {
    values.coverAlt = null;
  }

  if (hasOwn(raw, 'tags')) {
    if (!Array.isArray(raw.tags)) fields.tags = 'tags must be an array of strings';
    else if (raw.tags.length > 6) fields.tags = 'tags may contain at most 6 items';
    else {
      const tags = [];
      let ok = true;
      for (const item of raw.tags) {
        if (typeof item !== 'string' || item.trim() === '') {
          fields.tags = 'each tag must be a non-empty string';
          ok = false;
          break;
        }
        const t = item.trim();
        if (t.length > 24) {
          fields.tags = 'each tag must be 24 characters or fewer';
          ok = false;
          break;
        }
        tags.push(t);
      }
      if (ok) values.tags = tags;
    }
  } else if (!partial) {
    values.tags = [];
  }

  for (const [key, fallback] of [
    ['author', 'Nectar Desk'],
    ['authorRole', 'Contributor'],
  ]) {
    if (hasOwn(raw, key) || !partial) {
      if (!hasOwn(raw, key)) values[key] = fallback;
      else if (typeof raw[key] !== 'string') fields[key] = `${key} must be a string`;
      else {
        const t = raw[key].trim();
        if (t.length < 2 || t.length > 60) fields[key] = `${key} must be between 2 and 60 characters`;
        else values[key] = t;
      }
    }
  }

  if (hasOwn(raw, 'readTime') || !partial) {
    if (!hasOwn(raw, 'readTime')) values.readTime = 5;
    else {
      let v = raw.readTime;
      if (typeof v === 'string' && /^\d{1,3}$/.test(v.trim())) v = Number(v.trim());
      if (typeof v !== 'number' || !Number.isInteger(v) || v < 1 || v > 60)
        fields.readTime = 'readTime must be an integer between 1 and 60';
      else values.readTime = v;
    }
  }

  if (hasOwn(raw, 'status') || !partial) {
    if (!hasOwn(raw, 'status')) values.status = 'draft';
    else if (raw.status !== 'draft' && raw.status !== 'published')
      fields.status = 'status must be "draft" or "published"';
    else values.status = raw.status;
  }

  if (hasOwn(raw, 'featured') || !partial) {
    if (!hasOwn(raw, 'featured')) values.featured = false;
    else {
      let v = raw.featured;
      if (v === 'true') v = true;
      else if (v === 'false') v = false;
      if (typeof v !== 'boolean') fields.featured = 'featured must be a boolean';
      else values.featured = v;
    }
  }

  return { fields, values };
}

/* -------------------------------------------------------------------------- */
/* Auth helpers                                                                */
/* -------------------------------------------------------------------------- */

function requireAuth(token) {
  if (!token) fail('Please sign in to continue.', { status: 401, code: 'NO_SESSION' });
  const tokens = readTokens();
  const exp = tokens[token];
  if (typeof exp !== 'number' || exp <= Date.now()) {
    if (typeof exp === 'number') {
      delete tokens[token];
      writeTokens(tokens);
    }
    fail('Invalid or expired session', { status: 401, code: 'UNAUTHORIZED' });
  }
  return { role: 'editor', expiresAt: new Date(exp).toISOString() };
}

/* -------------------------------------------------------------------------- */
/* Public API                                                                  */
/* -------------------------------------------------------------------------- */

export function createStaticApi() {
  function findPublishedBySlug(state, slug) {
    return state.posts.find((p) => p.slug === slug && p.status === 'published') || null;
  }

  return {
    health: (opts = {}) =>
      respond(opts, () => {
        const state = loadState();
        return {
          status: 'ok',
          service: 'nectar-api',
          mode: 'static',
          version: API_VERSION,
          uptime: 0,
          timestamp: new Date().toISOString(),
          database: 'browser-local',
          counts: {
            posts: state.posts.length,
            published: state.posts.filter((p) => p.status === 'published').length,
            drafts: state.posts.filter((p) => p.status !== 'published').length,
            comments: state.comments.length,
            gallery: seed.gallery.length,
            subscribers: seed.counts.subscribers + state.subscribers.length,
          },
        };
      }),

    getGames: (opts = {}) =>
      respond(opts, () => {
        const state = loadState();
        return seed.games.map((game) => ({
          ...game,
          postCount: state.posts.filter((p) => p.status === 'published' && p.game === game.id).length,
        }));
      }),

    getPosts: (params = {}, opts = {}) =>
      respond(opts, () => {
        const state = loadState();
        const q = str(params.q).trim().slice(0, 100).toLowerCase();
        const game = str(params.game).trim();
        const tag = str(params.tag).trim().toLowerCase();
        const sortRaw = str(params.sort).trim().toLowerCase();
        const limit = clampInt(params.limit, 12, 1, 50);
        const offset = clampInt(params.offset, 0, 0, Number.MAX_SAFE_INTEGER);

        let rows = state.posts.filter((p) => p.status === 'published');
        if (q) {
          rows = rows.filter((p) => {
            const hay = [p.title, p.excerpt, p.body, p.author];
            if (hay.some((s) => String(s || '').toLowerCase().includes(q))) return true;
            return (p.tags || []).some((t) => String(t).toLowerCase().includes(q));
          });
        }
        if (game) rows = rows.filter((p) => p.game === game);
        if (tag) rows = rows.filter((p) => (p.tags || []).some((t) => String(t).toLowerCase() === tag));

        const byLatest = (a, b) =>
          String(b.createdAt).localeCompare(String(a.createdAt)) || b.id - a.id;
        if (sortRaw === 'popular') {
          rows.sort((a, b) => b.likes - a.likes || b.views - a.views || byLatest(a, b));
        } else if (sortRaw === 'quick') {
          rows.sort((a, b) => a.readTime - b.readTime || byLatest(a, b));
        } else {
          rows.sort(byLatest);
        }

        const total = rows.length;
        const items = rows.slice(offset, offset + limit).map((p) => toSummary(state, p));
        return { items, total, limit, offset };
      }),

    getPost: (slug, opts = {}) =>
      respond(opts, () => {
        const state = loadState();
        const post = findPublishedBySlug(state, slug);
        if (!post) postNotFound();
        return toDetail(state, post);
      }),

    likePost: (slug, clientId, opts = {}) =>
      respond(opts, () => {
        const state = loadState();
        const cid = typeof clientId === 'string' ? clientId.trim() : '';
        if (cid.length < 6 || cid.length > 80) {
          validationError({ clientId: 'clientId must be a string between 6 and 80 characters' });
        }
        const post = findPublishedBySlug(state, slug);
        if (!post) postNotFound();

        const current = Array.isArray(state.likesByPostId[post.id]) ? state.likesByPostId[post.id] : [];
        let liked;
        if (current.includes(cid)) {
          state.likesByPostId[post.id] = current.filter((id) => id !== cid);
          post.likes = Math.max(0, post.likes - 1);
          liked = false;
        } else {
          state.likesByPostId[post.id] = [...current, cid];
          post.likes += 1;
          liked = true;
        }
        persist();
        return { liked, likes: post.likes };
      }),

    getComments: (slug, opts = {}) =>
      respond(opts, () => {
        const state = loadState();
        const post = findPublishedBySlug(state, slug);
        if (!post) postNotFound();
        const items = state.comments
          .filter((c) => c.postId === post.id)
          .sort((a, b) => String(b.createdAt).localeCompare(String(a.createdAt)) || b.id - a.id)
          .map((c) => toComment(post, c));
        return { items, total: items.length };
      }),

    addComment: (slug, { author, body } = {}, opts = {}) =>
      respond(opts, () => {
        const state = loadState();
        const fields = {};
        const a = typeof author === 'string' ? author.trim() : '';
        const text = typeof body === 'string' ? body.trim() : '';
        if (a.length < 2 || a.length > 40) fields.author = 'author must be between 2 and 40 characters';
        if (text.length < 2 || text.length > 800) fields.body = 'body must be between 2 and 800 characters';
        if (Object.keys(fields).length) validationError(fields);

        const post = findPublishedBySlug(state, slug);
        if (!post) postNotFound();

        const comment = {
          id: state.nextCommentId++,
          postId: post.id,
          author: a,
          body: text,
          createdAt: new Date().toISOString(),
        };
        state.comments.push(comment);
        persist();
        return { comment: toComment(post, comment) };
      }),

    subscribe: (email, opts = {}) =>
      respond(opts, () => {
        const state = loadState();
        const value = typeof email === 'string' ? email.trim().toLowerCase() : '';
        if (value.length === 0 || value.length > 254 || !EMAIL_RE.test(value)) {
          validationError({ email: 'Please enter a valid email address' });
        }
        if (state.subscribers.includes(value)) return { ok: true, alreadySubscribed: true };
        state.subscribers.push(value);
        persist();
        return { ok: true, alreadySubscribed: false };
      }),

    getSubscribersCount: (opts = {}) =>
      respond(opts, () => {
        const state = loadState();
        return { count: seed.counts.subscribers + state.subscribers.length };
      }),

    getGallery: (params = {}, opts = {}) =>
      respond(opts, () => {
        const game = str(params.game).trim();
        const featuredOnly = str(params.featured).trim().toLowerCase() === 'true';
        let items = seed.gallery.filter((item) => {
          if (game && item.game !== game) return false;
          if (featuredOnly && !item.featured) return false;
          return true;
        });
        items = items
          .slice()
          .sort((a, b) => a.order - b.order || a.id - b.id)
          .map((item) => ({ ...item }));
        return { items, total: items.length };
      }),

    login: (password, opts = {}) =>
      respond(opts, () => {
        if (typeof password !== 'string' || password !== STATIC_PASSWORD) {
          fail('Invalid passphrase', { status: 401, code: 'INVALID_CREDENTIALS' });
        }
        const expiresAtMs = Date.now() + TOKEN_TTL_MS;
        const rand =
          typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function'
            ? crypto.randomUUID()
            : Math.random().toString(36).slice(2);
        const token = `static.${rand}`;
        const tokens = readTokens();
        const now = Date.now();
        for (const [key, exp] of Object.entries(tokens)) {
          if (typeof exp !== 'number' || exp <= now) delete tokens[key];
        }
        tokens[token] = expiresAtMs;
        writeTokens(tokens);
        return { token, expiresAt: new Date(expiresAtMs).toISOString(), role: 'editor' };
      }),

    me: (token, opts = {}) =>
      respond(opts, () => {
        const auth = requireAuth(token);
        return { authenticated: true, role: auth.role, expiresAt: auth.expiresAt };
      }),

    adminList: (token, opts = {}) =>
      respond(opts, () => {
        requireAuth(token);
        const state = loadState();
        const items = state.posts
          .slice()
          .sort((a, b) => String(b.updatedAt).localeCompare(String(a.updatedAt)) || b.id - a.id)
          .map((p) => toSummary(state, p));
        return { items, total: items.length };
      }),

    adminGetPost: (id, token, opts = {}) =>
      respond(opts, () => {
        requireAuth(token);
        const state = loadState();
        const post = state.posts.find((p) => String(p.id) === String(id));
        if (!post) postNotFound();
        return { post: toDetail(state, post) };
      }),

    createPost: (payload, token, opts = {}) =>
      respond(opts, () => {
        requireAuth(token);
        const state = loadState();
        const raw = payload && typeof payload === 'object' && !Array.isArray(payload) ? payload : {};
        const { fields, values } = validatePostFields(raw, { partial: false });
        if (Object.keys(fields).length) validationError(fields);

        if (values.slug && slugExists(state, values.slug)) {
          fail('Slug already exists', { status: 409, code: 'SLUG_TAKEN', fields: { slug: 'Slug already exists' } });
        }
        const slug = values.slug || uniqueSlug(state, slugify(values.title));
        const now = new Date().toISOString();
        const post = {
          id: state.nextPostId++,
          slug,
          title: values.title,
          excerpt: values.excerpt,
          body: values.body,
          cover: values.cover === null ? defaultCover(values.game) : values.cover,
          coverAlt: values.coverAlt === null ? values.title : values.coverAlt,
          game: values.game,
          tags: values.tags,
          author: values.author,
          authorRole: values.authorRole,
          readTime: values.readTime,
          status: values.status,
          featured: Boolean(values.featured),
          views: 0,
          likes: 0,
          createdAt: now,
          updatedAt: now,
        };
        state.posts.push(post);
        persist();
        return { post: toDetail(state, post) };
      }),

    updatePost: (id, payload, token, opts = {}) =>
      respond(opts, () => {
        requireAuth(token);
        const state = loadState();
        const existing = state.posts.find((p) => String(p.id) === String(id));
        if (!existing) postNotFound();
        const raw = payload && typeof payload === 'object' && !Array.isArray(payload) ? payload : {};
        const { fields, values } = validatePostFields(raw, { partial: true });
        if (Object.keys(fields).length) validationError(fields);

        const game = values.game ?? existing.game;
        const merged = {
          title: values.title ?? existing.title,
          excerpt: values.excerpt ?? existing.excerpt,
          body: values.body ?? existing.body,
          game,
          cover:
            values.cover === null ? defaultCover(game) : values.cover ?? existing.cover,
          coverAlt:
            values.coverAlt === null
              ? values.title ?? existing.title
              : values.coverAlt ?? existing.coverAlt,
          tags: values.tags ?? existing.tags,
          author: values.author ?? existing.author,
          authorRole: values.authorRole ?? existing.authorRole,
          readTime: values.readTime ?? existing.readTime,
          status: values.status ?? existing.status,
          featured: values.featured ?? existing.featured,
        };

        let slug = existing.slug;
        if (typeof values.slug === 'string') {
          if (values.slug !== existing.slug && slugExists(state, values.slug, existing.id)) {
            fail('Slug already exists', { status: 409, code: 'SLUG_TAKEN', fields: { slug: 'Slug already exists' } });
          }
          slug = values.slug;
        } else if (values.slug === null) {
          slug = uniqueSlug(state, slugify(merged.title), existing.id);
        }

        Object.assign(existing, merged, {
          slug,
          updatedAt: new Date().toISOString(),
        });
        persist();
        return { post: toDetail(state, existing) };
      }),

    deletePost: (id, token, opts = {}) =>
      respond(opts, () => {
        requireAuth(token);
        const state = loadState();
        const index = state.posts.findIndex((p) => String(p.id) === String(id));
        if (index === -1) postNotFound();
        const [removed] = state.posts.splice(index, 1);
        state.comments = state.comments.filter((c) => c.postId !== removed.id);
        delete state.likesByPostId[removed.id];
        persist();
        return null;
      }),
  };
}
