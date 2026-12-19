import path from 'node:path';
import { pathToFileURL } from 'node:url';
import {
  openDb,
  closeDb,
  withTransaction,
  resolveDbPath,
  DEFAULT_GALLERY_PATH,
} from './db.js';
import { syncGallery } from './gallery.js';
import { SEED_POSTS, SEED_COMMENTS } from './seed-data.js';

const BUSINESS_TABLES = ['post_likes', 'comments', 'posts', 'subscribers', 'gallery'];

/**
 * Wipe every business table (and reset AUTOINCREMENT counters) so seeding is
 * fully idempotent. Nothing here touches the schema.
 */
export function resetContent(db) {
  withTransaction(db, () => {
    // Children first for clarity; ON DELETE CASCADE would also cover likes/comments.
    db.exec('DELETE FROM post_likes');
    db.exec('DELETE FROM comments');
    db.exec('DELETE FROM posts');
    db.exec('DELETE FROM subscribers');
    db.exec('DELETE FROM gallery');
    try {
      db.exec(
        `DELETE FROM sqlite_sequence WHERE name IN (${BUSINESS_TABLES.map((t) => `'${t}'`).join(', ')})`
      );
    } catch {
      /* sqlite_sequence only exists once an AUTOINCREMENT table has been created */
    }
  });
}

/**
 * Reset all business tables, re-insert the 12 seed posts + 5 comments and
 * re-sync the gallery manifest. Safe to run repeatedly.
 */
export function seedDatabase(db, { galleryPath = DEFAULT_GALLERY_PATH } = {}) {
  resetContent(db);

  const insertPost = db.prepare(
    `INSERT INTO posts
       (slug, title, excerpt, body, cover, cover_alt, game, tags, author, author_role,
        read_time, status, featured, views, likes, created_at, updated_at)
     VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)`
  );
  const insertComment = db.prepare(
    'INSERT INTO comments (post_id, author, body, created_at) VALUES (?, ?, ?, ?)'
  );

  const idBySlug = new Map();
  withTransaction(db, () => {
    for (const post of SEED_POSTS) {
      const info = insertPost.run(
        post.slug,
        post.title,
        post.excerpt,
        post.body,
        post.cover,
        post.coverAlt,
        post.game,
        JSON.stringify(post.tags),
        post.author,
        post.authorRole,
        post.readTime,
        post.status,
        post.featured ? 1 : 0,
        post.views,
        post.likes,
        post.createdAt,
        post.updatedAt
      );
      idBySlug.set(post.slug, Number(info.lastInsertRowid));
    }
    for (const comment of SEED_COMMENTS) {
      const postId = idBySlug.get(comment.postSlug);
      if (!postId) throw new Error(`Seed comment references unknown post: ${comment.postSlug}`);
      insertComment.run(postId, comment.author, comment.body, comment.createdAt);
    }
  });

  const gallery = syncGallery(db, galleryPath);
  return {
    posts: SEED_POSTS.length,
    comments: SEED_COMMENTS.length,
    gallery: gallery.count,
    gallerySynced: gallery.synced,
  };
}

const isMain =
  typeof process.argv[1] === 'string' && import.meta.url === pathToFileURL(process.argv[1]).href;

if (isMain) {
  const dbPath = resolveDbPath();
  const db = openDb(dbPath);
  try {
    const summary = seedDatabase(db);
    console.log(`NECTAR database seeded: ${dbPath}`);
    console.log(
      `  posts: ${summary.posts} (published) | comments: ${summary.comments} | gallery: ${summary.gallery} rows` +
        (summary.gallerySynced ? '' : ' (gallery manifest missing or invalid — table left empty)')
    );
  } catch (err) {
    console.error('Seed failed:', err);
    closeDb(db);
    process.exit(1);
  }
  closeDb(db);
}
