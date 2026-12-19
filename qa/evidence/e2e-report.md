# NECTAR — 浏览器端到端（E2E）验收测试报告

> 测试角色：浏览器端到端测试蜂（tester-e2e）  
> 测试脚本：`qa/e2e_stability.py`  
> 机器可读结果：`qa/evidence/e2e-results.json`  
> 运行日志：`qa/evidence/e2e/logs/full-run.log`  
> 截图证据：`qa/evidence/e2e/screenshots/`（23 张）  
> 生成时间：2026-12-19 09:54:50 UTC（本地 17:54）｜耗时 139.97s

---

## 1. 结论

**结论：PASS（269/269 自动断言通过，0 失败；人工视觉巡检附 1 项 P2 对比度待改进项 + 若干观察项）**

- 完整 E2E 回归在真实 Chromium 156（Playwright 1.64.1，headless）中执行：**269 项检查全部通过**，脚本退出码 0。
- **零 console error / 零 React key 警告 / 零 pageerror / 零意外失败请求 / 零意外同源 ≥400 / 零外链请求**（47 个独立 browser context 会话；仅对故意触发的断网、坏图、401/400/404 用例做了显式豁免并单独计数，见 §7）。
- 响应式：7 个视口（360/390/768/1024/1280/1440/1920）× 6 个页面 + 9 个移动端/桌面关键状态共 **51 组溢出检测，0 横向溢出、0 越界元素**。
- 功能主链路全部通过：全局壳、搜索、首页、Journal、文章页、画廊/Lightbox、Studio 全生命周期（草稿→预览→编辑→发布→下线→重发→删除→401→登出）、韧性、可访问性、性能基线。
- 生产 `http://localhost:8787` 只做只读冒烟（首页/文章/图库/期刊/健康检查各一次），计数保持 `12 posts / 5 comments / 37 gallery / 0 subscribers`，未被写入。
- 最终结果基于稳定构建：`frontend/dist/assets/index-CGoZC4Od.js`、`index-Dq-Qk3lT.css`、`index.html`（运行前后 md5 完全一致）。
- 遗留问题：仅 **1 项 P2 视觉/可对比度问题**（首页 hero 眉标文字在亮色插画上对比度不足，见 §4），不阻塞核心功能与发布门禁；另有 1 项 P2 缺陷（桌面文章 TOC sticky 失效）在测试窗口内由前端修复并经最终构建全量复测通过（见 §4 已修复记录）。

---

## 2. 环境与运行命令

| 项目 | 值 |
|---|---|
| 项目路径 | `/workspace/nectar-blog` |
| 生产实例（只读冒烟） | `http://localhost:8787` |
| 隔离实例（全部写流程） | `http://127.0.0.1:8898`，`DB_PATH=/tmp/nectar-qa-e2e/e2e.db` |
| 隔离实例启动方式 | 脚本内 `node --disable-warning=ExperimentalWarning backend/src/seed.js` 灌库 + `PORT=8898 DB_PATH=... node --disable-warning=ExperimentalWarning backend/src/server.js`；结束 SIGTERM 并删除 `/tmp/nectar-qa-e2e/`（若 8898 已被占用直接报错退出，不杀未知进程） |
| Node / Python | Node v22.22.3 / Python 3.11.1 |
| 浏览器 | Chromium 156.0.8078.4（headless），Playwright 1.64.1 |
| 最终构建 | `index-CGoZC4Od.js`（484,555 B）/ `index-Dq-Qk3lT.css`（114,197 B）/ `index.html`（799 B） |
| 重跑命令 | `cd /workspace/nectar-blog && python3 qa/e2e_stability.py` |
| 调试单组 | 例：`python3 qa/e2e_stability.py --groups R,V`（默认运行全部 14 个分组） |

**隔离库收尾状态**（`isolatedFinalHealth`）：`posts 12 / published 12 / drafts 0 / comments 7 / gallery 37 / subscribers 1`。  
说明：7 条评论 = 5 条种子评论 + 文章页测试新增的 2 条 QA 评论（含 1 条 XSS 载荷原文）；1 个订阅者为首页 Newsletter 测试邮箱。全部只存在于临时库，脚本结束已整体删除；**种子文章未被编辑或删除，Like 已恢复到 72**。生产库全程未被写入。

---

## 3. 分组通过统计

| 分组 | 内容 | 通过 / 总数 |
|---|---|---|
| S | 环境准备与隔离实例（seed / 启动 / SPA 回退 / 生产健康） | 4 / 4 |
| P | 生产 8787 只读冒烟（首页 / 文章 / 图库 / 期刊 / 健康检查，不写） | 10 / 10 |
| A | 基线与资源（同源、lang/title、favicon、图片属性、console） | 6 / 6 |
| G | 全局壳（ticker、sticky header、导航、Join、footer、404、移动菜单） | 18 / 18 |
| D | 搜索面板（打开方式、防抖结果、键盘/点击导航、空态、焦点陷阱、移动端） | 13 / 13 |
| H | 首页（hero、Hive Buzz、Worlds、Dispatches 过滤、interlude、Wall、newsletter、图片懒加载、移动端） | 20 / 20 |
| J | Journal（计数、过滤、URL 同步、防抖搜索、排序、组合过滤、Load more、空态、深链刷新、前进后退、移动端） | 14 / 14 |
| R | 文章页（元信息、封面/内联图、Markdown/TOC/进度条/sticky、Like/Bookmark/Copy、Related/Tags/Author、评论与 XSS、未知 slug、其他游戏、移动端） | 30 / 30 |
| W | 画廊 The Wall（37 works、HSR/WuWa 过滤、Masonry、Lightbox 按钮/键盘/遮罩/Esc/深链/焦点、移动端触摸） | 14 / 14 |
| T | Studio（登录 gate、校验、封面选择、草稿/预览/编辑/发布/下线/重发/删除、401、登出、种子保护、移动端） | 21 / 21 |
| X | 韧性（API 断网错误态+Retry、坏图回退、快速路由切换 14 次、reduced-motion、历史前进后退） | 17 / 17 |
| V | 响应式（7 视口 × 6 页面无横向溢出与越界元素；360/768/1024 断点；触控尺寸与移动可读性） | 57 / 57 |
| A11Y | 可访问性基线（每页 h1/main/lang/title/图片 alt/控件名称、Tab 焦点可见、对话框 aria-modal、调色板对比度） | 37 / 37 |
| PERF | 性能基线（隔离实例：首页/文章/画廊 DCL/load/LCP/最大资源/请求数/失败数、图片加载属性） | 8 / 8 |
| **合计** | | **269 / 269（0 FAIL）** |

**关键验收点摘录**

- 搜索：`/`、`Ctrl+K`、`Cmd+K`（合成 metaKey 事件）与按钮均可打开并聚焦输入框；键盘输入 “Penacony” 仅触发 1 次请求（260ms 防抖），结果与 API 一致且缩略图解码成功；ArrowDown + Enter / 点击结果均正确跳转；空态、遮罩关闭、Esc、body 滚动锁定/恢复、Tab 焦点陷阱均通过；移动端（390）面板不超出视口。
- 首页：hero 使用真实 `/images/gallery/pgr-cover.jpg`（`loading=eager` + `fetchpriority=high`，naturalWidth=2000）；24 张图中仅 hero 为 eager，其余全部 lazy；分步滚动后 24/24 解码成功、0 破图、0 残留 `.smart-img--fallback`；Hive Buzz 4 条顺序 = API popular；Worlds 5 瓷砖（3/3/2/2/2 dispatches）；Dispatches 7 卡片 + PGR 过滤（2 篇，hero 已占 1 篇）；interlude 深底浅字可见；Wall strip 6 张 featured 真实加载；Newsletter 空/非法邮箱错误且无副作用 → 合法成功（count=1）→ 重复邮箱（大写归一化）优雅成功且不重复计数。
- Journal：masthead 12 篇、首屏 9 卡（`PAGE_SIZE=9`）+ Load more；`/journal?game=wuwa` 直接打开预选 WuWa 3 篇；PGR 过滤同步 `?game=pgr`；排序 Latest/Most loved/Quick reads 与 API 完全一致；搜索防抖 1 次请求并同步 `?q=`；组合过滤、Clear filters、Load more（9→12 无重复）、空态（zzzzzz）+ Reset、刷新深链保留筛选、浏览器后退/前进全部通过。
- 文章页：元信息/作者/角色/封面/图注正确；`penacony-after-dark` 封面 = `hsr-penacony.jpg`、内联图 = `hsr-acheron.jpg`（均解码成功）；`the-long-winter-of-babylonia` 内联图 `pgr-liv.jpg` 为 figure + 斜体图注；3 个 h2 与 3 个 TOC 项一一对应，点击滚动并高亮；阅读进度条 0 → 0.5 → 1；Like 72→73→刷新保持→取消恢复 72（API 与本地标记同步，清理后 likes=72）；Bookmark 持久化与取消；Copy link 成功写入剪贴板且内容 = URL，toast `Link copied to clipboard.`；Related 3 篇排除当前；Tags/Author 跳转筛选正确；评论种子 2 条、字段校验、合法提交持久化（API total=3）、XSS 载荷纯文本渲染（无 `img/script/strong` 注入、`window.__xss` 未定义、无弹窗，API 存原文）、刷新仍安全；未知 slug 显示设计好的 404 状态；`new-eridu-style-guide`（ZZZ）封面/内联图加载且评论空态正常。
- 画廊：初始 37 works、4 列 Masonry、仅 `pgr-liv.jpg` 为 portrait（1/36）、6 个 Featured 徽标；HSR 7 / WuWa 8 / All 37 与 API 一致；37/37 图片解码成功；Lightbox `role=dialog aria-modal=true`、标题/图注/credit/游戏 pill/Source（`target=_blank rel="noopener noreferrer"`）齐全；计数 `01 / 37`；按钮与 ←/→ 切换并首尾回绕；Esc / 遮罩 / 关闭按钮均恢复 body 滚动并清理 `?image`；深链 `/gallery?image=5` 直接打开第 5 张；无效 `image=9999` 被清理；首页 Wall strip 点击联动 `/gallery?image=1`；移动端全屏 Lightbox 点按 next/prev/回绕/关闭可用。
- Studio：未登录 gate、空提交与错误口令均正确报错且无副作用；`honeycomb` 登录成功并刷新保持；12 行种子文章列表（Published + 封面缩略图）；New dispatch 空表单保存映射 title/excerpt/body 三个字段错误（API 400，无记录创建）；自动 slug；封面选择器 37 张可选、选中 `wuwa-jiyan.jpg` 后 `is-selected`/`aria-selected=true` + 预览加载；保存草稿 → 列表 13 行 Draft、公共 404/搜索 0；Preview 渲染 h2/h3/引用/列表/粗体/链接；Edit title/excerpt 保存；发布 → 列表 Published + View/View live，公共 Journal 命中 1 篇、文章页封面 `wuwa-jiyan.jpg` 加载、Markdown h2/h3（Fraunces）/引用/列表/粗体/内部链接样式生效、0 评论空态、Related 3 篇；下线 → 公共 404 且 UI 显示 not-found；重发成功；删除确认对话框（Keep it 取消不删；确认后列表/API/公共全部 404 且总数回 12）；篡改 token 刷新 → 401 回 gate；登出 → gate 且刷新仍为 gate；种子 12 篇完好；移动端编辑器不保存 smoke 通过。
- 韧性：`/api/posts*` abort → 首页错误态 + `Reload the issue`，解除后 Retry 恢复 7 卡 + 6 Wall；`/api/gallery*` abort → 错误态 + `Reload the wall`，恢复 37 works；拦截 `pgr-cover.jpg` 404 → `.smart-img--fallback`（`role=img`、有 aria-label、无破图 img、无 pageerror、标题 CTA 完好）；14 次快速 SPA 路由切换全部到达、无卡骨架、无错误态、最终 Gallery 37 works；`reduced_motion=reduce` 下首页/文章/画廊动画禁用、reveal 默认可见、进度条仍工作到 100%、无溢出；首页→文章→后退→前进恢复正确。

---

## 4. 缺陷清单

### 遗留缺陷（待办）

#### P2-01 首页 hero 眉标（COVER STORY / ISSUE 07）在亮色插画上对比度不足
- **严重级别**：P2（视觉/可访问性，小字对比度低于 WCAG AA 4.5:1；不影响功能与可读主体）
- **位置**：`frontend/src/styles/home.css:56-67`（`.hero-card__scrim`）、`:87-114`（`.hero-card__kicker`、`.hero-card__issue`）；DOM：`.hero-card__content > .hero-card__eyebrow > .hero-card__kicker`（honey `#f2b233`，10.5px mono uppercase）与 `.hero-card__issue`（`--on-dark-soft`，10px）。
- **现象**：眉标位于 hero 卡片上部约 1/3 处，而 `.hero-card__scrim` 在顶部 0–24% 透明度为 0.1→0，52% 才到 0.44；眉标正好落在遮罩几乎透明的亮色天空/建筑区域。对最终截图（`desktop-1440-home-top.png`）局部像素取样估算：`.hero-card__kicker` 与背景对比度约 **2.3–2.8:1**，`.hero-card__issue` 约 **2.0–2.5:1**；图片回退渐变（`desktop-1440-home-image-fallback.png`）上约 2.8–3.9:1，均低于 AA 小字 4.5:1。标题（大字号）、摘要、byline、meta 与 CTA 可读性正常，移动端因内容移到图下方且为深色背景，对比度正常（且 `.hero-card__issue` 在移动端隐藏）。
- **精确复现**：
  1. 1440×900 打开 `http://localhost:8787/`；
  2. 观察 hero 卡片左上 eyebrow 行 `PGR · COVER STORY · ISSUE 07`；
  3. 或在 DevTools 中拦截 `/images/gallery/pgr-cover.jpg` 返回 404 查看回退卡片（同样偏弱）。
- **截图证据**：`qa/evidence/e2e/screenshots/desktop-1440-home-top.png`、`qa/evidence/e2e/screenshots/desktop-1440-home-image-fallback.png`（局部放大核对区域：hero 卡片 (40,110)–(820,420)）。
- **建议方向**（仅报告，不改产品代码）：加强 hero 顶部遮罩或增加左上角局部渐变；为 `.hero-card__kicker` / `.hero-card__issue` 添加暗色半透明胶囊或 text-shadow；或整体提高该区域遮罩不透明度至可保证 ≥4.5:1 的水平。

### 测试期间发现并已修复（复测通过，记录留痕）

#### 已修复 P2-02 桌面文章页 “In this dispatch” 侧栏 sticky 失效
- **首次发现**：首轮完整回归 R06 失败——1440×900 滚动到正文内联图位置（`scrollY≈2742`）时，`.toc` 的 `getBoundingClientRect().top = -1273px`（完全离开视口），右侧栏不能随阅读固定。根因：`.article-layout { align-items: start }` 使 `.article-aside` 高度收缩为自身内容高度（实测 457px），其子元素 `.article-aside__sticky { position: sticky }` 没有可粘滞的滚动余量，随父容器立即滚出。截图当时表现为正文右侧大片空白、TOC 消失。
- **修复**：测试窗口内（17:49）前端在 `frontend/src/styles/article.css` 为 `.article-aside` 增加 `align-self: stretch;` 并重新构建。
- **复测**：最终构建（`index-Dq-Qk3lT.css`）下干净全量回归 R06 通过；滚动到内联图时右侧 TOC 三项与 Dispatch details（World/Author/Reading time/Published/Loves）固定可见，当前项高亮正确。截图 `qa/evidence/e2e/screenshots/desktop-1440-article-body.png` 已显示修复后的固定侧栏。**无遗留**。

**当前未关闭的 P0 / P1 缺陷：0 项。**

### 观察项（非缺陷 / 设计取舍）

1. **次要小字对比度**：`--ember-deep #c7431b` on `--paper #f3ede2` 对比度 **4.24:1**（略低于 AA 4.5，用于 `.mobile-menu__num` 等 11px mono 序号/标签）；正文与标题主色对比度均在 7.3–16:1。已写入 `e2e-results.json#observations`。
2. **内联图图注语义**：种子文章中内联图与斜体图注之间有空行，DOM 为 `<figure class="md-figure">…</figure>` + 紧随的 `<p><em>图注</em></p>`（CSS 赋予斜体、蜂蜜色左边线的图注视觉样式），而非 `<figcaption>`。视觉验收通过；如未来需要严格 figure/figcaption 语义可调整 Markdown 解析。同一段落内的 `![alt](src) *caption*` 写法会渲染为真正的 `<figcaption>`（渲染器支持）。
3. **全文检索 q=Penacony 命中 2 篇**：`/api/posts?q=Penacony` 实际命中 `penacony-after-dark` 与 `seven-tracks-for-the-astral-express`（后者正文提及 Penacony），UI 与 API 一致（防抖 1 次请求、2 条结果、首条正确进入 Penacony 文章）；任务说明中“Penacony 唯一结果”与实际语料/接口行为不符，唯一命中另用 `After Dark`（1 篇）验证。
4. **Journal 首屏 9 条 vs 总数 12**：`PAGE_SIZE=9`、masthead 计数 12、`Showing 9 of 12`、Load more 追加到 12；符合 BRIEF/QA-PLAN 的“9 per page + Load more”，任务描述“默认 12 条”按总数 12 与首屏 9 条分别验收。
5. **移动端搜索双 × 图标**：输入非空时，搜索栏内同时出现“清空输入 ×”（`aria-label="Clear search"`）与右侧“关闭面板 ×”（`aria-label="Close search"`），功能正确、语义区分清晰，视觉上略紧凑，可作后续 polish。
6. **Copy link 与剪贴板权限**：headless Chromium 授予 `clipboard-read/clipboard-write` 后复制成功（读取剪贴板内容 == 当前文章 URL，toast 为成功文案）；若未授权，代码会走 `execCommand` 降级并显示错误 toast，不阻塞（本次未强制触发失败分支）。
7. **移动端 Lightbox 交互**：实现为全屏按钮切换（next/prev 点按与首尾回绕）+ 关闭按钮 + 键盘 ←/→/Esc；触摸点按均通过。未实现左右滑动手势（非需求硬项，列为残余差异）。

---

## 5. 视觉巡检记录（人工逐张查看 ViewImage）

对 `qa/evidence/e2e/screenshots/` 全部 23 张截图逐张/分段检查（桌面整页截图另按 4 个纵向切片放大检查），结论如下：

| 截图 | 检查结论 |
|---|---|
| `desktop-1440-home-top.png` | 版式出色：左 2/3 hero + 右 Hive Buzz/Editor's note；hero 图真实（PGR）、标题 4 行无裁切、byline/CTA 清晰；**唯一问题：左上 COVER STORY/ISSUE 07 眉标在亮色天空上偏淡（P2-01）** |
| `desktop-1440-home-full.png`（full，1440×6509，5.3MB） | 分段检查：Worlds 5 瓷砖整齐真实；Dispatches bento（wide+vertical+promo 深色蜂窝卡）无空洞/错位，摘要 2–3 行省略号截断属设计；深色 interlude 引言对比强、居中平衡；Wall strip 6 图错落有致；Newsletter 蜂蜜/墨色分栏 + footer 巨型 NECTAR wordmark 完整；无破图/占位文案/重叠 |
| `desktop-1440-journal.png` | “The Journal” masthead、计数 12、chips/搜索/排序/状态行对齐；3 列卡片图真实、标题与摘要层级清晰，无溢出 |
| `desktop-1440-article-top.png` | 面包屑、PGR pill、日期/时长、大标题（Fraunces）、standfirst、作者 Monogram、Like/Save/Copy 操作按钮与封面顶部对齐良好，无重叠裁切 |
| `desktop-1440-article-body.png` | 修复后右侧 “In this dispatch” TOC（当前项高亮）与 Dispatch details 固定可见；竖版 pgr-liv 内联图居中 3:4 裁切、斜体蜂蜜左边线图注精致；正文行宽/行高舒适，无重叠 |
| `desktop-1440-article-comments.png` | 评论区标题/计数、表单两栏、Post comment 按钮、Monogram 种子评论对齐规范；截图右下两条 toast 为测试连续点击 Copy link 的瞬时提示（非产品问题） |
| `desktop-1440-gallery.png` | 4 列 Masonry 无异常空隙，6 个 Featured 徽标正常，图片真实、裁切得体；页头版权说明清晰 |
| `desktop-1440-lightbox.png` | 居中 1180×852 对话框，大图 contained 不变形；底部信息条（PGR/Featured、标题、caption、credit、Source ↗）层级清楚，前后按钮/关闭/计数/hints 无重叠 |
| `desktop-1440-studio-gate.png` | 左侧深色蜂窝引言卡 + 右侧 “Keeper of the keys” 表单卡，输入框 focus 可见、按钮与 demo 口令提示清晰，气质统一 |
| `desktop-1440-studio-editor.png` | 重新截取后干净无残留 toast：左侧 Dispatch 列表（封面缩略图/状态 pill/Edit-View-Delete），右侧 New dispatch 表单（自动 slug 提示、excerpt 字数），无错位 |
| `desktop-1440-404.png` | 淡蜂蜜蜂窝底纹 + 大号 404 水印 + 居中蜂标与 “Even bees get lost sometimes.”，双按钮与链接排布协调 |
| `desktop-1440-search.png` | 居中命令面板叠在半透明遮罩上，输入 “Penacony”、2 条结果（缩略图/HSR pill/作者·时长/标题）、搜索全部入口与底部键位提示清晰无截断 |
| `desktop-1440-home-error-state.png` | API 断网错误态居中（图标/标题/说明/`Reload the issue`），背景与 header/footer 完整，无坍塌 |
| `desktop-1440-home-image-fallback.png` | pgr-cover 404 时回退为 PGR 红渐变 + 蜂窝线框 + 大图文字，标题/摘要/CTA 仍然完整可读（眉标同样受 P2-01 影响） |
| `mobile-390-home-top.png` | 图在上/深色文字面板在下；标题 5 行完整、摘要、作者与两行 meta（Dec 18, 2026 换行）无裁切无遮挡；eyebrow 在深色底上对比充足 |
| `mobile-390-menu.png` | 全屏菜单：4 个大号衬线导航（当前 Journal 高亮）、Search / Join the hive 双按钮、5 个世界 chip，无重叠，关闭按钮清晰 |
| `mobile-390-search.png` | 搜索面板 370px 宽适配 390，输入框 44px 高、两条结果缩略图/标题/标签清晰，底部提示隐藏品牌名后不溢出 |
| `mobile-390-journal.png` | 单列布局；masthead/chips/搜索/排序/状态行依次堆叠无溢出；排序 segmented 与 chips 触控高度 38–40px |
| `mobile-390-article-top.png` | 标题/摘要/作者/三个操作按钮（40px 高）均在视口内，面包屑末尾省略号合理，封面图顶部正常 |
| `mobile-390-gallery.png` | 2 列瀑布流，卡片常显标题/游戏名渐变可读，Featured 徽标正常，无破图 |
| `mobile-390-lightbox.png` | 全屏 390×844 深色对话框，16:9 横图完整 contain，01/37 计数、关闭、左右按钮（44–46px）与底部信息/Source 按钮齐全 |
| `mobile-390-studio-gate.png` | 单列堆叠：深色引言卡在上、gate 表单在下，输入/按钮 50–52px 高，无溢出 |
| `mobile-390-studio-editor.png` | 重截后无 toast：编辑器标题、Title/Slug/Excerpt/World/Read time/Author/AuthorRole 字段全宽且可输入，底部保存按钮可见，无裁切 |

**其他视觉结论**：无破图图标、无空白卡片、无文字重叠/溢出、无未加载占位；字体（Fraunces/Manrope/JetBrains Mono）与蜂蜜琥珀主题贯穿全站；所有截图总大小 17.6MB，单张最大 5.46MB（`desktop-1440-home-full.png`，< 8MB 阈值，无需 JPEG 降级）。

---

## 6. 性能基线（隔离实例 8898，Chromium headless，localhost 无网络延迟）

> 说明：`DOMContentLoaded`/`load` 为文档加载事件（SPA 在 `load` 后才请求 API 并渲染 React 内容），因此另记录 `contentReadyMs`（从导航开始到页面核心内容就绪）；`totalTransfer` 为滚动加载全部懒加载图片后的完整资源传输量；LCP 为 `PerformanceObserver(largest-contentful-paint, buffered)` 记录值，属粗略基线。

| 页面 | DCL | load | 内容就绪 | LCP | 同源请求数 / 失败 / 外链 | 最大单资源 | 全页总传输（滚动后） | 字体传输 |
|---|---|---|---|---|---|---|---|---|
| 首页 `/` | 28 ms | 28 ms | 174 ms | 196 ms（img `wuwa-cover.jpg`，5768 px²） | 21 / 0 / 0 | 514,956 B（`pgr-crew.jpg`） | 4,011,992 B（20 资源，含 10 图 3.06MB + JS/CSS 936KB + 字体 337KB） | 336,872 B（4 个 woff2 子集） |
| 文章 `/journal/the-long-winter-of-babylonia` | 29 ms | 29 ms | 193 ms | 96 ms（`span.logo__word`，3364 px²） | 17 / 0 / 0 | 514,956 B（`pgr-crew.jpg`，相关文章缩略图） | 2,803,547 B（16 资源，5 图 1.83MB + JS/CSS 936KB + 字体） | 336,872 B（4） |
| 画廊 `/gallery` | 30 ms | 30 ms | 181 ms | 172 ms（img `pgr-cover.jpg`，76,775 px²） | 46 / 0 / 0 | 704,985 B（`hsr-march.jpg`） | 13,631,404 B（45 资源，37 图 12.68MB + JS/CSS 936KB + 字体） | 336,872 B（4） |

- **阈值观察**：首页加载无 >3s 现象（内容就绪 ~0.17s，LCP ~0.2s）；无 >1.5MB 单资源（最大 704,985 B 图片，符合预期）；字体总传输约 329KB（仅加载实际用到的 4 个拉丁子集），**未触发观察项**（`performance.observations = []`）。
- **图片加载策略**：首页 24 张图中仅 hero 为 `loading=eager` 且 `fetchpriority=high`，其余 23 张均为 `loading=lazy`；文章页封面 eager/high、内联图与其余 lazy（5 张中 4 张 lazy）；所有图片 `decoding=async`。
- 说明：JS/CSS 未压缩传输约 936KB（JS 484.5KB + CSS 114.2KB + 字体等），在本地/内网无压缩假设下仍远低于阈值；若部署环境启用 gzip/brotli 将进一步下降。

---

## 7. 诊断（console / pageerror / 网络）与数据完整性

| 指标 | 数值 |
|---|---|
| 会话数（独立 context / 页面监听） | 47 |
| 意外 console.error | **0** |
| React key 警告 | **0** |
| 未捕获 pageerror | **0** |
| 意外失败请求 | **0** |
| 意外同源 ≥400 响应 | **0** |
| 外链请求（非 8898 源） | **0** |
| 刻意豁免并单独计数 | console error 9、失败请求 3、4xx 响应 6（见下） |

**刻意豁免明细**（均由负向/韧性用例故意触发，均被应用优雅处理）：
- Studio：错误口令 401（`/api/auth/login`）、损坏 token 401（`/api/auth/me`）、空表单保存 400（`POST /api/posts`）、未发布/已删除 QA 文章的公共 404（`/api/posts/qa-test-dispatch-*`）。
- 未知文章 slug `/journal/no-such-dispatch` 的公共 404。
- 韧性用例：`page.route(abort)` 的 `/api/posts*` 与 `/api/gallery*` 失败，以及 `pgr-cover.jpg` 的 404。
- 未出现任何非预期的 console error、key 警告、pageerror、失败请求或 4xx/5xx。

**数据完整性**：
- 生产 8787：只读冒烟前后 `counts` 均为 `posts 12 / published 12 / drafts 0 / comments 5 / gallery 37 / subscribers 0`；未触发任何写请求。
- 隔离 8898：种子 12 篇 slug/顺序/状态（全 published）在 Studio 全流程后完好；QA 测试文章（`qa-test-dispatch-*`）已通过 UI 删除并经 API 二次确认无残留；Like 恢复为 72；2 条 QA 评论与 1 个订阅者仅存在于临时库，脚本结束随 `/tmp/nectar-qa-e2e/` 删除。

---

## 8. 可访问性结果

- **每页基线**（`/`、`/journal`、`/journal/:slug`、`/gallery`、`/studio` gate、`/studio` 登录后工作台、404）：全部满足**恰好 1 个可见 `<h1>`**、**1 个 `<main>`**、`html lang="en"`、`title` 含 NECTAR；7 页可见图片 alt 检查 0 缺失（装饰性背景图/已命名控件内缩略图按规范豁免）；所有可见按钮/链接具备可访问名称（含仅图标按钮 aria-label），**0 个 unnamed 控件**。
- **键盘与焦点**：首页连续 Tab 16 站——首站为聚焦可见的 Skip to content，覆盖 logo、4 导航、搜索按钮、Join the hive、hero 标题链接（`::after` 焦点环使用蜂蜜色 2px outline）、卡片链接（`::after` 2px outline）、Worlds 瓷砖；16/16 `:focus-visible` 命中且有可见 outline/阴影。
- **对话框**：搜索面板、移动端全屏菜单、Lightbox 均 `role=dialog` + `aria-modal="true"` + `aria-label`，初始焦点在面板内，Tab 焦点陷阱生效（8–9 次 Tab 不逃逸），Esc 关闭并恢复触发元素焦点与浏览器滚动；Studio 删除确认 `role=alertdialog` + `aria-modal=true` + 焦点入内 + body 锁定。
- **对比度**：正文/标题调色板对比度充足——ink/paper 16.05、ink-body/card 13.83、ink-soft/paper 8.17、on-dark 15.92、honey/dark 9.89、ink-mute/paper 4.74。低于 AA 的两处：`ember-deep/paper 4.24`（次要小号 mono 标签，观察项）与 **hero 眉标叠在插画上约 2.0–2.8:1（P2-01 缺陷）**。
- **触控与可读性（390）**：burger 44×44、search 42×42、chips 40px 高、Journal segmented 38px、搜索面板输入框 44px / 结果按钮 88px / 关闭 40px、Lightbox 关闭 44px / 前后 46px、Studio 输入与按钮 46–52px；移动端正文/摘要 15–17px，行高舒适；移动端 hero meta 计算字号 10.5px（mono uppercase，on-dark-soft 对比约 8.99:1，未裁切）。
- `prefers-reduced-motion: reduce` 下动画禁用、reveal 默认可见、功能与布局完好。

---

## 9. 响应式与溢出

- **矩阵**：360×800、390×844、768×1024、1024×768、1280×800、1440×900、1920×1080 × 6 页面（`/`、`/journal`、文章页、`/gallery`、`/studio` gate、404）共 42 组，加 9 组关键动态状态（移动端首页滚动后、Journal、文章、画廊、Lightbox 关闭后、Studio 编辑器、`reduced-motion` 三页）共 **51 组**：`documentElement.scrollWidth == clientWidth` 全部相等，且逐个可见元素边界扫描 **0 个越界元素**（已考虑 `.ticker`/横向滚动容器的合法裁剪）。
- **断点**：≤980px 桌面导航隐藏/burger 出现；≤800px `Join the hive` 隐藏；1024px 桌面导航与 Join 可见、burger 隐藏；360px 下 logo/search/burger 互不重叠且在视口内（search 42px、burger 44px）。
- **移动端横向滚动区**：Worlds 5 瓷砖 `scroll-snap-type: x mandatory`，可滑到最后一个瓷砖；Wall strip 同样为横向滑动条，不引发页面横向溢出。
- **Masonry**：桌面 4 列 / ≤1180 3 列 / ≤860 2 列；仅 `pgr-liv.jpg`（portrait）使用 3:4 竖版比例；无异常巨大空隙。
- **图表/表格/代码块**：Markdown 容器具备溢出滚动包装（本次种子内容无超宽元素，未触发溢出）。

---

## 10. 未覆盖项与残余风险

1. **生产写的隔离**：生产 8787 仅只读冒烟；全部写流程在隔离实例 8898 上完成（同 dist、同后端、独立 seed DB）。生产与隔离的行为一致性通过 API 预期 + 首页/文章/图库/期刊 DOM 与数值核对（P10 通过），但未直接向生产 DB 写入。
2. **浏览器覆盖**：仅 Chromium 156 headless；未测 Firefox / Safari / 真机 iOS/Android 及真实触摸手势（移动端使用 Playwright `has_touch + is_mobile` 模拟 tap）。Lightbox 无左右滑动手势（按实现的按钮/键盘/Esc/遮罩交互验证）。
3. **剪贴板降级分支**：已授权场景成功；无权限时的 `execCommand` 降级/错误 toast 分支仅代码审阅，未强制触发。
4. **Cmd+K**：Linux 环境无物理 Cmd 键，使用合成 `KeyboardEvent({key:'k', metaKey:true})` 验证 Layout 快捷键分支。
5. **性能测量局限**：localhost 无延迟、无缓存冷启动、单次采样；LCP 为粗略值（文章页 LCP 记录为 logo 文字，而非封面图，反映 headless 下的 LCP 判定）；未测 CLS/INP/Long Tasks、弱网节流、低端设备，也未做 bundle 体积预算门禁（当前 JS/CSS 未压缩约 936KB）。
6. **视觉对比度**：hero 眉标对比度为截图像素取样估算而非逐像素/axe 自动扫描；未运行 axe-core 全量规则或屏幕阅读器（NVDA/VoiceOver）实测；仅验证语义、名称、焦点与对比度基线。
7. **产品在测试窗口内发生过更新**：17:49 前端修复 sticky TOC 并重建 dist；最终结果基于此后稳定构建（`index-CGoZC4Od.js` / `index-Dq-Qk3lT.css`，运行前后 md5 一致）。如后续还有源码/构建改动，应重新执行 `python3 qa/e2e_stability.py`。
8. **种子内容与任务描述的细微差异**：`q=Penacony` 命中 2 篇（见 §4 观察 3）；Journal 首屏 9 条（见 §4 观察 4）；内联图图注为紧随 figure 的斜体段落（见 §4 观察 2）。

---

## 11. 证据与复跑

- 机器可读结果：`qa/evidence/e2e-results.json`（`summary 269/269/0`、分组统计、完整 checks 列表 269 条、`failures: []`、`consoleSummary`、47 个会话 `diagnostics` 台账、51 组 `overflow` 测试与 0 违规、`performance`、`accessibility`、`screenshots`、`observations`、`notes`、`isolatedFinalHealth`、`environment`）。
- 日志：`qa/evidence/e2e/logs/full-run.log`（最终全量运行的完整 PASS/FAIL 输出）、`isolated-server.log`、`seed.log`。
- 截图：`qa/evidence/e2e/screenshots/`（23 张，桌面 1440×900 的 home-top/home-full/journal/article-top/article-body/article-comments/gallery/lightbox/studio-gate/studio-editor/404/search/home-error-state/home-image-fallback；移动 390×844 的 home-top/menu/search/journal/article-top/gallery/lightbox/studio-gate/studio-editor）。
- 复跑：`cd /workspace/nectar-blog && python3 qa/e2e_stability.py`（自起自停隔离实例，清理临时目录；任何遗留缺陷或回归都会使退出码非 0 并在 `e2e-results.json#failures` 中给出 name/expected/actual）。
