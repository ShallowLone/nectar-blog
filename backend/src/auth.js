import crypto from 'node:crypto';

export const TOKEN_TTL_SECONDS = 12 * 60 * 60; // 12 hours
export const TOKEN_ROLE = 'editor';

export function getStudioPassword() {
  return process.env.STUDIO_PASSWORD || 'honeycomb';
}

export function getSessionSecret() {
  return process.env.SESSION_SECRET || 'nectar-local-dev-secret';
}

function base64url(input) {
  return Buffer.from(input).toString('base64url');
}

function sign(data, secret) {
  return crypto.createHmac('sha256', secret).update(data).digest('base64url');
}

/** Constant-time comparison that does not leak length through early exit. */
function safeEqual(a, b) {
  const ha = crypto.createHash('sha256').update(String(a), 'utf8').digest();
  const hb = crypto.createHash('sha256').update(String(b), 'utf8').digest();
  return crypto.timingSafeEqual(ha, hb);
}

export function checkPassword(candidate) {
  if (typeof candidate !== 'string') return false;
  return safeEqual(candidate, getStudioPassword());
}

/**
 * Stateless token: base64url(JSON payload) + "." + base64url(HMAC-SHA256(payload)).
 * Payload: { sub: "editor", role: "editor", iat: <unix seconds>, exp: <unix seconds> }
 */
export function signToken(nowMs = Date.now()) {
  const iat = Math.floor(nowMs / 1000);
  const exp = iat + TOKEN_TTL_SECONDS;
  const payload = { sub: TOKEN_ROLE, role: TOKEN_ROLE, iat, exp };
  const payloadPart = base64url(JSON.stringify(payload));
  const signaturePart = sign(payloadPart, getSessionSecret());
  return {
    token: `${payloadPart}.${signaturePart}`,
    expiresAt: new Date(exp * 1000).toISOString(),
    role: TOKEN_ROLE,
  };
}

/**
 * Returns the token payload when the token is well-formed, correctly signed
 * and unexpired; otherwise null.
 */
export function verifyToken(token, nowMs = Date.now()) {
  if (typeof token !== 'string' || token.length < 10 || token.length > 2048) return null;
  const parts = token.split('.');
  if (parts.length !== 2) return null;
  const [payloadPart, signaturePart] = parts;
  if (!payloadPart || !signaturePart) return null;

  const expected = Buffer.from(sign(payloadPart, getSessionSecret()), 'utf8');
  const actual = Buffer.from(signaturePart, 'utf8');
  if (expected.length !== actual.length) return null;
  if (!crypto.timingSafeEqual(expected, actual)) return null;

  let payload;
  try {
    payload = JSON.parse(Buffer.from(payloadPart, 'base64url').toString('utf8'));
  } catch {
    return null;
  }
  if (!payload || typeof payload !== 'object') return null;
  if (payload.sub !== TOKEN_ROLE || payload.role !== TOKEN_ROLE) return null;
  if (typeof payload.exp !== 'number' || !Number.isFinite(payload.exp)) return null;
  if (payload.exp * 1000 <= nowMs) return null;

  return payload;
}

function unauthorized(res, message = 'Authentication required') {
  return res.status(401).json({ error: message, code: 'UNAUTHORIZED' });
}

/** Express middleware: requires a valid `Authorization: Bearer <token>` header. */
export function requireAuth(req, res, next) {
  const header = req.headers.authorization;
  if (typeof header !== 'string') return unauthorized(res);
  const match = /^Bearer\s+(.+)$/i.exec(header.trim());
  if (!match) return unauthorized(res);
  const payload = verifyToken(match[1].trim());
  if (!payload) return unauthorized(res, 'Invalid or expired session');
  req.auth = {
    role: payload.role,
    expiresAt: new Date(payload.exp * 1000).toISOString(),
  };
  return next();
}
