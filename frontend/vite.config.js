import fs from 'node:fs';
import path from 'node:path';
import { defineConfig, loadEnv } from 'vite';
import react from '@vitejs/plugin-react';

function normalizeBase(raw) {
  let base = String(raw || '/').trim();
  if (!base || base === './') return './';
  if (/^https?:\/\//i.test(base)) return base.endsWith('/') ? base : `${base}/`;
  if (!base.startsWith('/')) base = `/${base}`;
  if (!base.endsWith('/')) base = `${base}/`;
  return base;
}

// GitHub Pages has no server-side rewrites: a deep link such as
// /<repo>/journal/<slug> is answered with /<repo>/404.html. Shipping a copy of
// index.html as 404.html lets the SPA boot and route on that URL instead of
// showing GitHub's default 404 page. `.nojekyll` skips Jekyll processing.
function githubPagesSpaFallback() {
  let outDir = '';
  return {
    name: 'nectar-github-pages-spa-fallback',
    apply: 'build',
    configResolved(config) {
      outDir = path.resolve(config.root, config.build.outDir);
    },
    closeBundle() {
      const indexFile = path.join(outDir, 'index.html');
      if (!outDir || !fs.existsSync(indexFile)) return;
      fs.copyFileSync(indexFile, path.join(outDir, '404.html'));
      fs.writeFileSync(path.join(outDir, '.nojekyll'), '');
    },
  };
}

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), '');
  const base = normalizeBase(env.VITE_BASE || '/');

  return {
    // `/` for the Express backend and local dev; `/<repo>/` on GitHub Pages
    // (injected by the workflow), or `./` if you prefer fully relative assets.
    base,
    plugins: [react(), githubPagesSpaFallback()],
    server: {
      host: '0.0.0.0',
      port: 5173,
      proxy: {
        '/api': {
          target: 'http://localhost:8787',
          changeOrigin: true,
        },
      },
    },
    preview: {
      host: '0.0.0.0',
      port: 4173,
    },
    build: {
      outDir: 'dist',
      sourcemap: false,
    },
  };
});
