# NECTAR — Brand, Content & Build Brief

> *Field notes from the worlds we get lost in.*

NECTAR is an independent editorial fan-journal covering **Punishing: Gray Raven**, **Wuthering Waves**, **Genshin Impact**, **Honkai: Star Rail** and **Zenless Zone Zero**. It should read like a beautifully designed indie print magazine that happens to live on the web — warm, opinionated, art-directed and a little playful (the bee / honeycomb motif is our wink at the swarm that built it).

## Visual direction

- **Mood**: sun-warmed paper + midnight ink + honey amber. Editorial, confident, tactile. Think *It's Nice That* meets a game art-book, not a neon SaaS landing page and not a generic dark-mode template.
- **Palette** (define as CSS variables in `frontend/src/styles/`):
  - paper `#F3EDE2` (base background), paper-deep `#E9E1D2`, card `#FBF8F2`
  - ink `#14120E`, ink-soft `#4A453B`, line `rgba(20,18,14,.14)`
  - honey `#F2B233`, honey-deep `#D9931A`, ember `#E4592D`
  - dark section `#15130F` / `#1D1A14` for footer, feature bands and image overlays
  - game accents: PGR `#E5484D`, WuWa `#1E9E8A`, Genshin `#C98A2E`, HSR `#6F5BD3`, ZZZ `#A8C63A`
- **Type** (local font packages, no CDN):
  - Display serif: `@fontsource-variable/fraunces` (use opsz + weight, expressive headlines, tight tracking, italic accents)
  - Body / UI sans: `@fontsource-variable/manrope`
  - Mono labels: `@fontsource-variable/jetbrains-mono` for eyebrows, numbers, metadata
- **Motifs**: hand-drawn-feeling hexagon / honeycomb cluster (inline SVG), bee-wing / flight-path dotted lines used sparingly, numbered index labels (`01 / 04`), oversized serif numerals, hairline rules, image duotone/grain overlay optional. Keep it tasteful.
- **Layout**: generous whitespace, strong 12-column editorial grid, asymmetry (large hero + narrow rail), bento-style article cards, tactile buttons with hover/press feedback, subtle scroll-reveal animations (respect `prefers-reduced-motion`). Responsive from 360px to 1600px+.
- **Imagery**: collected game wallpapers/art in `frontend/public/images/gallery/` (served at `/images/gallery/<file>`). Always use `object-fit: cover` with intentional `object-position`, gradient scrims for text legibility, and an elegant fallback (game-colored gradient + monogram) when an image fails to load. Use `<img loading="lazy" decoding="async">` except above-the-fold hero.
- **Motion**: restrained. Page-enter fade/rise, image scale on hover, ticker marquee, progress bar on article. No libraries beyond CSS transitions/keyframes.
- **Accessibility**: semantic landmarks, one h1 per page, visible `:focus-visible`, aria labels on icon buttons, escape/arrow keys in dialogs, contrast AA for text, alt text from API.

## Voice

Smart, warm, specific. Short sentences mixed with lyrical ones. Zero SEO sludge, zero "in today's fast-paced world". Avoid fake statistics and review scores. Headlines can be clever; body copy should earn its place with concrete observations about characters, worlds, music, combat feel and style.

## Brand mark

A custom inline SVG: a simple geometric bee inside / beside a hexagon, paired with the wordmark **NECTAR** in Fraunces with wide-ish tracking plus a tiny mono superscript "FIELD JOURNAL". Keep it in a reusable `Logo.jsx`.

## Pages & required features (React + Vite, React Router)

### Global shell
- Announcement ticker strip at very top (marquee): `ISSUE 07 — THE WINTER DISPATCH` + game names + `NEW: ...` (can be static).
- Sticky header that gains a solid paper background + hairline on scroll: logo, nav (`Journal`, `Worlds` → home #worlds or Journal filter, `Gallery`, `Studio`), search trigger, `Join the hive` button (scrolls to newsletter / opens subscribe dialog).
- Command-palette style search overlay (`/` or `Ctrl/Cmd+K`, also click): focused input, debounced live search from `/api/posts?q=…&limit=5`, keyboard navigable, shows game tag + title + cover thumb; Enter goes to Journal search; Esc closes; click backdrop closes.
- Footer: dark, big wordmark, newsletter mini-form or link, world links, credits line ("Fan-made editorial project. Game art © their respective publishers — Kuro Games, HoYoverse."), back to top.
- Toast system for actions (like copied link, subscribed, saved, errors).
- Custom 404 page.

### `/` Home
- Hero section: asymmetric grid. Left (≈ 2/3): featured cover story with tall image (aspect ~4/5 desktop, 4/3 mobile), layered gradient scrim, eyebrow with game accent + "Cover Story", giant Fraunces headline, excerpt, byline + read time + date, arrow CTA. Right rail: "The Hive Buzz" — top 4 popular posts as numbered editorial list with small thumbs; plus a stacked "Editor's note" card with honeycomb mark and short note.
- "Worlds" band: 5 game tiles (PGR, WuWa, Genshin, HSR, ZZZ) with art thumbnails, accent bars, post counts, each links to `/journal?game=<id>`. Horizontal scroll snap on mobile, 5-col grid on desktop. This section has `id="worlds"`.
- "Fresh from the hive" / "Latest dispatches": section head + game filter chips (`All`, plus 5 games) that filter posts client-side via API; bento grid: first card spans 2 cols with horizontal/landscape layout, remaining cards in a 3-col / varied grid (6–8 posts visible) with hover zoom, game pill, title, excerpt (small), meta. "Open the full journal →" link.
- Interlude band: dark full-bleed section with background art + heavy scrim, a big centered pull-quote / editorial statement about why these worlds matter, with honeycomb pattern overlay.
- "The Wall" gallery preview: 5–6 featured images in a staggered strip (use `/api/gallery?featured=true`), click opens `/gallery` (optionally with lightbox via query/hash, but simple link is fine).
- Newsletter CTA (`id="newsletter"`): warm honey/ink split panel, headline "A letter worth opening.", copy, email input + button with real `POST /api/subscribers`, success/error inline message, small privacy note.
- Everything loaded from API with skeletons and friendly retry on failure.

### `/journal` — The Journal (explore)
- Big editorial masthead: "The Journal" + issue meta + total count.
- Controls: search input (debounced, syncs URL `?q=`), game filter chips, sort segmented control (`Latest`, `Most loved`, `Quick reads`), active-filter clear, results count. Sync all filters with `useSearchParams` so links like `/journal?game=pgr` work.
- Grid of post cards (2 cols tablet, 3 cols desktop, 1 col mobile), 9 per page with "Load more" button appending results (or paginated load-more via offset). Show skeletons while loading, and a nice empty state with illustration/mark and reset button.
- Tag chips derived from current results or static popular tags? Keep filters to game + search + sort; show tags on cards.

### `/journal/:slug` — Article
- Scroll to top on navigation. Reading-progress bar fixed under header.
- Editorial header: breadcrumb (`Journal / Game / Title` or `Journal / Game`), game pill, date, read time, huge title (Fraunces, fluid size), excerpt as standfirst, byline with monogram avatar, role; actions: bookmark (localStorage), like (real API toggle with `clientId` persisted in localStorage, heart/sprout icon, count), share/copy link (clipboard + toast).
- Hero cover image (16:8-ish, rounded, subtle grain) with credit line pulled from gallery metadata if available (match cover to `/api/gallery`), or omit if unknown.
- Article body: render Markdown (`react-markdown` + `remark-gfm`) with custom components — styled h2/h3, drop-cap first paragraph optional, pull-quote blockquotes, inline images with rounded corners + italic captions (figure), lists, links, code, hr. Content column ~ 700px; right sticky sidebar (desktop) with "In this dispatch" TOC built from `h2` headings + issue details (game, author, read time, tags). Reading time & publish date formatted nicely.
- Tags row, share/copy row, author card ("More from …" link to `/journal?q=<author>` maybe), related posts (same game, then any, excluding current; 3 cards).
- Comments: header with count, list (monogram avatar, author, relative/pretty date, body), form with name + comment, validation, POST, optimistic append or refetch, inline error/success, loading and empty states.
- 404 state if slug not found with button to Journal.

### `/gallery` — The Wall (Visual Archive)
- Masthead: "The Wall" / "Visual archive", count, note that art belongs to Kuro Games / HoYoverse and links to sources.
- Game filter chips (all / 5 games) + count. Masonry-like responsive grid (CSS columns or grid with row spans based on orientation), cards show image + on hover title/game; click opens a proper lightbox dialog (large image contained in viewport, title, game pill, caption, credit + "Source ↗" external link, prev/next buttons, close button, keyboard ←/→/Esc, backdrop click, body scroll lock, aria-modal). Use `SmartImage` fallback. Maybe a "Featured" badge on featured items. Keep loading/empty/error states.

### `/studio` — The Hive Studio (content management)
- Not linked visually as an admin afterthought — same editorial design. Nav has `Studio`.
- Login gate if no valid token (validate via `/api/auth/me` on mount): elegant card "Keeper of the keys", passphrase input, submit, error state; show demo hint `Demo passphrase: honeycomb` in small mono text (this is a local demo).
- After login: header "Studio" + "New dispatch" button + logout. Two-column layout: left post list/table (all statuses from `/api/admin/posts`), with status pills (Published / Draft), featured star, game, updated date, likes/views, small cover thumb; click selects/opens editor; row actions Edit, View (if published), Delete (confirm inline or dialog; DELETE then refresh + toast). Search/filter client-side optional. Empty state.
- Editor (New or Edit): fields — title, slug (auto-suggest from title while creating until user edits it), excerpt, game select, tags (comma-separated), read time, author, authorRole, cover picker (modal or inline grid populated from `/api/gallery` with selected check + preview + custom path option not needed), status select (Draft/Published), featured toggle, body textarea (monospace, min 16 rows), Write / Preview tabs (preview uses ReactMarkdown same styles). Save button (POST or PUT) with loading state, Cancel; validation error mapping from API `fields`; toast; on 401 force re-login. Show last saved/updated info. After saving refresh list and keep editing the saved post.
- Delete of seed posts is allowed by API; good UX confirmation required.

## Resilience requirements (frontend)
- Every fetch handles non-2xx and network failure with user-visible error UI + retry button; no infinite spinners. Use a small `api.js` client with timeout (AbortController, e.g. 12s) and consistent error shape.
- Abort in-flight requests on unmount / query change; debounce search inputs (250–300ms).
- `localStorage` access wrapped in try/catch. Graceful if storage blocked.
- No console errors; no React key warnings; no broken image icons (use SmartImage fallback).
- No horizontal overflow at 360px, 768px, 1024px, 1440px.
- Production build must succeed with zero warnings/errors from Vite; ideally run `npm run lint` if configured or at least verify build.

## Ownership boundaries (for agents)
- Backend creator: only `/workspace/nectar-blog/backend/**` (plus read `shared/gallery.json`, `API_CONTRACT.md`). Do not edit frontend.
- Frontend creator: only `/workspace/nectar-blog/frontend/**` except `frontend/public/images/gallery/**` (curators own image files). Do not edit backend, shared, API_CONTRACT.
- Curators: only image files in `frontend/public/images/gallery/**`, own manifest in `swarm-output/`, and scratch space in `/tmp`. Never edit source code or `shared/gallery.json`.
- Testers: only `/workspace/nectar-blog/qa/**` and `docs/QA-REPORT.md`; may create/delete their own test posts/comments via API, never modify source code or seed data. Report bugs with reproduction; do not fix code.
