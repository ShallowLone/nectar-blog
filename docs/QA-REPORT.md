# NECTAR — 发布稳定性与验收报告（QA-REPORT）

> 项目：**NECTAR** — Punishing: Gray Raven / Wuthering Waves / Genshin Impact / Honkai: Star Rail / Zenless Zone Zero 编辑向粉丝博客  
> 日期：2026-12-19（Asia/Shanghai）  
> 被测构建：`frontend/dist`（最终包 `assets/index-DEwEYOkk.js`，Vite 6.4.6 生产构建）+ `backend/` Express 4 / `node:sqlite`  
> 线上预览：<http://localhost:8787> · Studio 演示口令：`honeycomb`  
> 汇总角色：Queen Bee（编排者）基于 `tester-api`、`tester-e2e` 的独立报告/原始结果与集成修复记录汇总。

---

## 1. 最终结论

**PASS — 可发布。** 两轮独立测试 + 最终构建全量回归均全绿：

| 验证线 | 最终结果 | 关键结论 |
|---|---|---|
| **API 稳定性 / 边界 / 并发 / 持久化**（`tester-api`，独立 8899 实例 + 生产 8787 只读） | **116 / 116 PASS，0 FAIL** | 零 5xx；并发 60 混合读 0 失败；300 顺序读 0 失败；30 并发点赞 / 取消、20 混合读写无 `SQLITE_BUSY`；SIGTERM 优雅退出；seed 幂等；P0/P1 = 0 |
| **浏览器 E2E / 响应式 / 韧性 / 可访问性 / 性能 / 视觉**（`tester-e2e`，Playwright Chromium，独立 8898 实例 + 生产 8787 只读） | **269 / 269 PASS，0 FAIL** | 14 个分组全绿；47 个会话零 console error / pageerror / 意外失败请求；51 组视口×页面无横向溢出；23 张截图人工巡检通过 |
| **构建与启动门禁** | **PASS** | `npm run install:all` / `seed` / `build` 成功；生产服务 8787 正常；SPA 回退、JSON 404、安全头正确；最终库干净 `12 posts / 5 comments / 0 drafts / 37 gallery / 0 subscribers` |
| **发布时未关闭缺陷** | **P0 = 0，P1 = 0，P2 = 0** | 测试期间发现的 1 项遗留 P2（首页 hero 眉标对比度）已在最终构建修复；1 项 P2（文章 TOC sticky）在测试窗口内修复并回归通过；另有多项内容/体验缺陷在集成时修复 |

---

## 2. 环境与验证对象

| 项目 | 值 |
|---|---|
| 项目根目录 | `/workspace/nectar-blog` |
| 生产实例（只读验收） | `http://localhost:8787`（当前后台常驻，最终托管 `frontend/dist`） |
| API 独立实例 | `http://127.0.0.1:8899`，`DB_PATH=/tmp/nectar-qa-api/qa.db`（脚本自建、自清理） |
| E2E 独立实例 | `http://127.0.0.1:8898`，`DB_PATH=/tmp/nectar-qa-e2e/e2e.db`（脚本自建、自清理） |
| 技术栈 | React 18.3.1 + Vite 6.4.6 + React Router 6 + react-markdown 10；Express 4.21 + Node 22 `node:sqlite`；本地字体（Fraunces / Manrope / JetBrains Mono） |
| 浏览器 | Chromium 156.0.8078.4（headless），Playwright 1.64.1 |
| 生产数据 | 12 篇已发布文章（3 篇 featured）、5 条种子评论、37 张图库图片（PGR 8 / WuWa 8 / Genshin 7 / HSR 7 / ZZZ 7）、0 草稿、0 订阅 |
| 线上资源 | 全部同源，无外链字体/CDN/图片热链；37 张本地 JPEG 共约 12.1 MB（单张 118–689 KB） |

> 所有会写入数据的 E2E / API 测试均在独立端口与临时数据库上完成；对生产 8787 只做只读冒烟与健康检查。测试结束临时目录、进程均已清理。

### 复跑命令

```bash
cd /workspace/nectar-blog
python3 qa/api_stability.py     # 116 项：自起 8899 实例 + 生产只读 + 重启/持久化
python3 qa/e2e_stability.py     # 269 项：自起 8898 实例 + Chromium 全量 E2E（约 2.3 分钟）
npm run build && npm run seed   # 重建前端 / 重灌数据库
```

---

## 3. API 稳定性结果（116 / 116）

| 分组 | 范围 | 通过 / 总数 |
|---|---|---:|
| S | 独立实例准备：seed 尊重 `DB_PATH`、启动、健康就绪 | 1 / 1 |
| A | 生产只读：健康计数、静态/SPA 回退、JSON 404、安全头、最新种子与图库 manifest 对齐 | 7 / 7 |
| B | 公共只读：health / games / posts 分页、边界、三种排序、game/tag/q/组合筛选、12 篇详情与 Markdown | 18 / 18 |
| C | Gallery：37 条、形状、排序、game / featured / 组合过滤 | 5 / 5 |
| D | 点赞：校验、未知/草稿 404、切换、多 clientId 独立、计数联动 | 10 / 10 |
| E | 评论：种子 2/2/1、倒序、新增与 trim、边界、XSS 原样存取、跨文章隔离 | 11 / 11 |
| F | 订阅：新邮箱 201、重复 200、大小写/空格规范化、非法邮箱、计数 | 7 / 7 |
| G | 鉴权与 Studio CRUD：登录/token 篡改/过期/角色、401、默认值、slug 派生与 -2/-3、全字段校验 `fields`、PUT 局部更新、发布/下线、409、DELETE 级联、admin 详情 `GET /api/admin/posts/:id` | 39 / 39 |
| H | 错误处理与安全：JSON 404、malformed JSON 400、>1MB 413、无 HTML/堆栈/路径泄露、`__proto__`、CORS | 6 / 6 |
| I | 并发与负载：60 并发读、300 顺序读、30 并发点赞/取消、20 混合读写 | 6 / 6 |
| J | 持久化与重启：SIGTERM 优雅退出、同库重启数据保留、删除清理、连续两次 seed 幂等 | 6 / 6 |
| **合计** | | **116 / 116** |

### 关键性能与并发指标（本地回环，独立 8899 实例）

| 场景 | 请求数 | 失败 / 5xx / 非 JSON | 延迟 min / median / p95 / max (ms) | 备注 |
|---|---:|---|---|---|
| 并发 60 混合读（health / posts / 详情 / gallery，60 线程） | 60 | 0 / 0 / 0 | 3.245 / 10.289 / 21.736 / 26.528 | wall 71.40 ms，形状全部通过 |
| 顺序 300 混合读（keep-alive） | 300 | 0 / 0 / 0 | 0.884 / 1.083 / 1.413 / 2.412 | mean 1.126 ms，wall 346.20 ms |
| 并发 30 不同 clientId 点赞 | 30 | 0 / 0 / 0 | 3.775 / 7.797 / 15.763 / 15.864 | likes 0→30，DB `post_likes` 30 行 |
| 并发 30 取消点赞 | 30 | 0 / 0 / 0 | 3.602 / 8.508 / 15.211 / 15.846 | likes 30→0，DB 清零 |
| 并发 20 混合读写（16 读 + 2 评论 + 2 草稿） | 20 | 0 / 0 / 0 | 1.813 / 6.142 / 11.137 / 13.312 | 无 `SQLITE_BUSY` / 日志干净 |

原始证据：`qa/evidence/api-results.json`、`qa/evidence/api-isolated-server.log`、完整中文报告 `qa/evidence/api-report.md`。

---

## 4. 浏览器 E2E 结果（269 / 269）

执行耗时约 140 秒，47 个独立 browser context。分组统计：

| 分组 | 内容 | 通过 / 总数 |
|---|---|---:|
| S | 环境准备与隔离实例（seed / 启动 / SPA 回退 / 生产健康） | 4 / 4 |
| P | 生产 8787 只读冒烟（首页 / 文章 / 图库 / 期刊 / 健康检查） | 10 / 10 |
| A | 基线与资源（同源、lang/title、favicon、图片属性、console） | 6 / 6 |
| G | 全局壳（ticker、sticky header、导航、Join、footer、404、移动菜单） | 18 / 18 |
| D | 搜索面板（按钮 / Ctrl+K / Cmd+K / `/`、防抖、键盘与点击导航、空态、焦点陷阱、移动端） | 13 / 13 |
| H | 首页（真实 hero、Hive Buzz、Worlds、Dispatches 过滤、interlude、Wall、Newsletter、懒加载、移动端） | 20 / 20 |
| J | Journal（12 篇、chips、URL 同步、防抖搜索、排序、组合过滤、Load more、空态、深链刷新、前进后退） | 14 / 14 |
| R | 文章页（封面/内联图、figure/figcaption、Markdown、TOC/sticky、进度条、Like/Bookmark/Copy、Related、评论与 XSS、404、移动端） | 30 / 30 |
| W | 画廊 The Wall（37 works、过滤、Masonry、Lightbox 按钮/键盘/遮罩/Esc/深链/焦点、移动触摸） | 14 / 14 |
| T | Studio（gate、校验、封面选择器、草稿→预览→编辑→发布→下线→重发→删除、401、登出、种子保护、移动端） | 21 / 21 |
| X | 韧性（API abort 错误态+Retry、坏图回退、14 次快速路由切换、reduced-motion、历史前进后退） | 17 / 17 |
| V | 响应式（7 视口 × 6 页面 + 9 个关键状态 = 51 组溢出检测、断点、触控尺寸与可读性） | 57 / 57 |
| A11Y | 每页 h1/main/lang/title、图片 alt、控件名称、键盘 Tab 焦点、对话框 aria-modal、调色板对比度 | 37 / 37 |
| PERF | 首页/文章/画廊 DCL、load、LCP、最大资源、同源请求与失败数、图片加载属性 | 8 / 8 |
| **合计** | | **269 / 269** |

### 诊断与数据完整性

- 47 个会话：**console errors = 0，React key 警告 = 0，pageerrors = 0，failed requests = 0，bad responses = 0，external requests = 0**（仅对故意断网、坏图、401/400/404 用例显式豁免并单独计数）。
- 溢出检测：**51 组全部 `scrollWidth ≤ clientWidth`**，无越界元素；涵盖 360 / 390 / 768 / 1024 / 1280 / 1440 / 1920。
- Studio 全流程后 12 篇种子文章完好，QA 测试文章/评论/订阅者仅存在于临时库并随清理删除；Like 复原为 72；生产库全程保持 `12 / 5 / 37 / 0`。

### 性能基线（隔离 8898，Chromium headless，无网络延迟）

| 页面 | DOMContentLoaded | load | LCP | 同源请求 | 外部请求 | 失败请求 | 总传输 | 最大单资源 |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| 首页 `/` | 36 ms | 38 ms | 376 ms | 21 | 0 | 0 | ≈ 3.92 MB | `pgr-crew.jpg` 503 KB |
| 文章页 | 43 ms | 45 ms | 116 ms | 17 | 0 | 0 | ≈ 2.74 MB | `pgr-crew.jpg` 503 KB |
| 画廊 `/gallery` | 30 ms | 30 ms | 160 ms | 46 | 0 | 0 | ≈ 13.3 MB（37 张图按需加载） | `hsr-march.jpg` 688 KB |

- 无 >3s 加载，无 >1.5MB 单资源；字体只加载实际用到的 4 个拉丁子集（约 329 KB）。
- 构建产物：JS 484.6 KB（gzip 145 KB）、CSS 114.2 KB（gzip 25 KB）；全部资源本地自托管。

### 可访问性

- 7 个页面状态（首页、Journal、文章、Gallery、Studio 登录、Studio 工作台、404）均为**单一 `<h1>` + 唯一 `<main>` + 有效 `lang`/`title`**；可见图片 alt 缺失 = 0；无可访问名称的控件 = 0；Tab 焦点可见（`outline` 命中）；搜索面板、Lightbox、删除确认、移动菜单均具备 `role=dialog/alertdialog`、`aria-modal`、Esc 关闭、焦点陷阱与焦点还原。
- 正文与标题对比度充足：`ink/paper 16.05`、`ink-body/card 13.83`、`ink-soft/paper 8.17`、`on-dark 15.92`、`honey/dark 9.89`、`ink-mute/paper 4.74`。
- 残留观察（P3，不阻塞）：`--ember-deep (#c7431b)` 在纸色底上约 **4.24:1**，用于少量小号 mono 标签/序号；正文与标题均远高于 AA。首页 hero 眉标对比度问题（原约 2.0–2.8:1）已在最终构建通过深色底衬修复。

---

## 5. 缺陷与修复记录

### 5.1 测试期间发现并已修复（均有回归证据）

| 编号 | 严重级别 | 问题 | 根因 | 修复 | 回归验证 |
|---|---|---|---|---|---|
| F-01 | P2 视觉/可访问性 | 首页 hero 眉标 `PGR · COVER STORY · ISSUE 07` 叠在亮色天空上对比度不足（约 2.0–2.8:1） | 顶部 scrim 仅 0.1 透明度，眉标直接叠图 | 桌面端（≥901px）为眉标行增加 `rgba(21,19,15,.84)` 深色胶囊底衬 + 细描边 + 轻阴影；移动端保持图上文下布局 | 最终构建重跑 E2E 269/269；人工复核截图（`desktop-1440-home-top.png` 重生成） |
| F-02 | P2 UX | 桌面文章页 “In this dispatch” 侧栏 TOC 随页面滚走，sticky 未生效 | `.article-layout { align-items: start }` 使 `.article-aside` 仅 457px 高，sticky 子元素无可粘空间 | `.article-aside { align-self: stretch }`（aside 恢复为全文 3949px 高） | E2E `R06`：scrollY 2742 时 stickyTop=104px，TOC 仍在视口内；R 组 30/30 |
| F-03 | P2 功能 | Studio 草稿在换浏览器/清缓存后无法取回正文（`/api/admin/posts` 仅含摘要） | 缺少单篇 admin 详情端点，前端只能依赖 localStorage | 后端新增追加式接口 `GET /api/admin/posts/:id`（Bearer，任意状态返回 `{post: PostDetail}`，404/401 规范），前端原有 `adminGetPost` 自动启用 | API `G17a–e` 通过；独立实例双浏览器上下文验证：新上下文登录后打开草稿正文 166 字符完整可编辑 |
| F-04 | P2 视觉/语义 | 竖版 `pgr-liv.jpg` 在 16:10 文章 figure 中被裁成躯干；同时图注是独立斜体段落，figure/figcaption 语义不完整 | 所有内联图强制 16:10；图片与图注分属两段；`p` 渲染器未识别自定义 `img` 元素 | `Markdown.jsx`：`foldFigureCaptions()` 把图后斜体图注并入图片 title，`<figure class="md-figure"> + <figcaption>` 语义输出；`MDImg` 按 `naturalHeight > naturalWidth` 为竖图启用 3:4 框（max 440px 居中、`object-position: 20%`） | 6 篇含内联图文章逐一检查均为 1 个 figure + 1 条 figcaption；E2E `R03` 通过；截图 `/tmp/liv-figure-final2.png` |
| F-05 | P2 内容 | 第 3 篇 Penacony 文章封面用了仙舟角色图 `hsr-cover.jpg`，与标题/封面 alt 不符 | 封面映射未按实际采集图内容调整 | 封面改为 `hsr-penacony.jpg`（流萤俯瞰黄金时刻），内联图改为 `hsr-acheron.jpg`；同步 `API_CONTRACT.md`、`seed-data.js`，重灌库 | API `A06/B11`、E2E `R24` 均通过 |
| F-06 | P2 搜索语义 | `q="` 等 JSON 结构字符误命中全部 12 篇（tags 列以 JSON 原文参与 LIKE） | `lower(p.tags) LIKE ?` 匹配到 JSON 语法字符 | 改为 `EXISTS (SELECT 1 FROM json_each(p.tags) je WHERE lower(je.value) LIKE ? ESCAPE '\')` | API `B10c/B10e`：`q="` 0 篇、`q=["` 等 0 篇，标签文字/作者/正文搜索保持正确 |
| F-07 | P3 可读性 | 移动端 hero 元信息字号 9.5px 偏小 | `.hero-card__meta` 固定 9.5px | 提升至 10.5px（移动端自然换行两行，仍在卡片内） | 移动端 390 截图与 E2E `H16/H19` 通过 |
| F-08 | 工程健壮性 | 草稿/搜索等交互早期测试暴露：React 18 `fetchPriority` 警告、Router v7 future 警告、桌面搜索关闭按钮不可见导致测试选择器误点等 | 前端实现细节 / 测试假设 | `SmartImage` 改小写 `fetchpriority`；启用 Router future flags；E2E 测试脚本修正隐藏按钮与头部 Tab 站点数量假设 | 47 会话 console error/key 警告 = 0；D 组 13/13、A11Y 37/37 |

> 说明：F-01 的对比度修复是在 `tester-e2e` 报告之后完成的；最终构建已由编排者重跑完整 `qa/e2e_stability.py` 复核（`qa/evidence/e2e-results.json` 最终结果：`generatedAt 2026-12-19T10:03:06Z`，**269/269 PASS**，退出码 0；JS 包哈希 `index-DEwEYOkk.js` 与 `frontend/dist/index.html` 一致）。

### 5.2 未关闭缺陷

- **P0：无。P1：无。P2：无。**
- **P3 观察项（不阻塞发布）**：
  1. `--ember-deep` 小号 mono 标签在纸色底上 4.24:1（略低于 AA 4.5），正文/标题 ≥ 7:1。
  2. Studio 为单编辑者演示口令模式（`honeycomb`），无多用户/RBAC；对外部署前请设置 `STUDIO_PASSWORD` 与 `SESSION_SECRET`。
  3. 轻量内存限流（登录 120/min、公共写 240/min）随进程重启重置，未做超阈值压测。

---

## 6. 视觉巡检摘要

`tester-e2e` 对 `qa/evidence/e2e/screenshots/` 的 23 张桌面（1440×900）与移动（390×844）截图逐张/切片检查；编排者另对最终构建的首页、Journal、Penacony 文章、PGR 文章、The Wall、Studio、404 及移动端首屏做了独立巡检并复核修复项：

- **版式与品牌**：暖纸 + 墨黑 + 蜂蜜琥珀的编辑杂志气质统一；Fraunces 大标题、Manrope 正文、JetBrains Mono 眉标层级清晰；蜂巢/蜂标/飞行轨迹母题克制统一，无通用模板感或外链资源依赖。
- **首页**：真实 PGR 封面故事大图 + Hive Buzz 4 条 + Worlds 5 瓷砖（3/3/2/2/2）+ Latest Dispatches bento 7 卡 + 深色 interlude + 精选图带 6 张 + Newsletter 分栏 + 深色大字 footer；24/24 图片加载成功，无破图/残留 fallback。
- **文章页**：单栏 720px 正文 + 右侧 sticky 目录（修复后全程跟随）；首段 drop cap、引用、pull quote、列表、内联图（Liv 竖图改为 3:4 居中，Acheron 16:10 全宽）；评论、相关文章与作者卡齐备；移动端标题/元信息不裁切不溢出。
- **Journal / Gallery**：Journal 刊头与筛选控件精致，卡片无空洞；The Wall 37 张图 4 列 Masonry 饱满多样，Lightbox 大图 contain + 标题/图注/credit/Source 齐全，移动端全屏可用。
- **Studio / 404 / 搜索 / 菜单**：Studio 编辑器双栏清晰、封面选择器 37 张可选、删除确认与登录门风格统一；404、搜索面板、移动端菜单均延续同一设计语言。
- **未见**：文字重叠/裁切、空白卡片、破图图标、未加载占位、错位；仅记录 P3 对比度观察如上。

---

## 7. 残余风险与未覆盖项

1. **测试环境为本地单机**：并发/延迟数据基于单 Node 进程 + WAL + 本地回环；未覆盖公网延迟、多实例共享 SQLite、反向代理与 TLS 终止。
2. **浏览器矩阵**：E2E 仅 Chromium 156；Firefox/Safari 未做真机自动化（依赖标准 CSS/JS 特性，已避免实验性 API）。
3. **生产写操作隔离**：生产 8787 只读冒烟；写流程在独立 8898 / 8899 实例上验证（同代码、同 dist、独立 seed DB），未直接写入生产库。
4. **鉴权与限流**：演示口令、固定默认 secret、内存限流；正式对外前应替换环境变量并考虑持久化会话/限流。
5. **搜索语义**：`q` 大小写折叠依赖 SQLite `lower()`（ASCII 语义）；中文正文检索不受影响（内容为英文），Unicode 大小写折叠未做语义断言。
6. **素材与版权**：37 张游戏图来自公开官方宣传图/壁纸聚合站（Wallpaper Abyss、WallpaperCave、Wallcoo 等），图库中保留 credit 与来源链接；本项目为非商业粉丝向演示，公开/商业部署前请复核各发行商（Kuro Games、HoYoverse）的素材使用条款。
7. **单编辑者与无媒体上传**：Studio 封面从既有 37 张图库选择，不提供二进制图片上传；文章正文支持 Markdown，不支持所见即所得富文本。

---

## 8. 证据索引

| 产物 | 路径 |
|---|---|
| API 测试脚本 | `qa/api_stability.py`（`--no-prod` / `--base-url` / `--port` 可配置） |
| API 结果与日志 | `qa/evidence/api-results.json`、`qa/evidence/api-isolated-server.log` |
| API 中文报告（tester-api） | `qa/evidence/api-report.md` |
| E2E 测试脚本 | `qa/e2e_stability.py`（支持 `--groups R,V` 单组调试） |
| E2E 结果与日志 | `qa/evidence/e2e-results.json`、`qa/evidence/e2e/logs/` |
| E2E 中文报告（tester-e2e） | `qa/evidence/e2e-report.md`（F-01 修复前快照；最终哈希与 F-01 闭环见本报告 §5） |
| 视觉证据（23 张） | `qa/evidence/e2e/screenshots/` |
| 图片采集清单 | `swarm-output/curator-kuro.json`、`swarm-output/curator-hoyo.json`、`shared/gallery.json` |
| 项目说明 / 约定 / 蜂群记录 | `README.md`、`BRIEF.md`、`API_CONTRACT.md`、`docs/SWARM.md`、`docs/QA-PLAN.md` |

**签署：Queen Bee（编排者）— 2026-12-19 18:05 (Asia/Shanghai) · 发布门禁通过。**
