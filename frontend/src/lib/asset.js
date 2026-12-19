// Helpers for hosting the app under a sub-path (e.g. GitHub Pages project
// sites at https://<user>.github.io/<repo>/). Vite exposes the configured
// `base` as import.meta.env.BASE_URL, always with a leading and trailing slash.

const NORMALIZED_BASE = (() => {
  const raw = import.meta.env.BASE_URL || '/';
  if (raw === '/' || raw === './' || raw === '') return '/';
  const withLeading = raw.startsWith('/') ? raw : `/${raw}`;
  return withLeading.endsWith('/') ? withLeading : `${withLeading}/`;
})();

/** React Router basename ("/" or "/<repo>"). */
export const ROUTER_BASENAME = NORMALIZED_BASE === '/' ? '/' : NORMALIZED_BASE.replace(/\/$/, '');

/**
 * Prefix a root-absolute path ("/images/x.jpg", "/journal/slug") with the
 * deploy base so it keeps working under /<repo>/. External URLs, data/blob
 * URLs, relative paths and already-prefixed paths are returned unchanged, so
 * the helper is safe to apply more than once.
 */
export function assetUrl(path) {
  if (typeof path !== 'string' || path === '') return path;
  if (/^(?:[a-z][a-z0-9+.-]*:)?\/\//i.test(path)) return path;
  if (path.startsWith('data:') || path.startsWith('blob:') || path.startsWith('#')) return path;
  if (!path.startsWith('/')) return path;
  if (NORMALIZED_BASE === '/') return path;
  if (path === NORMALIZED_BASE.slice(0, -1) || path.startsWith(NORMALIZED_BASE)) return path;
  return NORMALIZED_BASE + path.slice(1);
}
