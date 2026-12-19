# How the Hive Built NECTAR

NECTAR was built in a single orchestrated run by specialised sub-agents ("bees") working from a shared contract. This document records the division of labour, hand-off artefacts and the verification loop so the project is reproducible and the process is legible.

## Roster

| Bee | Type | Scope (write access) | Hand-off |
|---|---|---|---|
| **Queen Bee** (orchestrator) | Coordinator | `BRIEF.md`, `API_CONTRACT.md`, `shared/gallery.json`, root `package.json`, `README.md`, `docs/SWARM.md`, `docs/QA-PLAN.md` | Contract + gallery manifest + integration, fixes and release |
| **curator-kuro** | Image forager | `frontend/public/images/gallery/{pgr,wuwa}-*.jpg`, `swarm-output/curator-kuro.json` | Optimised PGR + Wuthering Waves art with credits and source pages |
| **curator-hoyo** | Image forager | `frontend/public/images/gallery/{genshin,hsr,zzz}-*.jpg`, `swarm-output/curator-hoyo.json` | Optimised Genshin / HSR / ZZZ art with credits and source pages |
| **backend-bee** | Creator | `backend/**` | Express API, SQLite schema + seed, auth, static hosting |
| **frontend-bee** | Creator | `frontend/**` except gallery images | React/Vite SPA, design system, all pages |
| **tester-api** | Tester | `qa/api_*`, evidence JSON | API correctness, auth, CRUD, concurrency, persistence |
| **tester-e2e** | Tester | `qa/e2e_*`, `qa/evidence/screenshots`, `docs/QA-REPORT.md` (with tester-api) | Real-browser flows, responsive, accessibility, resilience |
| **Queen Bee** (second pass) | Integrator | fixes across `frontend/`, `backend/`, `shared/` | Triage QA findings, fix defects, request re-test, reseed, final build |

No two bees write the same files. Image gallery filenames and the API contract were fixed up-front (`API_CONTRACT.md`, `shared/gallery.json`) so creators could work concurrently against stable interfaces.

## Hand-off sequence

1. **Contract first.** The Queen Bee wrote `BRIEF.md` (brand, pages, design direction, image assignments) and `API_CONTRACT.md` (every endpoint, status code, validation rule, seed article table and database expectations), plus a placeholder gallery manifest of 37 planned images.
2. **Parallel wave 1.** Four bees started together:
   - `curator-kuro` and `curator-hoyo` searched official sites, CDNs and wallpaper archives, downloaded, inspected, cropped/resized and optimised local JPEGs into the gallery folder, and wrote manifests with real titles, captions, credits and source URLs.
   - `backend-bee` built the Express + `node:sqlite` service and wrote 12 original long-form articles as seed content.
   - `frontend-bee` built the React app and hand-crafted design system, using `SmartImage` fallbacks so missing in-flight images never broke the layout.
3. **Merge gallery truth.** The Queen Bee inspected the collected images as contact sheets, merged both manifests into `shared/gallery.json` (the runtime source of gallery metadata) and flagged any mismatched or missing art.
4. **Integration boot.** Built `frontend/dist`, seeded SQLite, started the production server on :8787 and took first-pass desktop/mobile screenshots.
5. **Parallel wave 2 (testing).** `tester-api` exercised the contract on an isolated port/DB (correctness, auth, edge cases, concurrency, persistence). `tester-e2e` drove Chromium via Playwright at desktop and mobile viewports (navigation, search, filters, likes/comments, lightbox, studio CRUD, error/retry, rapid navigation, overflow, accessibility signals).
6. **Stability loop.** The Queen Bee triaged every finding, fixed confirmed defects (frontend/backend/manifest), reseeded, rebuilt and asked the testers to re-run and sign off. Results live in `docs/QA-REPORT.md`; reproducible scripts and screenshots live in `qa/`.

## Artefacts

- `swarm-output/curator-*.json` — raw per-forager image manifests.
- `shared/gallery.json` — merged, runtime gallery manifest.
- `qa/` — API + browser test scripts, logs and screenshots.
- `docs/QA-PLAN.md` — acceptance matrix agreed before testing.
- `docs/QA-REPORT.md` — final verdict, defects and residual risks.

## Principles the swarm followed

- **Single source of truth:** API contract and manifest before code.
- **Local-first assets:** fonts bundled via npm, game art stored and optimised locally; the running site needs zero external requests.
- **Graceful failure:** every fetch has timeout, abort and retry; every image has a designed fallback; every empty/loading/404 state is intentional.
- **Evidence over vibes:** stability claims are backed by scripts, logs, latency numbers and screenshots.
