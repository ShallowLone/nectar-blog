# NECTAR — Swarm Build Contract (v1)

NECTAR is an editorial fan-journal about gacha game worlds: **Punishing: Gray Raven (PGR)**, **Wuthering Waves (WuWa)**, **Genshin Impact**, **Honkai: Star Rail (HSR)** and **Zenless Zone Zero (ZZZ)**.

Project root: `/workspace/nectar-blog`

```
backend/                 Express + SQLite API + serves frontend/dist in production (port 8787)
frontend/                React + Vite SPA (dev port 5173, proxies /api -> 8787)
frontend/public/images/gallery/   Collected, optimized game art (.jpg)
shared/gallery.json      Gallery manifest synced into DB at backend startup (owned by orchestrator)
qa/                      QA scripts + evidence (owned by testers)
swarm-output/            Per-agent image manifests (curators write here)
API_CONTRACT.md          This file — single source of truth for the API
BRIEF.md                 Brand, content and design brief
```

## Runtime rules

- Backend: Node 22 ESM, Express 4, built-in `node:sqlite` (`DatabaseSync`). No native compilation.
- Default port `8787` (`process.env.PORT`). DB path `process.env.DB_PATH` or `backend/data/nectar.db`.
- Frontend production build is served by Express from `frontend/dist`; SPA fallback to `index.html` for non-`/api` GET requests.
- In dev, Vite proxies `/api` to `http://localhost:8787`.
- All API JSON is UTF-8, camelCase. API errors ALWAYS return JSON: `{ "error": "human readable message", "code": "OPTIONAL_CODE" }` with a proper 4xx/5xx status. Unknown `/api/*` routes return JSON 404.
- Request JSON body limit `1mb`; malformed JSON returns JSON 400, oversized returns JSON 413.
- Validate all inputs, trim strings, never trust client. No stack traces in API responses.
- Enable permissive CORS for dev (`cors()`), `x-powered-by` disabled, `x-content-type-options: nosniff`.
- No external runtime services (no CDN fonts, no external DB, no external image URLs).

## Games (canonical)

`games` is static data. `GET /api/games` returns an array of:

```json
{
  "id": "pgr",
  "name": "Punishing: Gray Raven",
  "shortName": "PGR",
  "studio": "Kuro Games",
  "year": 2019,
  "color": "#E5484D",
  "tagline": "A short editorial hook",
  "description": "One or two sentences.",
  "postCount": 3
}
```

| id | name | shortName | studio | year | color |
|---|---|---|---|---|---|
| `pgr` | Punishing: Gray Raven | PGR | Kuro Games | 2019 | `#E5484D` |
| `wuwa` | Wuthering Waves | WuWa | Kuro Games | 2024 | `#1E9E8A` |
| `genshin` | Genshin Impact | Genshin | HoYoverse | 2020 | `#C98A2E` |
| `hsr` | Honkai: Star Rail | HSR | HoYoverse | 2023 | `#6F5BD3` |
| `zzz` | Zenless Zone Zero | ZZZ | HoYoverse | 2024 | `#A8C63A` |

## Data shapes

**PostSummary**

```json
{
  "id": 1,
  "slug": "the-long-winter-of-babylonia",
  "title": "…",
  "excerpt": "…",
  "cover": "/images/gallery/pgr-cover.jpg",
  "coverAlt": "…",
  "game": "pgr",
  "tags": ["Cover Story", "Narrative"],
  "author": "Mira Voss",
  "authorRole": "Editor-at-Large",
  "readTime": 8,
  "status": "published",
  "featured": true,
  "createdAt": "2026-12-18T09:00:00.000Z",
  "updatedAt": "2026-12-18T09:00:00.000Z",
  "views": 842,
  "likes": 64,
  "commentCount": 3
}
```

**PostDetail** = PostSummary + `"body"` (Markdown string). Tags are ALWAYS a JSON array in responses (stored as JSON text in SQLite).

**Comment**: `{ "id": 1, "postSlug": "…", "author": "Aster", "body": "…", "createdAt": "ISO" }`

**GalleryItem**: `{ "id": 1, "file": "pgr-cover.jpg", "src": "/images/gallery/pgr-cover.jpg", "title": "…", "game": "pgr", "credit": "…", "sourceUrl": "https://…", "caption": "…", "orientation": "landscape", "order": 1, "featured": true }`

## Public endpoints

### `GET /api/health`
200:
```json
{
  "status": "ok",
  "service": "nectar-api",
  "version": "1.0.0",
  "uptime": 12.34,
  "timestamp": "2026-12-19T08:00:00.000Z",
  "database": "connected",
  "counts": { "posts": 12, "published": 12, "drafts": 0, "comments": 5, "gallery": 37, "subscribers": 0 }
}
```
`uptime` is a number of seconds. Health must work even when there are 0 posts.

### `GET /api/games`
200: array of game objects (table above) with live `postCount` (published only).

### `GET /api/posts`
Query params (all optional):
- `q` — case-insensitive search across title, excerpt, body, author, tags. Trim; max 100 chars.
- `game` — one of the game ids; unknown value returns an empty result (not an error).
- `tag` — case-insensitive exact tag match.
- `sort` — `latest` (default: createdAt DESC), `popular` (likes DESC, views DESC), `quick` (readTime ASC, createdAt DESC). Unknown sort falls back to `latest`.
- `limit` — integer 1–50, default 12 (clamp).
- `offset` — integer >= 0, default 0 (clamp).

Returns ONLY `status = 'published'` posts. Response 200:
```json
{ "items": [PostSummary], "total": 12, "limit": 12, "offset": 0 }
```
`total` is the count matching filters before limit/offset. `commentCount` is computed from comments table.

### `GET /api/posts/:slug`
200: `PostDetail` for a published post. Unknown slug or draft → 404 `{ "error": "Post not found", "code": "POST_NOT_FOUND" }`. Does NOT mutate views.

### `POST /api/posts/:slug/like`
Body `{ "clientId": "string 6–80 chars" }`. Toggles a like for that anonymous client id (unique per post+client). 200: `{ "liked": true, "likes": 65 }` (or `liked:false` when removed). Missing/invalid clientId → 400. Unknown/unpublished post → 404.

### `GET /api/posts/:slug/comments`
200: `{ "items": [Comment], "total": 2 }`, newest first. Unknown/unpublished post → 404.

### `POST /api/posts/:slug/comments`
Body `{ "author": "2–40 chars", "body": "2–800 chars" }` (trimmed). 201: `{ "comment": Comment }`. Invalid → 400 with `code: "VALIDATION_ERROR"`. Unknown post → 404.

### `POST /api/subscribers`
Body `{ "email": "valid email, max 254" }` (trim + lowercase). New → 201 `{ "ok": true, "alreadySubscribed": false }`. Existing → 200 `{ "ok": true, "alreadySubscribed": true }`. Invalid → 400.

### `GET /api/subscribers/count`
200 `{ "count": 0 }`.

### `GET /api/gallery`
Query: optional `game` (unknown → empty), optional `featured=true` (only featured). 200:
```json
{ "items": [GalleryItem], "total": 37 }
```
Sorted by `order` ASC then id ASC. Gallery rows are synced from `shared/gallery.json` on every server startup (replace table contents in a transaction; if file missing, leave table empty, do not crash).

## Auth + Studio endpoints

- `POST /api/auth/login` body `{ "password": "…" }`. Compares with `process.env.STUDIO_PASSWORD || "honeycomb"` (use timing-safe compare where practical). Valid → 200 `{ "token": "<token>", "expiresAt": "ISO", "role": "editor" }`; invalid → 401 `{ "error": "Invalid passphrase", "code": "INVALID_CREDENTIALS" }`.
- Token: HMAC-SHA256 signed, stateless, 12h expiry, secret `process.env.SESSION_SECRET || "nectar-local-dev-secret"`. Any internal format is fine as long as it validates and expires.
- All `/api/admin/*` and mutating `/api/posts` routes require header `Authorization: Bearer <token>`; missing/invalid/expired → 401.

### `GET /api/auth/me`
Bearer required. 200 `{ "authenticated": true, "role": "editor", "expiresAt": "ISO" }`.

### `GET /api/admin/posts`
Bearer required. 200 `{ "items": [PostSummary], "total": 12 }` — ALL statuses, sorted `updatedAt DESC`.

### `GET /api/admin/posts/:id` *(integration addition)*
Bearer required. 200 `{ "post": PostDetail }` for any post regardless of status, so Studio can reopen drafts from any browser. Unknown/invalid id → 404 JSON. Unauthenticated → 401.

### `POST /api/posts`
Bearer required. Creates a post. 201 `{ "post": PostDetail }`.
Accepted fields (JSON):
- `title` required, 4–140 chars
- `excerpt` required, 10–300 chars
- `body` required, 40–30000 chars (Markdown)
- `game` required, must be a valid game id
- `slug` optional; if omitted/blank derive from title (lowercase ASCII, non-alphanumerics → `-`, collapse/trim `-`, max 80). If the derived slug exists append `-2`, `-3`, … If an explicit slug is supplied and exists → 409 `{ "error": "Slug already exists", "code": "SLUG_TAKEN" }`. Validate supplied slug against `/^[a-z0-9]+(?:-[a-z0-9]+)*$/` and max 80 → else 400.
- `cover` optional string, default `/images/gallery/{game}-cover.jpg`; must start with `/images/` or `https://`? **Only allow paths starting with `/images/`** (local only) → else 400.
- `coverAlt` optional, default = title, max 200 chars
- `tags` optional array of strings (0–6 items, each trimmed non-empty, ≤24 chars); default `[]`
- `author` optional default `"Nectar Desk"` (2–60 chars)
- `authorRole` optional default `"Contributor"` (2–60 chars)
- `readTime` optional integer 1–60, default 5
- `status` optional `"draft"` or `"published"`, default `"draft"`
- `featured` optional boolean, default `false`

New posts get `views: 0`, `likes: 0`, `createdAt = updatedAt = now`. Unknown fields ignored. Validation errors → 400 `{ "error": "...", "code": "VALIDATION_ERROR", "fields": { "title": "..." } }` (fields optional).

### `PUT /api/posts/:id`
Bearer required. Partial update; accepts any of the POST fields (including `status` to publish/unpublish). Do not allow changing `id`, `views`, `likes`. Sets `updatedAt = now`. Returns 200 `{ "post": PostDetail }`. Unknown id → 404. Duplicate explicit slug → 409.

### `DELETE /api/posts/:id`
Bearer required. Deletes post, its comments and likes. 204 empty body. Unknown id → 404.

## Gallery manifest (`shared/gallery.json`)

Array of objects:
```json
{
  "file": "pgr-cover.jpg",
  "game": "pgr",
  "title": "The Long Winter",
  "credit": "Kuro Games / Punishing: Gray Raven",
  "sourceUrl": "https://example.com/source-page",
  "caption": "One sentence describing the artwork.",
  "orientation": "landscape",
  "order": 1,
  "featured": true
}
```
`orientation` is `landscape` or `portrait`. `featured` marks the images shown on the home teaser strip (curators/orchestrator set ~6–8 true). Backend must tolerate an empty/missing file.

## Seed content (12 posts)

Seed exactly these 12 published posts (in descending createdAt order, e.g. 2026-12-18 down to 2026-12-03). `featured: true` for posts 1–3. Bodies must be original, well-written editorial Markdown (roughly 380–600 words each) with at least three `##` sections, one `>` blockquote and one list. Do not mention real review scores or invented statistics. Inline images (optional except where listed): posts 1–5 should each include the single inline image noted.

| # | slug | game | cover | title | author / role | readTime | featured |
|---|---|---|---|---|---|---|---|
| 1 | `the-long-winter-of-babylonia` | pgr | `pgr-cover.jpg` | The Long Winter of Babylonia: How Punishing: Gray Raven Turned Bleakness Into Tenderness | Mira Voss / Editor-at-Large | 8 | true |
| 2 | `beyond-the-tides-wuthering-waves` | wuwa | `wuwa-cover.jpg` | Beyond the Tides: The Quiet Confidence of Wuthering Waves | Ren Isobe / Features Writer | 7 | true |
| 3 | `penacony-after-dark` | hsr | `hsr-penacony.jpg` | Penacony After Dark: A City That Dreams in Neon | Sable Quinn / Culture Critic | 6 | true |
| 4 | `the-quiet-radicalism-of-teyvat` | genshin | `genshin-cover.jpg` | The Quiet Radicalism of Genshin Impact's Smallest Stories | Mira Voss / Editor-at-Large | 6 | false |
| 5 | `new-eridu-style-guide` | zzz | `zzz-cover.jpg` | New Eridu Style Guide: Streetwear, Static, and the Swagger of Zenless Zone Zero | Juno Park / Style Editor | 5 | false |
| 6 | `gray-raven-crew-field-guide` | pgr | `pgr-crew.jpg` | From Construct to Comrade: A Field Guide to the Gray Raven Crew | Kael Arden / Staff Writer | 5 | false |
| 7 | `combat-as-choreography` | wuwa | `wuwa-combat.jpg` | Combat as Choreography: Why Wuthering Waves Feels Different in the Hands | Ren Isobe / Features Writer | 6 | false |
| 8 | `seven-tracks-for-the-astral-express` | hsr | `hsr-express.jpg` | The Trailblazer's Playlist: Seven Tracks for the Astral Express | Sable Quinn / Culture Critic | 4 | false |
| 9 | `teyvats-table` | genshin | `genshin-teyvat.jpg` | Teyvat's Table: What Genshin's Food Says About Its People | Juno Park / Style Editor | 4 | false |
| 10 | `ridu-after-hours` | zzz | `zzz-street.jpg` | Ridu After Hours: A Late-Night Walk Through Sixth Street | Juno Park / Style Editor | 5 | false |
| 11 | `crimson-weave-and-other-reasons` | pgr | `pgr-crimson.jpg` | Crimson Weave and Other Reasons We Still Log In | Kael Arden / Staff Writer | 4 | false |
| 12 | `the-shorekeepers-garden` | wuwa | `wuwa-shorekeeper.jpg` | The Shorekeeper's Garden: Notes on Grace, Grief, and the Black Shores | Ren Isobe / Features Writer | 5 | false |

Cover path = `/images/gallery/<cover>`. `coverAlt` should describe the art.
Inline images:
- Post 1: `![Liv in the snowbound city](/images/gallery/pgr-liv.jpg)` with a short caption line underneath via italic text.
- Post 2: `![The open world of Wuthering Waves](/images/gallery/wuwa-world.jpg)`
- Post 3: `![Acheron in the neon hush of Penacony](/images/gallery/hsr-acheron.jpg)` (the cover is `/images/gallery/hsr-penacony.jpg`; `hsr-cover.jpg` remains in the gallery)
- Post 4: `![The landscapes of Natlan](/images/gallery/genshin-natlan.jpg)`
- Post 5: `![Anby on the streets of New Eridu](/images/gallery/zzz-anby.jpg)`

Seed tags and engagement:
1. tags `["Cover Story","Narrative","PGR"]` views 864 likes 72
2. tags `["Worldbuilding","Open World","WuWa"]` views 731 likes 58
3. tags `["Travelogue","Penacony","HSR"]` views 688 likes 51
4. tags `["Essay","Teyvat","Genshin"]` views 542 likes 44
5. tags `["Style","New Eridu","ZZZ"]` views 498 likes 39
6. tags `["Guide","Characters","PGR"]` views 421 likes 31
7. tags `["Craft","Combat","WuWa"]` views 377 likes 35
8. tags `["Culture","Music","HSR"]` views 310 likes 27
9. tags `["Culture","Food","Genshin"]` views 286 likes 23
10. tags `["City Guide","New Eridu","ZZZ"]` views 244 likes 19
11. tags `["Patch Notes","Combat","PGR"]` views 208 likes 17
12. tags `["Character Study","Black Shores","WuWa"]` views 192 likes 21

Seed 5 comments spread across posts 1–3 (fictional reader handles, short friendly comments; 2 on post 1, 2 on post 2, 1 on post 3). Use recent 2026-12-18/19 timestamps.

Seed subscribers: none required.

## NPM scripts

- backend `npm start` → `node src/server.js`; `npm run seed` → reset + reseed DB from seed data and shared gallery manifest (must work idempotently; creates data directory).
- frontend `npm run dev` → Vite; `npm run build` → production build in `frontend/dist`; `npm run preview`.
