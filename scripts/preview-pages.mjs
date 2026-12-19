#!/usr/bin/env node
/**
 * Local stand-in for GitHub Pages, so the static build can be checked before
 * pushing. It serves frontend/dist under a sub-path (like /<repo>/) and mimics
 * Pages' SPA behaviour: unknown extension-less paths fall back to 404.html.
 *
 * Usage:
 *   VITE_BASE=/nectar-blog/ npm run build:pages
 *   VITE_BASE=/nectar-blog/ npm run preview:pages
 */

import http from 'node:http';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const DIST = path.resolve(__dirname, '../frontend/dist');
const PORT = Number(process.env.PORT || 4173);

function normalizeBase(raw) {
  let base = String(raw || '/').trim();
  if (!base || base === './') return '/';
  if (!base.startsWith('/')) base = `/${base}`;
  if (!base.endsWith('/')) base = `${base}/`;
  return base;
}

const BASE = normalizeBase(process.env.VITE_BASE || '/');

const MIME = {
  '.html': 'text/html; charset=utf-8',
  '.js': 'text/javascript; charset=utf-8',
  '.mjs': 'text/javascript; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.json': 'application/json; charset=utf-8',
  '.svg': 'image/svg+xml',
  '.jpg': 'image/jpeg',
  '.jpeg': 'image/jpeg',
  '.png': 'image/png',
  '.webp': 'image/webp',
  '.gif': 'image/gif',
  '.ico': 'image/x-icon',
  '.woff2': 'font/woff2',
  '.woff': 'font/woff',
  '.txt': 'text/plain; charset=utf-8',
  '.xml': 'application/xml; charset=utf-8',
};

if (!fs.existsSync(path.join(DIST, 'index.html'))) {
  console.error('[preview-pages] frontend/dist is missing. Run "npm run build:pages" first.');
  process.exit(1);
}

function sendFile(res, filePath, status = 200) {
  const ext = path.extname(filePath).toLowerCase();
  res.writeHead(status, {
    'Content-Type': MIME[ext] || 'application/octet-stream',
    'Cache-Control': 'no-cache',
  });
  fs.createReadStream(filePath).pipe(res);
}

const server = http.createServer((req, res) => {
  const url = new URL(req.url, 'http://localhost');
  let pathname;
  try {
    pathname = decodeURIComponent(url.pathname);
  } catch {
    res.writeHead(400, { 'Content-Type': 'text/plain' });
    res.end('Bad request');
    return;
  }

  if (BASE !== '/' && pathname === '/') {
    res.writeHead(302, { Location: BASE });
    res.end();
    return;
  }

  if (!pathname.startsWith(BASE)) {
    res.writeHead(404, { 'Content-Type': 'text/plain; charset=utf-8' });
    res.end(`Not found. The site is served under ${BASE}`);
    return;
  }

  const rel = pathname.slice(BASE.length);
  const target = path.resolve(DIST, rel || 'index.html');

  // Never serve outside dist.
  if (target !== DIST && !target.startsWith(DIST + path.sep)) {
    res.writeHead(403, { 'Content-Type': 'text/plain' });
    res.end('Forbidden');
    return;
  }

  let stat = null;
  try {
    stat = fs.statSync(target);
  } catch {
    stat = null;
  }

  if (stat && stat.isDirectory()) {
    const idx = path.join(target, 'index.html');
    if (fs.existsSync(idx)) return sendFile(res, idx);
  }
  if (stat && stat.isFile()) return sendFile(res, target);

  // GitHub Pages behaviour: extension-less deep links get 404.html with status 404.
  if (!path.extname(pathname)) {
    const fallback = path.join(DIST, '404.html');
    if (fs.existsSync(fallback)) return sendFile(res, fallback, 404);
    return sendFile(res, path.join(DIST, 'index.html'), 404);
  }

  res.writeHead(404, { 'Content-Type': 'text/plain; charset=utf-8' });
  res.end('404 Not Found');
});

server.listen(PORT, '127.0.0.1', () => {
  console.log(`[preview-pages] NECTAR (static build) → http://localhost:${PORT}${BASE}`);
  console.log('  Serves frontend/dist like GitHub Pages: deep links fall back to 404.html.');
});
