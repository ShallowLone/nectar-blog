import fs from 'node:fs';
import { DEFAULT_GALLERY_PATH } from './db.js';

function str(value, fallback = '') {
  return typeof value === 'string' ? value : fallback;
}

function normalizeItem(raw, index) {
  if (!raw || typeof raw !== 'object' || Array.isArray(raw)) return null;
  const file = str(raw.file).trim();
  const game = str(raw.game).trim();
  if (!file || !game) return null;
  const orderRaw = Number(raw.order);
  const order = Number.isFinite(orderRaw) ? Math.trunc(orderRaw) : index + 1;
  return {
    file,
    game,
    title: str(raw.title, file).trim() || file,
    credit: str(raw.credit).trim(),
    sourceUrl: str(raw.sourceUrl).trim(),
    caption: str(raw.caption).trim(),
    orientation: raw.orientation === 'portrait' ? 'portrait' : 'landscape',
    order,
    featured: raw.featured === true,
  };
}

/**
 * Read and validate the gallery manifest. Returns an array of normalized items,
 * or null when the file is missing, unreadable, not JSON, or not an array.
 */
export function readGalleryManifest(galleryPath = DEFAULT_GALLERY_PATH) {
  let text;
  try {
    text = fs.readFileSync(galleryPath, 'utf8');
  } catch {
    return null;
  }
  let parsed;
  try {
    parsed = JSON.parse(text);
  } catch {
    return null;
  }
  if (!Array.isArray(parsed)) return null;
  const items = [];
  for (let i = 0; i < parsed.length; i += 1) {
    const item = normalizeItem(parsed[i], i);
    if (item) items.push(item);
  }
  return items;
}

/**
 * Replace the gallery table contents with the manifest, atomically.
 * If the manifest is missing or invalid the existing rows are left untouched
 * (which, on a fresh database, means the table simply stays empty).
 */
export function syncGallery(db, galleryPath = DEFAULT_GALLERY_PATH) {
  const items = readGalleryManifest(galleryPath);
  if (items === null) {
    let count = 0;
    try {
      count = db.prepare('SELECT COUNT(*) AS n FROM gallery').get().n;
    } catch {
      count = 0;
    }
    return { synced: false, count };
  }

  const insert = db.prepare(
    `INSERT INTO gallery (file, game, title, credit, source_url, caption, orientation, sort_order, featured)
     VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)`
  );
  db.exec('BEGIN IMMEDIATE');
  try {
    db.exec('DELETE FROM gallery');
    try {
      // Keep gallery ids stable (1..N) across restarts.
      db.exec("DELETE FROM sqlite_sequence WHERE name = 'gallery'");
    } catch {
      /* sqlite_sequence does not exist until a table has auto-incremented once */
    }
    for (const item of items) {
      insert.run(
        item.file,
        item.game,
        item.title,
        item.credit,
        item.sourceUrl,
        item.caption,
        item.orientation,
        item.order,
        item.featured ? 1 : 0
      );
    }
    db.exec('COMMIT');
  } catch (err) {
    try {
      db.exec('ROLLBACK');
    } catch {
      /* ignore */
    }
    throw err;
  }
  return { synced: true, count: items.length };
}
