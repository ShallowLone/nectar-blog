# NECTAR — Stability & Acceptance Plan

This plan is executed by the QA testers after the creators' first build is integrated.
Evidence goes to `qa/evidence/` and the final verdict to `docs/QA-REPORT.md`.

## 1. Build & boot gates

| Gate | Pass condition |
|---|---|
| Backend install | `npm --prefix backend install` exits 0 |
| Frontend install + build | `npm --prefix frontend run build` exits 0, `frontend/dist/index.html` exists |
| Database seed | `npm --prefix backend run seed` exits 0, 12 published posts, 5 comments, 0 drafts, 37 gallery items |
| Server boot | `node backend/src/server.js` on port 8787; `GET /api/health` → 200 `status: ok` |
| SPA serving | `GET /`, `/journal`, `/gallery`, `/studio`, unknown client route all return `index.html` (200), not JSON |

## 2. API stability matrix (isolated port 8799 + temporary DB)

- Health: shape, numeric uptime, live counts.
- Games: 5 games, canonical ids/colors, live `postCount` sums to 12.
- Posts list: default 12, pagination `limit/offset`, `q` (title/excerpt/body/tags/author, case-insensitive), `game`, unknown game → empty, `tag` exact, `sort=latest|popular|quick`, invalid params clamped or fallback, never returns drafts.
- Post detail: 12 slugs return 200 with Markdown body; unknown slug → 404 JSON; draft slug → 404.
- Likes: missing/invalid clientId → 400, unknown post → 404, first toggle `liked:true` + count +1, second toggle `liked:false` + count restored, isolation between clientIds.
- Comments: list sorted newest first; valid create 201; author/body bounds; unknown post 404; whitespace trimming; XSS payload stored as text and rendered inertly.
- Subscribers: valid 201, duplicate 200 `alreadySubscribed:true`, invalid 400, email normalization, count increments once.
- Gallery: 37 items; `game` filter; `featured=true`; `src` paths correspond to real files.
- Auth: wrong password 401; correct → token + expiresAt; `/api/auth/me` 200; missing/garbage/expired/tampered token 401; all admin/mutating routes reject unauthenticated.
- Studio CRUD: admin list includes drafts; create draft with defaults + auto slug; explicit duplicate slug 409; derived duplicate slug gets suffix; validation errors 400 with `fields`; cover must start `/images/`; partial PUT; publish/unpublish; delete 204 and cascade comments/likes via API 404; recreate after delete.
- Error handling: unknown `/api/*` JSON 404; malformed JSON 400 JSON; oversized body 413 JSON; no HTML error pages, no stack traces.
- Concurrency/load: 50–100 concurrent requests against health/list/detail/like (distinct clients) with zero 5xx and no SQLITE_BUSY; record p50/p95 latency; 500 sequential mixed reads with zero errors.
- Persistence: created post survives server restart; gallery sync after manifest change (test can swap a temp copy / restart); deleting DB + seed restores clean state.
- Cleanup: tester's temporary records removed, seed data intact (12 posts, 5 seed comments, no stray drafts/subscribers).

## 3. Browser E2E matrix (Playwright, Chromium)

Run against the production server on `http://localhost:8787` at **1440×900** desktop and **390×844** mobile; also spot-check 360, 768 and 1024 widths.

### Global
- No console errors, uncaught page errors, failed same-origin asset requests (images may use fallback only if a file is genuinely missing — none expected at release).
- No horizontal overflow at any tested viewport.
- Header sticky behaviour, mobile menu open/close, footer links, logo returns home.
- Search overlay: opens via button and Ctrl/Cmd+K, debounced live results, arrow/Enter/Esc keyboard flow, result click navigates.
- Unknown route `/this-does-not-exist` renders the designed 404 page with a way home.
- Newsletter form: invalid email shows validation, valid email succeeds, duplicate succeeds gracefully.

### Home
- Hero cover story renders with title/CTA; Buzz list has 4 numbered items; Worlds band has 5 game tiles with counts and links to filtered Journal; Latest Dispatches filter chips work; bento cards navigate; dark interlude; Wall strip has featured images; newsletter works; footer.
- All above-the-fold images load; below-the-fold lazy images load on scroll; no broken `<img>` with naturalWidth 0 left visible (fallback allowed).

### Journal `/journal`
- Masthead count matches total; game chip filter syncs `?game=`; direct load of `/journal?game=wuwa` preselects and filters; search debounced; sort changes order (Latest / Most loved / Quick reads); combined filters; empty state + reset; Load more appends without duplicates; refreshing deep link preserves filters.

### Article `/journal/:slug`
- Header/content/cover/author/actions render; Markdown `h2` headings present and TOC links count matches, clicking scrolls; reading progress grows after scroll; inline image loads; tags navigate; related cards show 3 and exclude current.
- Like toggles heart state + count via API and persists after reload (same browser context); second reload state consistent; Bookmark persists; Copy link shows toast.
- Comments list renders; submitting empty/invalid shows error; valid comment appears immediately, persists after reload, can be seen in API; HTML/script payload renders as literal text (no XSS execution).
- Unknown slug → designed not-found state.

### Gallery `/gallery`
- Masthead count 37; game filter reduces grid correctly; masonry/columns no giant gaps; lightbox opens; image loads; caption/credit/source link `target=_blank` with safe rel; next/prev wrap correctly; keyboard ←/→/Esc; backdrop click closes; body scroll restored after close.

### Studio `/studio`
- Logged out shows gate; wrong passphrase error; demo passphrase logs in; refresh stays logged in; logout returns gate.
- List loads 12 seed posts + statuses. New dispatch → fill fields → save draft → appears as Draft; edit/publish → appears in public Journal and article page works; edit title/excerpt; validation error shown on field; delete test post (with confirm) → removed from list and public 404; seed posts untouched.
- Cover picker shows gallery thumbs and selected state; preview tab renders Markdown; 401 handling (tamper token then action) returns to login.
- Direct `/studio` load in production works (SPA fallback).

### Resilience & UX
- Route interception aborting `/api/posts` shows friendly error + Retry; clicking Retry after unblocking recovers.
- Route interception aborting `/api/gallery` on gallery page shows error + Retry (no infinite spinner).
- Broken image URL (block `pgr-cover.jpg`) triggers graceful SmartImage fallback, no browser broken-image icon.
- Rapid navigation between Home/Journal/Article/Gallery 10+ times: no crash, no stuck skeleton, no stale content shown from aborted requests.
- Back/forward browser history behaves correctly for filters and articles.
- Reduced-motion emulation does not break layout.
- Keyboard: tab through header/nav/search/lightbox/login/editor controls; visible focus; icon buttons have accessible names.
- Basic accessibility snapshot: one `h1` per page, `main` landmark, images have alt, dialogs have `role=dialog`/`aria-modal` and focus handling.

## 4. Visual & content audit

- Screenshots at 1440×900 for `/`, `/journal`, `/journal/the-long-winter-of-babylonia`, `/gallery`, `/studio` (gate + editor), 404; 390×844 for home, article, gallery, studio login.
- Human (orchestrator + visual reviewer) check: typography hierarchy, spacing rhythm, image crops, text contrast, no overlapping/clipped text, no empty fields, polished hover states, consistent accents, no placeholder copy or "lorem ipsum".
- Content audit: 12 articles match titles/authors/games/covers, body word counts, markdown formatting, inline images exist, image credits/sources in gallery are real and game-appropriate, no mismatched characters vs filenames.

## 5. Release verdict

`docs/QA-REPORT.md` must list: environment, commands run, pass/fail counts per section, defects found (with severity + repro), fixes verified, residual risks, and final stability verdict. Only sign off when build gates, API matrix, E2E critical paths, zero console errors, zero 5xx under load and zero horizontal overflow are green.
