# NECTAR — Field Notes From the Worlds We Get Lost In

An editorial fan-journal covering **Punishing: Gray Raven**, **Wuthering Waves**, **Genshin Impact**, **Honkai: Star Rail** and **Zenless Zone Zero**. Built end-to-end by a swarm of specialised agents: picture foragers, a backend creator, a frontend creator and independent testers.

> **Live preview (local):** <http://localhost:8787>
> **Demo studio passphrase:** `honeycomb`

---

## What is in the box

| Route | What it does |
|---|---|
| `/` | Magazine-style home: featured cover story, The Hive Buzz popularity rail, five Worlds tiles, filterable Latest Dispatches bento grid, editorial interlude, The Wall preview strip and newsletter signup |
| `/journal` | Searchable, filterable archive (`?q=`, `?game=`, `?sort=`) with URL-synced state, empty state and Load more pagination |
| `/journal/:slug` | Long-form article reader: reading progress, sticky TOC, Markdown with custom figures/pull-quotes, likes, bookmarks, copy link, related stories and real comments |
| `/gallery` | The Wall — a responsive visual archive of collected game art with filters and a keyboard-accessible lightbox (captions, credits, source links) |
| `/studio` | Passphrase-protected editorial studio: post list, create/edit/publish/unpublish/delete, gallery cover picker and live Markdown preview |
| anything else | Designed 404 with a route back home |

Global touches: sticky editorial header, `Ctrl/Cmd+K` or `/` command-palette search, announcement ticker, mobile menu, toast notifications, reduced-motion support and graceful image/API fallbacks.

## Stack

- **Frontend:** React 18, Vite 6, React Router 6, hand-written CSS design system, `react-markdown` + `remark-gfm`, `lucide-react`, self-hosted Fraunces / Manrope / JetBrains Mono variable fonts.
- **Backend:** Node.js 22, Express 4, built-in `node:sqlite` (no native build step), HMAC-signed stateless studio sessions.
- **Storage:** SQLite at `backend/data/nectar.db` (posts, comments, likes, subscribers, gallery). Gallery metadata syncs from `shared/gallery.json` on boot.
- **Assets:** Collected game art is downloaded, optimised to local JPEG and served from `/images/gallery/*` — no external image hotlinks at runtime.

## Run it

```bash
# from /workspace/nectar-blog
npm run install:all          # installs backend + frontend dependencies
npm run seed                 # resets SQLite and loads 12 posts, comments, gallery
npm run build                # builds the React app into frontend/dist
npm start                    # Express API + static frontend on http://localhost:8787
```

Development (two terminals):

```bash
npm run dev:api              # Express on :8787
npm run dev:web              # Vite on :5173, proxies /api -> :8787
```

Useful commands:

```bash
npm run seed                 # idempotent reset of DB content
PORT=8799 DB_PATH=/tmp/x.db node backend/src/server.js   # isolated instance
curl http://localhost:8787/api/health
```

Environment variables (all optional): `PORT` (8787), `DB_PATH`, `STUDIO_PASSWORD` (`honeycomb`), `SESSION_SECRET`.

## 部署到 GitHub Pages（push 即自动上线）

仓库已内置 GitHub Actions 工作流 [`.github/workflows/deploy-pages.yml`](.github/workflows/deploy-pages.yml)：代码推送到 `main` / `master` 后，自动完成 **导出内容快照 → 构建静态站点 → 发布到 GitHub Pages**，无需服务器。

**一次性准备**

1. 在 GitHub 新建一个仓库（例如 `nectar-blog`），不要勾选 “Add a README”。
2. 打开仓库 **Settings → Pages → Build and deployment**，把 **Source** 设为 **GitHub Actions**。
3. 本目录已经 `git init` 并完成首次提交，只需关联远端并推送（把 `<你的用户名>/<仓库名>` 换成实际值）：

   ```bash
   git remote add origin https://github.com/<你的用户名>/<仓库名>.git
   git push -u origin main
   ```

4. 打开仓库 **Actions** 页，等 `Deploy to GitHub Pages` 跑完，站点地址是 `https://<你的用户名>.github.io/<仓库名>/`。

之后每次 `git push` 到 `main` / `master` 都会自动重新部署，也可以在 Actions 页手动触发（`workflow_dispatch`）。

**它是怎么适配纯静态托管的**

| 问题 | 处理 |
|---|---|
| Pages 只能托管静态文件，没有 Express / SQLite | 工作流先运行 `scripts/export-static-data.mjs`，把 `backend/data/nectar.db` 里的 12 篇文章、评论、37 张图库元数据导出为 `frontend/src/data/static-seed.json`；前端以 `VITE_STATIC_MODE=true` 构建，`api.js` 自动切换到 `staticApi.js`（在浏览器内模拟全部 REST 接口） |
| 站点位于 `/<仓库名>/` 子路径 | 工作流按仓库名注入 `VITE_BASE=/<仓库名>/`；`SmartImage` / `assetUrl` 给 `/images/...` 统一加前缀，React Router 使用对应的 `basename` |
| 刷新 `/journal/<slug>` 等深链接会 404 | 构建时自动把 `index.html` 复制为 `404.html` 并写入 `.nojekyll`，Pages 回退到 SPA 后由前端路由接管（直接访问深链接时浏览器网络面板会看到文档本身返回 404，这是该方案在 Pages 上的正常现象） |
| 静态站没有写入接口 | 点赞、评论、订阅、Studio 登录（口令仍是 `honeycomb`）以及文章增删改查都在浏览器 `localStorage` 中本地生效并持久化（Studio 顶部会显示 Static demo mode 提示）。这些只是「本机演示」数据，不会同步给其他访客；重新导出内容快照后本地数据会自动重置 |

**自定义域名 / 用户主页仓库（`<user>.github.io`）**

- 仓库名形如 `<user>.github.io` 时，工作流会自动使用 `VITE_BASE=/`，无需配置。
- 绑定自定义域名时，在仓库 **Settings → Variables → Actions** 新建变量 `VITE_BASE`，值设为 `/`，并在 `frontend/public/CNAME` 写入域名（一行，例如 `blog.example.com`）。

**本地验证 Pages 构建**

```bash
VITE_BASE=/nectar-blog/ npm run build:pages    # 导出快照 + 静态模式构建（Git Bash 下加 MSYS_NO_PATHCONV=1）
VITE_BASE=/nectar-blog/ npm run preview:pages  # 在 http://localhost:4173/nectar-blog/ 模拟 GitHub Pages
npm run build && npm start                     # 原来的 Express + SQLite 全栈模式不受影响
```

> 需要「所有人共享」的点赞、评论和后台发布时，仍应把 Express + SQLite 后端部署到带持久化磁盘的托管平台，并以默认模式（不设 `VITE_STATIC_MODE`）构建前端。

## Pages tour

1. **Home** — a warm-paper editorial front page anchored by a full-height cover story and an asymmetric buzz rail.
2. **The Journal** — deep-linkable filters (`/journal?game=pgr`), sort by latest / most loved / quick reads, debounced full-text search and append-only pagination.
3. **Article** — immersive reading layout with a progress hairline, a live table of contents generated from Markdown headings, real like/comment persistence and related reading.
4. **The Wall** — collected PGR, WuWa, Genshin, HSR and ZZZ artwork with per-image captions, credits and source links.
5. **Studio** — log in with the demo passphrase, write in Markdown, pick a cover from the gallery, preview, publish, or take a dispatch back to drafts.

## The swarm

| Bee | Role | Deliverable |
|---|---|---|
| Queen Bee (orchestrator) | Brand, API contract, gallery manifest, integration, fixes, release | `BRIEF.md`, `API_CONTRACT.md`, `shared/gallery.json` |
| `curator-kuro` | Foraged art for Punishing: Gray Raven + Wuthering Waves | `frontend/public/images/gallery/pgr-*`, `wuwa-*`, `swarm-output/curator-kuro.json` |
| `curator-hoyo` | Foraged art for Genshin Impact, Honkai: Star Rail, Zenless Zone Zero | `frontend/public/images/gallery/genshin-*`, `hsr-*`, `zzz-*`, `swarm-output/curator-hoyo.json` |
| `backend-bee` | API, SQLite schema, seed journalism, auth, static hosting | `backend/**` |
| `frontend-bee` | React app, design system, pages, interactions | `frontend/**` (except gallery images) |
| `tester-api` | API edge cases, auth, CRUD, concurrency and persistence | `qa/api_stability.py`, evidence |
| `tester-e2e` | Playwright browser flows, responsive, accessibility and resilience | `qa/e2e_stability.py`, screenshots, `docs/QA-REPORT.md` |

Supporting documents: [`BRIEF.md`](BRIEF.md) · [`API_CONTRACT.md`](API_CONTRACT.md) · [`docs/SWARM.md`](docs/SWARM.md) · [`docs/QA-PLAN.md`](docs/QA-PLAN.md) · [`docs/QA-REPORT.md`](docs/QA-REPORT.md)

## API in one glance

Base URL `/api`. Full shapes, validation rules and error codes live in [`API_CONTRACT.md`](API_CONTRACT.md).

| Method | Path | Auth | Purpose |
|---|---|---|---|
| GET | `/health` | — | Service status and live counts |
| GET | `/games` | — | Five worlds with accents and published counts |
| GET | `/posts` | — | Search/filter/sort/paginate published posts |
| GET | `/posts/:slug` | — | Full post with Markdown body |
| POST | `/posts/:slug/like` | — | Toggle like for an anonymous `clientId` |
| GET / POST | `/posts/:slug/comments` | — | List / create comments |
| POST | `/subscribers` | — | Newsletter signup (idempotent) |
| GET | `/subscribers/count` | — | Subscriber total |
| GET | `/gallery` | — | Synced gallery items (`game`, `featured`) |
| POST | `/auth/login` | — | Exchange studio passphrase for a 12h token |
| GET | `/auth/me` | Bearer | Validate session |
| GET | `/admin/posts` | Bearer | All posts including drafts |
| GET | `/admin/posts/:id` | Bearer | Full post (any status) so drafts reopen anywhere |
| POST / PUT / DELETE | `/posts`, `/posts/:id` | Bearer | Studio CRUD |

## Image credits & disclaimer

NECTAR is a fan-made, non-commercial editorial demo. All game artwork, characters and trademarks belong to their respective publishers — **Kuro Games** (*Punishing: Gray Raven*, *Wuthering Waves*) and **HoYoverse** (*Genshin Impact*, *Honkai: Star Rail*, *Zenless Zone Zero*). Each image in The Wall carries its credit and a link to its source. Collected art is stored locally for the demo; if you republish the project, review the applicable fan-content guidelines of each publisher.

The studio passphrase is a local demo credential, and sessions use a development secret; set `STUDIO_PASSWORD` and `SESSION_SECRET` before exposing the app beyond your machine.

## QA

Final release gate on the shipped build (`assets/index-DEwEYOkk.js`):

- **API stability: 116 / 116 checks passed** — zero 5xx, zero failures across 60 concurrent mixed reads, 300 sequential reads, 30 concurrent likes/unlikes and 20 mixed read/write requests; graceful SIGTERM restart and idempotent seed verified.
- **Browser E2E: 269 / 269 checks passed** in Chromium across 1440×900 and 390×844 (plus 360/768/1024/1280/1920 overflow sweeps): 47 sessions, zero console errors, zero page errors, zero horizontal overflow, all 37 gallery images decoded, 23 screenshots inspected.
- **Defects:** 0 open P0/P1/P2 at release. Full timeline, metrics, residual risks and evidence live in [`docs/QA-REPORT.md`](docs/QA-REPORT.md).

```bash
npm run test:api     # python3 qa/api_stability.py  (isolated 8899 instance + read-only prod checks)
npm run test:e2e     # python3 qa/e2e_stability.py  (isolated 8898 instance + Chromium, ~2.3 min)
```

Test plans, raw results and screenshots live in [`docs/QA-PLAN.md`](docs/QA-PLAN.md), [`qa/evidence/api-report.md`](qa/evidence/api-report.md), [`qa/evidence/e2e-report.md`](qa/evidence/e2e-report.md) and `qa/evidence/e2e/screenshots/`.
