import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import express from 'express';
import cors from 'cors';

import { GAMES, GAME_ID_SET } from './games.js';
import {
  TOKEN_ROLE,
  checkPassword,
  signToken,
  requireAuth,
} from './auth.js';
import { withTransaction } from './db.js';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const DIST_DIR = path.resolve(__dirname, '../../frontend/dist');
const INDEX_HTML = path.join(DIST_DIR, 'index.html');

const API_VERSION = '1.0.0';
const SLUG_RE = /^[a-z0-9]+(?:-[a-z0-9]+)*$/;
const EMAIL_RE =
  /^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)+$/;

const SUMMARY_COLUMNS = `p.id, p.slug, p.title, p.excerpt, p.cover, p.cover_alt, p.game, p.tags,
  p.author, p.author_role, p.read_time, p.status, p.featured, p.views, p.likes, p.created_at, p.updated_at,
  (SELECT COUNT(*) FROM comments c WHERE c.post_id = p.id) AS comment_count`;

/* ------------------------------------------------------------------ */
/* Small helpers                                                       */
/* ------------------------------------------------------------------ */

function defaultCover(game) {
  return `/images/gallery/${game}-cover.jpg`;
}

function parseTags(text) {
  try {
    const parsed = JSON.parse(text);
    return Array.isArray(parsed) ? parsed.filter((t) => typeof t === 'string') : [];
  } catch {
    return [];
  }
}

function mapSummary(row) {
  return {
    id: row.id,
    slug: row.slug,
    title: row.title,
    excerpt: row.excerpt,
    cover: row.cover,
    coverAlt: row.cover_alt,
    game: row.game,
    tags: parseTags(row.tags),
    author: row.author,
    authorRole: row.author_role,
    readTime: row.read_time,
    status: row.status,
    featured: Boolean(row.featured),
    createdAt: row.created_at,
    updatedAt: row.updated_at,
    views: row.views,
    likes: row.likes,
    commentCount: row.comment_count ?? 0,
  };
}

function mapDetail(row) {
  return { ...mapSummary(row), body: row.body };
}

function mapComment(row) {
  return {
    id: row.id,
    postSlug: row.post_slug,
    author: row.author,
    body: row.body,
    createdAt: row.created_at,
  };
}

function mapGalleryItem(row) {
  return {
    id: row.id,
    file: row.file,
    src: `/images/gallery/${row.file}`,
    title: row.title,
    game: row.game,
    credit: row.credit,
    sourceUrl: row.source_url,
    caption: row.caption,
    orientation: row.orientation,
    order: row.sort_order,
    featured: Boolean(row.featured),
  };
}

function readBody(req) {
  const body = req.body;
  if (body === undefined || body === null) return {};
  if (typeof body !== 'object' || Array.isArray(body)) return null;
  return body;
}

function hasOwn(obj, key) {
  return Object.prototype.hasOwnProperty.call(obj, key) && obj[key] !== undefined;
}

function firstString(value) {
  if (Array.isArray(value)) value = value[0];
  return typeof value === 'string' ? value : '';
}

function clampInt(raw, fallback, min, max) {
  if (Array.isArray(raw)) raw = raw[0];
  if (raw === undefined || raw === null || raw === '') return fallback;
  const n = Number(raw);
  if (!Number.isFinite(n)) return fallback;
  return Math.min(max, Math.max(min, Math.trunc(n)));
}

function parseId(raw) {
  return typeof raw === 'string' && /^\d{1,15}$/.test(raw) ? Number(raw) : null;
}

function sendValidationError(res, fields) {
  const keys = Object.keys(fields);
  const first = keys.length ? fields[keys[0]] : 'Validation failed';
  return res.status(400).json({ error: first, code: 'VALIDATION_ERROR', fields });
}

function sendInvalidBody(res) {
  return res.status(400).json({
    error: 'Request body must be a JSON object',
    code: 'INVALID_BODY',
  });
}

function sendPostNotFound(res) {
  return res.status(404).json({ error: 'Post not found', code: 'POST_NOT_FOUND' });
}

function sendSlugTaken(res) {
  return res
    .status(409)
    .json({ error: 'Slug already exists', code: 'SLUG_TAKEN', fields: { slug: 'Slug already exists' } });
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

function slugExists(db, slug, excludeId = null) {
  const row =
    excludeId == null
      ? db.prepare('SELECT 1 AS x FROM posts WHERE slug = ?').get(slug)
      : db.prepare('SELECT 1 AS x FROM posts WHERE slug = ? AND id != ?').get(slug, excludeId);
  return row !== undefined;
}

function uniqueSlug(db, base, excludeId = null) {
  const root = base.slice(0, 80) || 'post';
  if (!slugExists(db, root, excludeId)) return root;
  for (let n = 2; n < 100000; n += 1) {
    const suffix = `-${n}`;
    const stem = root.slice(0, 80 - suffix.length).replace(/-+$/g, '');
    const candidate = `${stem}${suffix}`;
    if (!slugExists(db, candidate, excludeId)) return candidate;
  }
  return `${root.slice(0, 60)}-${Date.now().toString(36)}`;
}

/* ------------------------------------------------------------------ */
/* Rate limiting (in-memory, per IP)                                   */
/* ------------------------------------------------------------------ */

function createRateLimiter({ windowMs = 60_000, max = 120 } = {}) {
  const hits = new Map();
  const middleware = (req, res, next) => {
    const key = req.ip || req.socket?.remoteAddress || 'unknown';
    const now = Date.now();
    let entry = hits.get(key);
    if (!entry || entry.resetAt <= now) {
      entry = { count: 0, resetAt: now + windowMs };
      hits.set(key, entry);
    }
    entry.count += 1;
    if (hits.size > 2000) {
      for (const [k, v] of hits) {
        if (v.resetAt <= now) hits.delete(k);
      }
    }
    if (entry.count > max) {
      res.setHeader('Retry-After', String(Math.max(1, Math.ceil((entry.resetAt - now) / 1000))));
      return res.status(429).json({
        error: 'Too many requests. Please slow down and try again shortly.',
        code: 'RATE_LIMITED',
      });
    }
    return next();
  };
  middleware.reset = () => hits.clear();
  return middleware;
}

/* ------------------------------------------------------------------ */
/* Post validation                                                     */
/* ------------------------------------------------------------------ */

/**
 * Validate POST / PUT payloads. Returns { fields, values }.
 * `values` only contains validated, provided fields (plus defaults on create).
 * Sentinel `null` for cover / coverAlt / slug means "reset to default / derive".
 */
function validatePostFields(raw, { partial, existing = null }) {
  const fields = {};
  const values = {};

  // title
  if (hasOwn(raw, 'title') || (!partial && raw.title !== null)) {
    const v = raw.title;
    if (typeof v !== 'string' || v.trim() === '') {
      fields.title = 'title is required';
    } else {
      const t = v.trim();
      if (t.length < 4 || t.length > 140) fields.title = 'title must be between 4 and 140 characters';
      else values.title = t;
    }
  }

  // excerpt
  if (hasOwn(raw, 'excerpt') || (!partial && raw.excerpt !== null)) {
    const v = raw.excerpt;
    if (typeof v !== 'string' || v.trim() === '') {
      fields.excerpt = 'excerpt is required';
    } else {
      const t = v.trim();
      if (t.length < 10 || t.length > 300) fields.excerpt = 'excerpt must be between 10 and 300 characters';
      else values.excerpt = t;
    }
  }

  // body
  if (hasOwn(raw, 'body') || (!partial && raw.body !== null)) {
    const v = raw.body;
    if (typeof v !== 'string' || v.trim() === '') {
      fields.body = 'body is required';
    } else {
      const t = v.trim();
      if (t.length < 40 || t.length > 30000) fields.body = 'body must be between 40 and 30000 characters';
      else values.body = t;
    }
  }

  // game
  if (hasOwn(raw, 'game') || (!partial && raw.game !== null)) {
    const v = raw.game;
    const g = typeof v === 'string' ? v.trim() : '';
    if (!g) fields.game = 'game is required';
    else if (!GAME_ID_SET.has(g)) fields.game = `game must be one of: ${[...GAME_ID_SET].join(', ')}`;
    else values.game = g;
  }

  // slug
  if (partial) {
    if (hasOwn(raw, 'slug')) {
      if (typeof raw.slug !== 'string') {
        fields.slug = 'slug must be a string';
      } else {
        const s = raw.slug.trim();
        if (s === '') values.slug = null; // derive from title
        else if (s.length > 80 || !SLUG_RE.test(s)) {
          fields.slug = 'slug must be lowercase letters and numbers separated by single hyphens (max 80 characters)';
        } else values.slug = s;
      }
    }
  } else if (raw.slug !== undefined && raw.slug !== null) {
    if (typeof raw.slug !== 'string') {
      fields.slug = 'slug must be a string';
    } else {
      const s = raw.slug.trim();
      if (s === '') values.slug = null; // derive from title
      else if (s.length > 80 || !SLUG_RE.test(s)) {
        fields.slug = 'slug must be lowercase letters and numbers separated by single hyphens (max 80 characters)';
      } else values.slug = s;
    }
  } else {
    values.slug = null; // derive from title
  }

  // cover
  if (hasOwn(raw, 'cover')) {
    if (typeof raw.cover !== 'string') {
      fields.cover = 'cover must be a string';
    } else {
      const c = raw.cover.trim();
      if (c === '') {
        values.cover = null; // default for game
      } else if (c.length <= '/images/'.length || c.length > 300 || !c.startsWith('/images/') || /[\s\u0000-\u001f\u007f]/.test(c) || c.includes('..')) {
        fields.cover = 'cover must be a local path starting with /images/';
      } else {
        values.cover = c;
      }
    }
  } else if (!partial) {
    values.cover = null;
  }

  // coverAlt
  if (hasOwn(raw, 'coverAlt')) {
    if (typeof raw.coverAlt !== 'string') {
      fields.coverAlt = 'coverAlt must be a string';
    } else {
      const a = raw.coverAlt.trim();
      if (a === '') values.coverAlt = null; // default to title
      else if (a.length > 200) fields.coverAlt = 'coverAlt must be 200 characters or fewer';
      else values.coverAlt = a;
    }
  } else if (!partial) {
    values.coverAlt = null;
  }

  // tags
  if (hasOwn(raw, 'tags')) {
    if (!Array.isArray(raw.tags)) {
      fields.tags = 'tags must be an array of strings';
    } else if (raw.tags.length > 6) {
      fields.tags = 'tags may contain at most 6 items';
    } else {
      const tags = [];
      for (let i = 0; i < raw.tags.length; i += 1) {
        const item = raw.tags[i];
        if (typeof item !== 'string' || item.trim() === '') {
          fields.tags = 'each tag must be a non-empty string';
          break;
        }
        const t = item.trim();
        if (t.length > 24) {
          fields.tags = 'each tag must be 24 characters or fewer';
          break;
        }
        tags.push(t);
      }
      if (!fields.tags) values.tags = tags;
    }
  } else if (!partial) {
    values.tags = [];
  }

  // author / authorRole
  for (const [key, label, fallback] of [
    ['author', 'author', 'Nectar Desk'],
    ['authorRole', 'authorRole', 'Contributor'],
  ]) {
    if (hasOwn(raw, key) || !partial) {
      if (!hasOwn(raw, key)) {
        values[key] = fallback;
      } else if (typeof raw[key] !== 'string') {
        fields[key] = `${label} must be a string`;
      } else {
        const t = raw[key].trim();
        if (t.length < 2 || t.length > 60) fields[key] = `${label} must be between 2 and 60 characters`;
        else values[key] = t;
      }
    }
  }

  // readTime
  if (hasOwn(raw, 'readTime') || !partial) {
    if (!hasOwn(raw, 'readTime')) {
      values.readTime = 5;
    } else {
      let v = raw.readTime;
      if (typeof v === 'string' && /^\d{1,3}$/.test(v.trim())) v = Number(v.trim());
      if (typeof v !== 'number' || !Number.isInteger(v) || v < 1 || v > 60) {
        fields.readTime = 'readTime must be an integer between 1 and 60';
      } else {
        values.readTime = v;
      }
    }
  }

  // status
  if (hasOwn(raw, 'status') || !partial) {
    if (!hasOwn(raw, 'status')) {
      values.status = 'draft';
    } else if (raw.status !== 'draft' && raw.status !== 'published') {
      fields.status = 'status must be "draft" or "published"';
    } else {
      values.status = raw.status;
    }
  }

  // featured
  if (hasOwn(raw, 'featured') || !partial) {
    if (!hasOwn(raw, 'featured')) {
      values.featured = false;
    } else {
      let v = raw.featured;
      if (v === 'true') v = true;
      else if (v === 'false') v = false;
      if (typeof v !== 'boolean') fields.featured = 'featured must be a boolean';
      else values.featured = v;
    }
  }

  return { fields, values };
}

/* ------------------------------------------------------------------ */
/* App factory                                                         */
/* ------------------------------------------------------------------ */

export function createApp(db) {
  const app = express();
  app.disable('x-powered-by');
  app.use(cors());
  app.use((req, res, next) => {
    res.setHeader('X-Content-Type-Options', 'nosniff');
    next();
  });
  app.use(express.json({ limit: '1mb' }));

  const loginLimiter = createRateLimiter({ windowMs: 60_000, max: 120 });
  const writeLimiter = createRateLimiter({ windowMs: 60_000, max: 240 });

  const selectSummaryBySlug = db.prepare(
    `SELECT ${SUMMARY_COLUMNS} FROM posts p WHERE p.slug = ? AND p.status = 'published'`
  );
  const selectDetailById = db.prepare(
    `SELECT ${SUMMARY_COLUMNS}, p.body FROM posts p WHERE p.id = ?`
  );

  /* ---------------------------- Health ---------------------------- */

  app.get('/api/health', (req, res) => {
    const row = db
      .prepare(
        `SELECT
           (SELECT COUNT(*) FROM posts) AS posts,
           (SELECT COUNT(*) FROM posts WHERE status = 'published') AS published,
           (SELECT COUNT(*) FROM posts WHERE status != 'published') AS drafts,
           (SELECT COUNT(*) FROM comments) AS comments,
           (SELECT COUNT(*) FROM gallery) AS gallery,
           (SELECT COUNT(*) FROM subscribers) AS subscribers`
      )
      .get();
    res.json({
      status: 'ok',
      service: 'nectar-api',
      version: API_VERSION,
      uptime: Math.round(process.uptime() * 100) / 100,
      timestamp: new Date().toISOString(),
      database: 'connected',
      counts: {
        posts: row.posts,
        published: row.published,
        drafts: row.drafts,
        comments: row.comments,
        gallery: row.gallery,
        subscribers: row.subscribers,
      },
    });
  });

  /* ----------------------------- Games ----------------------------- */

  const countPublishedByGame = db.prepare(
    `SELECT game, COUNT(*) AS n FROM posts WHERE status = 'published' GROUP BY game`
  );

  app.get('/api/games', (req, res) => {
    const counts = new Map();
    for (const row of countPublishedByGame.all()) counts.set(row.game, row.n);
    res.json(GAMES.map((game) => ({ ...game, postCount: counts.get(game.id) ?? 0 })));
  });

  /* ----------------------------- Posts ----------------------------- */

  app.get('/api/posts', (req, res) => {
    const q = firstString(req.query.q).trim().slice(0, 100);
    const game = firstString(req.query.game).trim();
    const tag = firstString(req.query.tag).trim();
    const sortRaw = firstString(req.query.sort).trim().toLowerCase();
    const limit = clampInt(req.query.limit, 12, 1, 50);
    const offset = clampInt(req.query.offset, 0, 0, Number.MAX_SAFE_INTEGER);

    const where = ["p.status = 'published'"];
    const params = [];

    if (q) {
      const pattern = `%${q.toLowerCase().replace(/[\\%_]/g, (m) => `\\${m}`)}%`;
      where.push(
        `(lower(p.title) LIKE ? ESCAPE '\\' OR lower(p.excerpt) LIKE ? ESCAPE '\\' OR lower(p.body) LIKE ? ESCAPE '\\' OR lower(p.author) LIKE ? ESCAPE '\\' OR EXISTS (SELECT 1 FROM json_each(p.tags) je WHERE lower(je.value) LIKE ? ESCAPE '\\'))`
      );
      params.push(pattern, pattern, pattern, pattern, pattern);
    }
    if (game) {
      where.push('p.game = ?');
      params.push(game);
    }
    if (tag) {
      where.push("EXISTS (SELECT 1 FROM json_each(p.tags) je WHERE lower(je.value) = lower(?))");
      params.push(tag);
    }

    let orderBy = 'p.created_at DESC, p.id DESC';
    if (sortRaw === 'popular') orderBy = 'p.likes DESC, p.views DESC, p.created_at DESC, p.id DESC';
    else if (sortRaw === 'quick') orderBy = 'p.read_time ASC, p.created_at DESC, p.id DESC';

    const whereSql = where.join(' AND ');
    const total = db.prepare(`SELECT COUNT(*) AS n FROM posts p WHERE ${whereSql}`).get(...params).n;
    const rows = db
      .prepare(`SELECT ${SUMMARY_COLUMNS} FROM posts p WHERE ${whereSql} ORDER BY ${orderBy} LIMIT ? OFFSET ?`)
      .all(...params, limit, offset);

    res.json({ items: rows.map(mapSummary), total, limit, offset });
  });

  app.post('/api/posts/:slug/like', writeLimiter, (req, res) => {
    const body = readBody(req);
    if (!body) return sendInvalidBody(res);

    const clientId = typeof body.clientId === 'string' ? body.clientId.trim() : '';
    if (clientId.length < 6 || clientId.length > 80) {
      return sendValidationError(res, {
        clientId: 'clientId must be a string between 6 and 80 characters',
      });
    }

    const post = selectSummaryBySlug.get(req.params.slug);
    if (!post) return sendPostNotFound(res);

    const result = withTransaction(db, () => {
      const existing = db
        .prepare('SELECT id FROM post_likes WHERE post_id = ? AND client_id = ?')
        .get(post.id, clientId);
      let liked;
      if (existing) {
        db.prepare('DELETE FROM post_likes WHERE id = ?').run(existing.id);
        db.prepare(
          'UPDATE posts SET likes = CASE WHEN likes > 0 THEN likes - 1 ELSE 0 END WHERE id = ?'
        ).run(post.id);
        liked = false;
      } else {
        db.prepare('INSERT INTO post_likes (post_id, client_id, created_at) VALUES (?, ?, ?)').run(
          post.id,
          clientId,
          new Date().toISOString()
        );
        db.prepare('UPDATE posts SET likes = likes + 1 WHERE id = ?').run(post.id);
        liked = true;
      }
      const likes = db.prepare('SELECT likes FROM posts WHERE id = ?').get(post.id).likes;
      return { liked, likes };
    });

    return res.json(result);
  });

  app.get('/api/posts/:slug/comments', (req, res) => {
    const post = selectSummaryBySlug.get(req.params.slug);
    if (!post) return sendPostNotFound(res);
    const rows = db
      .prepare(
        `SELECT c.id, c.author, c.body, c.created_at FROM comments c
         WHERE c.post_id = ? ORDER BY c.created_at DESC, c.id DESC`
      )
      .all(post.id);
    const items = rows.map((r) => mapComment({ ...r, post_slug: post.slug }));
    res.json({ items, total: items.length });
  });

  app.post('/api/posts/:slug/comments', writeLimiter, (req, res) => {
    const body = readBody(req);
    if (!body) return sendInvalidBody(res);

    const fields = {};
    const author = typeof body.author === 'string' ? body.author.trim() : '';
    const text = typeof body.body === 'string' ? body.body.trim() : '';
    if (author.length < 2 || author.length > 40) {
      fields.author = 'author must be between 2 and 40 characters';
    }
    if (text.length < 2 || text.length > 800) {
      fields.body = 'body must be between 2 and 800 characters';
    }
    if (Object.keys(fields).length) return sendValidationError(res, fields);

    const post = selectSummaryBySlug.get(req.params.slug);
    if (!post) return sendPostNotFound(res);

    const createdAt = new Date().toISOString();
    const info = db
      .prepare('INSERT INTO comments (post_id, author, body, created_at) VALUES (?, ?, ?, ?)')
      .run(post.id, author, text, createdAt);

    const comment = mapComment({
      id: Number(info.lastInsertRowid),
      post_slug: post.slug,
      author,
      body: text,
      created_at: createdAt,
    });
    return res.status(201).json({ comment });
  });

  app.get('/api/posts/:slug', (req, res) => {
    const row = db
      .prepare(`SELECT ${SUMMARY_COLUMNS}, p.body FROM posts p WHERE p.slug = ? AND p.status = 'published'`)
      .get(req.params.slug);
    if (!row) return sendPostNotFound(res);
    return res.json(mapDetail(row));
  });

  /* -------------------------- Subscribers -------------------------- */

  app.post('/api/subscribers', writeLimiter, (req, res) => {
    const body = readBody(req);
    if (!body) return sendInvalidBody(res);

    const rawEmail = typeof body.email === 'string' ? body.email.trim().toLowerCase() : '';
    if (rawEmail.length === 0 || rawEmail.length > 254 || !EMAIL_RE.test(rawEmail)) {
      return sendValidationError(res, { email: 'Please enter a valid email address' });
    }

    const info = db
      .prepare('INSERT INTO subscribers (email, created_at) VALUES (?, ?) ON CONFLICT(email) DO NOTHING')
      .run(rawEmail, new Date().toISOString());

    if (info.changes > 0) {
      return res.status(201).json({ ok: true, alreadySubscribed: false });
    }
    return res.status(200).json({ ok: true, alreadySubscribed: true });
  });

  app.get('/api/subscribers/count', (req, res) => {
    const count = db.prepare('SELECT COUNT(*) AS n FROM subscribers').get().n;
    res.json({ count });
  });

  /* ---------------------------- Gallery ---------------------------- */

  app.get('/api/gallery', (req, res) => {
    const game = firstString(req.query.game).trim();
    const featuredRaw = firstString(req.query.featured).trim().toLowerCase();
    const featuredOnly = featuredRaw === 'true';

    const where = [];
    const params = [];
    if (game) {
      where.push('game = ?');
      params.push(game);
    }
    if (featuredOnly) where.push('featured = 1');
    const whereSql = where.length ? `WHERE ${where.join(' AND ')}` : '';

    const rows = db
      .prepare(`SELECT * FROM gallery ${whereSql} ORDER BY sort_order ASC, id ASC`)
      .all(...params);
    const items = rows.map(mapGalleryItem);
    res.json({ items, total: items.length });
  });

  /* ----------------------------- Auth ------------------------------ */

  app.post('/api/auth/login', loginLimiter, (req, res) => {
    const body = readBody(req);
    if (!body) return sendInvalidBody(res);

    if (!checkPassword(body.password)) {
      return res.status(401).json({ error: 'Invalid passphrase', code: 'INVALID_CREDENTIALS' });
    }
    const { token, expiresAt, role } = signToken();
    return res.json({ token, expiresAt, role });
  });

  app.get('/api/auth/me', requireAuth, (req, res) => {
    res.json({ authenticated: true, role: req.auth.role || TOKEN_ROLE, expiresAt: req.auth.expiresAt });
  });

  /* ----------------------------- Admin ----------------------------- */

  app.get('/api/admin/posts', requireAuth, (req, res) => {
    const rows = db
      .prepare(`SELECT ${SUMMARY_COLUMNS} FROM posts p ORDER BY p.updated_at DESC, p.id DESC`)
      .all();
    const items = rows.map(mapSummary);
    res.json({ items, total: items.length });
  });

  // Full post (including body) for any status, so Studio can reopen drafts
  // from a different browser/device instead of relying on local cache.
  app.get('/api/admin/posts/:id', requireAuth, (req, res) => {
    const id = parseId(req.params.id);
    if (id === null) return sendPostNotFound(res);
    const row = selectDetailById.get(id);
    if (!row) return sendPostNotFound(res);
    return res.json({ post: mapDetail(row) });
  });

  app.post('/api/posts', requireAuth, (req, res) => {
    const body = readBody(req);
    if (!body) return sendInvalidBody(res);

    const { fields, values } = validatePostFields(body, { partial: false });
    if (Object.keys(fields).length) return sendValidationError(res, fields);

    if (values.slug && slugExists(db, values.slug)) return sendSlugTaken(res);
    const slug = values.slug || uniqueSlug(db, slugify(values.title));

    const now = new Date().toISOString();
    const cover = values.cover === null ? defaultCover(values.game) : values.cover;
    const coverAlt = values.coverAlt === null ? values.title : values.coverAlt;

    const info = db
      .prepare(
        `INSERT INTO posts
           (slug, title, excerpt, body, cover, cover_alt, game, tags, author, author_role,
            read_time, status, featured, views, likes, created_at, updated_at)
         VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 0, ?, ?)`
      )
      .run(
        slug,
        values.title,
        values.excerpt,
        values.body,
        cover,
        coverAlt,
        values.game,
        JSON.stringify(values.tags),
        values.author,
        values.authorRole,
        values.readTime,
        values.status,
        values.featured ? 1 : 0,
        now,
        now
      );

    const row = selectDetailById.get(Number(info.lastInsertRowid));
    res.status(201).json({ post: mapDetail(row) });
  });

  app.put('/api/posts/:id', requireAuth, (req, res) => {
    const id = parseId(req.params.id);
    if (id === null) return sendPostNotFound(res);
    const existing = db.prepare('SELECT * FROM posts WHERE id = ?').get(id);
    if (!existing) return sendPostNotFound(res);

    const body = readBody(req);
    if (!body) return sendInvalidBody(res);

    const { fields, values } = validatePostFields(body, { partial: true, existing });
    if (Object.keys(fields).length) return sendValidationError(res, fields);

    const merged = {
      title: values.title ?? existing.title,
      excerpt: values.excerpt ?? existing.excerpt,
      body: values.body ?? existing.body,
      game: values.game ?? existing.game,
      cover:
        values.cover === null
          ? defaultCover(values.game ?? existing.game)
          : values.cover ?? existing.cover,
      coverAlt:
        values.coverAlt === null
          ? values.title ?? existing.title
          : values.coverAlt ?? existing.cover_alt,
      tags: values.tags ?? parseTags(existing.tags),
      author: values.author ?? existing.author,
      authorRole: values.authorRole ?? existing.author_role,
      readTime: values.readTime ?? existing.read_time,
      status: values.status ?? existing.status,
      featured: values.featured ?? Boolean(existing.featured),
    };

    let slug = existing.slug;
    if (typeof values.slug === 'string') {
      if (values.slug !== existing.slug && slugExists(db, values.slug, id)) return sendSlugTaken(res);
      slug = values.slug;
    } else if (values.slug === null) {
      slug = uniqueSlug(db, slugify(merged.title), id);
    }

    const updatedAt = new Date().toISOString();
    db.prepare(
      `UPDATE posts SET
         slug = ?, title = ?, excerpt = ?, body = ?, cover = ?, cover_alt = ?, game = ?, tags = ?,
         author = ?, author_role = ?, read_time = ?, status = ?, featured = ?, updated_at = ?
       WHERE id = ?`
    ).run(
      slug,
      merged.title,
      merged.excerpt,
      merged.body,
      merged.cover,
      merged.coverAlt,
      merged.game,
      JSON.stringify(merged.tags),
      merged.author,
      merged.authorRole,
      merged.readTime,
      merged.status,
      merged.featured ? 1 : 0,
      updatedAt,
      id
    );

    const row = selectDetailById.get(id);
    return res.json({ post: mapDetail(row) });
  });

  app.delete('/api/posts/:id', requireAuth, (req, res) => {
    const id = parseId(req.params.id);
    if (id === null) return sendPostNotFound(res);
    const existing = db.prepare('SELECT id FROM posts WHERE id = ?').get(id);
    if (!existing) return sendPostNotFound(res);

    withTransaction(db, () => {
      db.prepare('DELETE FROM post_likes WHERE post_id = ?').run(id);
      db.prepare('DELETE FROM comments WHERE post_id = ?').run(id);
      db.prepare('DELETE FROM posts WHERE id = ?').run(id);
    });
    return res.status(204).end();
  });

  /* ------------------------- Unknown /api 404 ---------------------- */

  app.use('/api', (req, res) => {
    res.status(404).json({ error: 'API endpoint not found', code: 'NOT_FOUND' });
  });

  /* ------------------ Static frontend + SPA fallback --------------- */

  app.use(express.static(DIST_DIR, { index: 'index.html', fallthrough: true }));

  app.get('*', (req, res) => {
    if (req.path === '/api' || req.path.startsWith('/api/')) {
      return res.status(404).json({ error: 'API endpoint not found', code: 'NOT_FOUND' });
    }
    if (path.extname(req.path)) {
      return res.status(404).json({ error: 'Not found', code: 'NOT_FOUND' });
    }
    if (fs.existsSync(INDEX_HTML)) {
      return res.sendFile(INDEX_HTML);
    }
    if (req.path === '/') {
      return res.status(200).json({
        service: 'nectar-api',
        status: 'ok',
        message:
          'NECTAR API is running. The frontend has not been built yet — run "npm run build" in frontend/ and reload.',
        health: '/api/health',
      });
    }
    return res.status(404).json({ error: 'Not found', code: 'NOT_FOUND' });
  });

  app.use((req, res) => {
    res.status(404).json({ error: 'Not found', code: 'NOT_FOUND' });
  });

  /* --------------------------- Error handler ----------------------- */

  // eslint-disable-next-line no-unused-vars
  app.use((err, req, res, next) => {
    if (res.headersSent) return next(err);
    const status = Number(err?.status || err?.statusCode) || 500;

    if (err?.type === 'entity.too.large' || status === 413) {
      return res.status(413).json({
        error: 'Request body is too large (limit 1mb)',
        code: 'PAYLOAD_TOO_LARGE',
      });
    }
    if (err?.type === 'entity.parse.failed' || (err instanceof SyntaxError && status === 400)) {
      return res.status(400).json({ error: 'Malformed JSON in request body', code: 'INVALID_JSON' });
    }
    if (status >= 400 && status < 500) {
      const code =
        status === 415 ? 'UNSUPPORTED_MEDIA_TYPE' : status === 400 ? 'BAD_REQUEST' : 'REQUEST_ERROR';
      const message = err?.expose && typeof err.message === 'string' ? err.message : 'Bad request';
      return res.status(status).json({ error: message, code });
    }

    console.error('[nectar-api] Unhandled error:', err);
    return res.status(500).json({ error: 'Internal server error', code: 'INTERNAL_ERROR' });
  });

  return app;
}
