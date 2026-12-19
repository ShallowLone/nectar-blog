#!/usr/bin/env node
/**
 * Export the NECTAR content snapshot for the static (GitHub Pages) build.
 *
 * The Express + SQLite backend cannot run on GitHub Pages, so the frontend
 * ships with a read-only snapshot of all content and emulates the REST API in
 * the browser (see frontend/src/lib/staticApi.js).
 *
 * Usage:  node scripts/export-static-data.mjs
 * Output: frontend/src/data/static-seed.json
 */

import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { DatabaseSync } from 'node:sqlite';
import { GAMES } from '../backend/src/games.js';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(__dirname, '..');
const DB_PATH = process.env.DB_PATH || path.join(ROOT, 'backend', 'data', 'nectar.db');
const OUT_PATH = path.join(ROOT, 'frontend', 'src', 'data', 'static-seed.json');
const IMAGES_DIR = path.join(ROOT, 'frontend', 'public', 'images', 'gallery');

function parseTags(text) {
  try {
    const parsed = JSON.parse(text);
    return Array.isArray(parsed) ? parsed.filter((t) => typeof t === 'string') : [];
  } catch {
    return [];
  }
}

function main() {
  if (!fs.existsSync(DB_PATH)) {
    console.error(`[export-static-data] Database not found: ${DB_PATH}`);
    console.error('Run "npm run seed" first, or point DB_PATH at an existing database.');
    process.exit(1);
  }

  const db = new DatabaseSync(DB_PATH, { readOnly: true });

  let commentCounts;
  try {
    commentCounts = db
      .prepare('SELECT post_id, COUNT(*) AS n FROM comments GROUP BY post_id')
      .all();
  } catch {
    commentCounts = [];
  }
  const countByPost = new Map(commentCounts.map((row) => [row.post_id, row.n]));

  const posts = db
    .prepare('SELECT * FROM posts ORDER BY created_at DESC, id DESC')
    .all()
    .map((row) => ({
      id: row.id,
      slug: row.slug,
      title: row.title,
      excerpt: row.excerpt,
      body: row.body,
      cover: row.cover,
      coverAlt: row.cover_alt,
      game: row.game,
      tags: parseTags(row.tags),
      author: row.author,
      authorRole: row.author_role,
      readTime: row.read_time,
      status: row.status,
      featured: Boolean(row.featured),
      views: row.views,
      likes: row.likes,
      commentCount: countByPost.get(row.id) ?? 0,
      createdAt: row.created_at,
      updatedAt: row.updated_at,
    }));

  const slugById = new Map(posts.map((p) => [p.id, p.slug]));

  const comments = db
    .prepare('SELECT id, post_id, author, body, created_at FROM comments ORDER BY created_at DESC, id DESC')
    .all()
    .filter((row) => slugById.has(row.post_id))
    .map((row) => ({
      id: row.id,
      postSlug: slugById.get(row.post_id),
      author: row.author,
      body: row.body,
      createdAt: row.created_at,
    }));

  const gallery = db
    .prepare('SELECT * FROM gallery ORDER BY sort_order ASC, id ASC')
    .all()
    .map((row) => ({
      id: row.id,
      file: row.file,
      src: `/images/gallery/${row.file}`,
      title: row.title,
      game: row.game,
      credit: row.credit,
      sourceUrl: row.source_url,
      caption: row.caption,
      orientation: row.orientation === 'portrait' ? 'portrait' : 'landscape',
      order: row.sort_order,
      featured: Boolean(row.featured),
    }));

  const publishedByGame = new Map();
  for (const post of posts) {
    if (post.status !== 'published') continue;
    publishedByGame.set(post.game, (publishedByGame.get(post.game) ?? 0) + 1);
  }
  const games = GAMES.map((game) => ({
    ...game,
    postCount: publishedByGame.get(game.id) ?? 0,
  }));

  let subscribers = 0;
  try {
    subscribers = db.prepare('SELECT COUNT(*) AS n FROM subscribers').get().n;
  } catch {
    subscribers = 0;
  }

  /* ------------------------- Sanity-check the assets ------------------------ */

  const missing = [];
  const referenced = new Set();
  for (const post of posts) {
    if (post.cover && post.cover.startsWith('/images/')) referenced.add(post.cover);
  }
  for (const item of gallery) referenced.add(item.src);
  for (const rel of referenced) {
    const abs = path.join(ROOT, 'frontend', 'public', rel.replace(/^\/+/, ''));
    if (!fs.existsSync(abs)) missing.push(rel);
  }
  if (missing.length) {
    console.warn(`[export-static-data] Warning: ${missing.length} referenced image(s) missing from frontend/public:`);
    for (const rel of missing) console.warn(`  - ${rel}`);
  }

  const snapshot = {
    generatedAt: new Date().toISOString(),
    source: 'backend/data/nectar.db',
    counts: {
      posts: posts.length,
      published: posts.filter((p) => p.status === 'published').length,
      drafts: posts.filter((p) => p.status !== 'published').length,
      comments: comments.length,
      gallery: gallery.length,
      subscribers,
    },
    games,
    posts,
    comments,
    gallery,
  };

  fs.mkdirSync(path.dirname(OUT_PATH), { recursive: true });
  fs.writeFileSync(OUT_PATH, `${JSON.stringify(snapshot, null, 2)}\n`, 'utf8');

  const sizeKb = (Buffer.byteLength(fs.readFileSync(OUT_PATH)) / 1024).toFixed(1);
  console.log(`[export-static-data] Wrote ${path.relative(ROOT, OUT_PATH)} (${sizeKb} KB)`);
  console.log(
    `  posts: ${snapshot.counts.posts} (${snapshot.counts.published} published, ${snapshot.counts.drafts} draft) · ` +
      `comments: ${snapshot.counts.comments} · gallery: ${snapshot.counts.gallery} · games: ${games.length}`
  );
}

main();
