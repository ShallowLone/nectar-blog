// Shared error types for both the live REST client (api.js) and the static
// GitHub Pages adapter (staticApi.js). Kept in a standalone module so the two
// implementations never import each other.

export class ApiError extends Error {
  constructor(message, { status = 0, code = null, fields = null } = {}) {
    super(message || 'Something went wrong');
    this.name = 'ApiError';
    this.status = status;
    this.code = code;
    this.fields = fields || null;
  }
}

export function isAbortError(err) {
  return Boolean(err && (err.name === 'AbortError' || err.code === 'ABORTED'));
}
