import { openDb, closeDb, resolveDbPath } from './db.js';
import { syncGallery } from './gallery.js';
import { createApp } from './app.js';

const PORT = Number.parseInt(process.env.PORT ?? '', 10) || 8787;
const HOST = '0.0.0.0';

const dbPath = resolveDbPath();
const db = openDb(dbPath);

let galleryInfo;
try {
  galleryInfo = syncGallery(db);
} catch (err) {
  console.error('[nectar-api] Gallery sync failed, continuing with existing rows:', err.message);
  galleryInfo = { synced: false, count: 0 };
}

const app = createApp(db);
const server = app.listen(PORT, HOST, () => {
  console.log(`NECTAR API listening on http://${HOST}:${PORT}`);
  console.log(`  database: ${dbPath}`);
  console.log(
    `  gallery:  ${galleryInfo.count} item(s) synced from shared/gallery.json` +
      (galleryInfo.synced ? '' : ' (manifest missing or invalid — kept existing rows)')
  );
});

server.on('error', (err) => {
  console.error(`[nectar-api] Failed to start server on port ${PORT}:`, err.message);
  closeDb(db);
  process.exit(1);
});

let shuttingDown = false;
function shutdown(signal) {
  if (shuttingDown) return;
  shuttingDown = true;
  console.log(`[nectar-api] ${signal} received — shutting down gracefully…`);
  const finish = () => {
    closeDb(db);
    process.exit(0);
  };
  const timer = setTimeout(finish, 5000);
  timer.unref?.();
  server.close(() => {
    clearTimeout(timer);
    finish();
  });
  // Stop keep-alive sockets from holding the close() callback hostage.
  if (typeof server.closeIdleConnections === 'function') server.closeIdleConnections();
}

process.on('SIGINT', () => shutdown('SIGINT'));
process.on('SIGTERM', () => shutdown('SIGTERM'));
