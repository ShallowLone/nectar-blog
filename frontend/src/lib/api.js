// Tiny fetch wrapper around the NECTAR API (relative /api, proxied in dev and
// served by Express in production). Every failure is normalised to ApiError:
// { message, code, status, fields }. Callers can ignore aborts via isAbortError.
//
// When built for a static host such as GitHub Pages (VITE_STATIC_MODE=true)
// every call is routed to the in-browser adapter in staticApi.js instead.

import { getSession } from './storage';
import { ApiError, isAbortError } from './apiError';
import { createStaticApi } from './staticApi';

export { ApiError, isAbortError };

const BASE = '/api';
const DEFAULT_TIMEOUT = 12000;
const STATIC_MODE = import.meta.env.VITE_STATIC_MODE === 'true';

function buildQuery(params) {
  if (!params) return '';
  const sp = new URLSearchParams();
  Object.entries(params).forEach(([key, value]) => {
    if (value === undefined || value === null || value === '') return;
    sp.set(key, String(value));
  });
  const qs = sp.toString();
  return qs ? `?${qs}` : '';
}

async function request(path, options = {}) {
  const {
    method = 'GET',
    body,
    signal,
    token,
    auth = false,
    timeout = DEFAULT_TIMEOUT,
    headers: extraHeaders,
  } = options;

  let bearer = token;
  if (auth && !bearer) {
    const session = getSession();
    bearer = session?.token;
  }
  if (auth && !bearer) {
    throw new ApiError('Please sign in to continue.', { status: 401, code: 'NO_SESSION' });
  }

  const controller = new AbortController();
  let timedOut = false;
  const timer = setTimeout(() => {
    timedOut = true;
    controller.abort();
  }, timeout);

  const onExternalAbort = () => controller.abort();
  if (signal) {
    if (signal.aborted) controller.abort();
    else signal.addEventListener('abort', onExternalAbort, { once: true });
  }

  try {
    const headers = { Accept: 'application/json', ...extraHeaders };
    if (body !== undefined) headers['Content-Type'] = 'application/json';
    if (bearer) headers.Authorization = `Bearer ${bearer}`;

    const res = await fetch(BASE + path, {
      method,
      headers,
      body: body !== undefined ? JSON.stringify(body) : undefined,
      signal: controller.signal,
    });

    if (res.status === 204) return null;

    const text = await res.text();
    let data = null;
    if (text) {
      try {
        data = JSON.parse(text);
      } catch {
        data = null;
      }
    }

    if (!res.ok) {
      const message =
        (data && (data.error || data.message)) ||
        (res.status >= 500
          ? 'The server stumbled. Please try again in a moment.'
          : `Request failed (${res.status})`);
      throw new ApiError(message, {
        status: res.status,
        code: data?.code || null,
        fields: data?.fields || null,
      });
    }

    if (data === null) {
      throw new ApiError('The server sent an unexpected response.', { status: res.status });
    }
    return data;
  } catch (err) {
    if (err instanceof ApiError) throw err;
    if (err && err.name === 'AbortError') {
      if (timedOut) {
        const timeoutErr = new ApiError('The request timed out. Please try again.', {
          code: 'TIMEOUT',
        });
        timeoutErr.name = 'ApiError';
        throw timeoutErr;
      }
      const abortErr = new ApiError('Request aborted.', { code: 'ABORTED' });
      abortErr.name = 'AbortError';
      throw abortErr;
    }
    throw new ApiError('Network error — check your connection and try again.', {
      code: 'NETWORK_ERROR',
    });
  } finally {
    clearTimeout(timer);
    if (signal) signal.removeEventListener('abort', onExternalAbort);
  }
}

const liveApi = {
  health: (opts = {}) => request('/health', opts),

  getGames: (opts = {}) => request('/games', opts),

  getPosts: (params = {}, opts = {}) => request(`/posts${buildQuery(params)}`, opts),

  getPost: (slug, opts = {}) =>
    request(`/posts/${encodeURIComponent(slug)}`, opts),

  likePost: (slug, clientId, opts = {}) =>
    request(`/posts/${encodeURIComponent(slug)}/like`, {
      ...opts,
      method: 'POST',
      body: { clientId },
    }),

  getComments: (slug, opts = {}) =>
    request(`/posts/${encodeURIComponent(slug)}/comments`, opts),

  addComment: (slug, { author, body }, opts = {}) =>
    request(`/posts/${encodeURIComponent(slug)}/comments`, {
      ...opts,
      method: 'POST',
      body: { author, body },
    }),

  subscribe: (email, opts = {}) =>
    request('/subscribers', { ...opts, method: 'POST', body: { email } }),

  getSubscribersCount: (opts = {}) => request('/subscribers/count', opts),

  getGallery: (params = {}, opts = {}) => request(`/gallery${buildQuery(params)}`, opts),

  login: (password, opts = {}) =>
    request('/auth/login', { ...opts, method: 'POST', body: { password } }),

  me: (token, opts = {}) => request('/auth/me', { ...opts, auth: true, token }),

  adminList: (token, opts = {}) => request('/admin/posts', { ...opts, auth: true, token }),

  // Optional convenience endpoint — only used as a fallback when a draft's body
  // is not already included in /api/admin/posts.
  adminGetPost: (id, token, opts = {}) =>
    request(`/admin/posts/${encodeURIComponent(id)}`, { ...opts, auth: true, token }),

  createPost: (payload, token, opts = {}) =>
    request('/posts', { ...opts, method: 'POST', body: payload, auth: true, token }),

  updatePost: (id, payload, token, opts = {}) =>
    request(`/posts/${encodeURIComponent(id)}`, {
      ...opts,
      method: 'PUT',
      body: payload,
      auth: true,
      token,
    }),

  deletePost: (id, token, opts = {}) =>
    request(`/posts/${encodeURIComponent(id)}`, {
      ...opts,
      method: 'DELETE',
      auth: true,
      token,
    }),
};

export const api = STATIC_MODE ? createStaticApi() : liveApi;
