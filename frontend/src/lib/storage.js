// All localStorage access is wrapped in try/catch so the app keeps working
// when storage is blocked (private mode, embedded webviews, etc.).

const PREFIX = 'nectar.';

function readRaw(key) {
  try {
    return window.localStorage.getItem(PREFIX + key);
  } catch {
    return null;
  }
}

function writeRaw(key, value) {
  try {
    window.localStorage.setItem(PREFIX + key, value);
    return true;
  } catch {
    return false;
  }
}

function removeRaw(key) {
  try {
    window.localStorage.removeItem(PREFIX + key);
    return true;
  } catch {
    return false;
  }
}

function readJSON(key, fallback) {
  const raw = readRaw(key);
  if (raw === null) return fallback;
  try {
    return JSON.parse(raw);
  } catch {
    return fallback;
  }
}

function writeJSON(key, value) {
  try {
    return writeRaw(key, JSON.stringify(value));
  } catch {
    return false;
  }
}

/* ---------------------------------- Auth ---------------------------------- */

export function getSession() {
  const token = readRaw('token');
  if (!token) return null;
  const expiresAt = readRaw('expiresAt');
  if (expiresAt) {
    const t = new Date(expiresAt).getTime();
    if (Number.isFinite(t) && t <= Date.now()) {
      clearSession();
      return null;
    }
  }
  return { token, expiresAt: expiresAt || null, role: readRaw('role') || 'editor' };
}

export function setSession({ token, expiresAt, role = 'editor' }) {
  writeRaw('token', token || '');
  if (expiresAt) writeRaw('expiresAt', expiresAt);
  writeRaw('role', role);
}

export function clearSession() {
  removeRaw('token');
  removeRaw('expiresAt');
  removeRaw('role');
}

/* ------------------------------- Client id -------------------------------- */

function generateId() {
  try {
    if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
      return `c-${crypto.randomUUID()}`;
    }
  } catch {
    /* ignore */
  }
  return `c-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 12)}`;
}

export function getClientId() {
  let id = readRaw('clientId');
  if (!id || id.length < 6) {
    id = generateId().slice(0, 80);
    writeRaw('clientId', id);
  }
  return id;
}

/* -------------------------------- Bookmarks ------------------------------- */

export function getBookmarks() {
  const list = readJSON('bookmarks', []);
  return Array.isArray(list) ? list.filter((s) => typeof s === 'string') : [];
}

export function isBookmarked(slug) {
  return getBookmarks().includes(slug);
}

export function toggleBookmark(slug) {
  const list = getBookmarks();
  const next = list.includes(slug) ? list.filter((s) => s !== slug) : [...list, slug];
  writeJSON('bookmarks', next);
  return next.includes(slug);
}

/* ---------------------------------- Likes --------------------------------- */

export function wasLiked(slug) {
  const map = readJSON('liked', {});
  return Boolean(map && typeof map === 'object' && map[slug]);
}

export function setLikedFlag(slug, liked) {
  const map = readJSON('liked', {});
  const safe = map && typeof map === 'object' ? { ...map } : {};
  if (liked) safe[slug] = true;
  else delete safe[slug];
  writeJSON('liked', safe);
}

/* ------------------------- Studio draft body cache ------------------------- */
// /api/admin/posts returns summaries without `body`, and public GET only serves
// published posts. Draft bodies saved from this browser are cached (keyed by
// id + updatedAt) so a reload can still reopen them safely.

export function rememberDraftBody(post) {
  if (!post || post.id == null || typeof post.body !== 'string') return;
  const map = readJSON('draftBodies', {});
  const safe = map && typeof map === 'object' ? { ...map } : {};
  safe[String(post.id)] = { body: post.body, updatedAt: post.updatedAt || '' };
  const keys = Object.keys(safe);
  if (keys.length > 12) {
    keys
      .sort((a, b) => new Date(safe[a].updatedAt || 0).getTime() - new Date(safe[b].updatedAt || 0).getTime())
      .slice(0, keys.length - 12)
      .forEach((k) => delete safe[k]);
  }
  writeJSON('draftBodies', safe);
}

export function recallDraftBody(id, updatedAt) {
  if (id == null) return null;
  const map = readJSON('draftBodies', {});
  const entry = map && typeof map === 'object' ? map[String(id)] : null;
  if (!entry || typeof entry.body !== 'string') return null;
  if (updatedAt && entry.updatedAt && entry.updatedAt !== updatedAt) return null;
  return entry;
}
