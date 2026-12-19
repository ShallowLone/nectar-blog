# NECTAR — API 稳定性测试报告（tester-api）

- 测试日期：2026-12-19（Asia/Shanghai，本地环境 `2026-12-19T09:36Z` 完成最终回归，含 `GET /api/admin/posts/:id` 追加接口验证）
- 测试角色：API 稳定性测试蜂（只测试、不修改任何产品源码；所有写入仅指向独立临时数据库）
- 结论：**PASS — 116/116 项检查通过，0 失败，零 5xx；无 P0/P1 阻塞缺陷，两个 P2 观察项均已修复/同步并回归验证，新增草稿取回接口回归通过，API 稳定性可放行**
- 证据文件：
  - 脚本：`qa/api_stability.py`
  - 结构化结果：`qa/evidence/api-results.json`（`generatedAt: 2026-12-19T09:36:08.914Z`）
  - 独立实例日志：`qa/evidence/api-isolated-server.log`
  - 本报告：`qa/evidence/api-report.md`

---

## 1. 环境与执行命令

| 项目 | 值 |
|---|---|
| 项目根目录 | `/workspace/nectar-blog` |
| 被测独立实例 | `http://127.0.0.1:8899`（`PORT=8899`，`DB_PATH=/tmp/nectar-qa-api/qa.db`） |
| 生产只读目标 | `http://localhost:8787`（仅 GET，无任何写操作） |
| Python / requests | Python 3.11.1 / requests 2.34.2 |
| Node | v22.22.3（`node --disable-warning=ExperimentalWarning`） |
| 契约基线 | `API_CONTRACT.md`（2026-12-19 17:30 更新后的版本，含追加接口 `GET /api/admin/posts/:id`；脚本内 `SEED_POSTS`/`INLINE_IMAGES` 与接口断言已同步） |
| 临时数据 | 测试结束已删除 `/tmp/nectar-qa-api/`；`backend/data/nectar.db` stat 前后一致（未被本脚本改动） |

实际执行流程（脚本自动完成）：

```bash
# 1) 独立临时库 seed（脚本内部等价命令，确认 seed 尊重 DB_PATH）
DB_PATH=/tmp/nectar-qa-api/qa.db node --disable-warning=ExperimentalWarning backend/src/seed.js

# 2) 启动独立实例
PORT=8899 DB_PATH=/tmp/nectar-qa-api/qa.db node --disable-warning=ExperimentalWarning backend/src/server.js

# 3) 全量 API 稳定性测试（自起实例 + 生产只读 + 重启/持久化）
cd /workspace/nectar-blog && python3 qa/api_stability.py
```

常用可选参数：

```bash
python3 qa/api_stability.py --no-prod                              # 跳过生产只读检查
python3 qa/api_stability.py --base-url http://127.0.0.1:8899 --no-prod
#   --base-url：对已启动的“一次性、干净种子”实例执行 B–I（跳过 S 与 J）
python3 qa/api_stability.py --port 8899 --prod-url http://localhost:8787
```

退出码：全部通过为 `0`，任一失败为非 `0`（本轮 `0`）。

---

## 2. 分组结果统计

| 组 | 范围 | 通过 / 总数 | 结果 |
|---|---|---:|---|
| S | 测试环境准备（独立实例/seed 尊重 DB_PATH） | 1 / 1 | PASS |
| A | 生产只读：健康、静态/SPA 与数据同步（含 12 篇种子内容、37 条 gallery 对照契约与 manifest） | 7 / 7 | PASS |
| B | 公共只读 API：Health / Games / Posts（分页、边界、排序、game/tag/q/组合筛选、12 篇详情） | 18 / 18 | PASS |
| C | Gallery（37 条、形状/排序、game、featured、组合） | 5 / 5 | PASS |
| D | 点赞（校验、未知/草稿、切换、多 clientId 独立、联动） | 10 / 10 | PASS |
| E | 评论（种子计数/倒序、创建/trim、边界、XSS 原样存取、隔离） | 11 / 11 | PASS |
| F | 订阅（201/200 判重、大小写/空格规范化、非法邮箱、计数） | 7 / 7 | PASS |
| G | 鉴权与 Studio CRUD（登录/token/401、默认值/派生 slug、校验、PUT/DELETE、级联、admin 详情取回 `GET /api/admin/posts/:id`） | 39 / 39 | PASS |
| H | 错误处理与安全（未知路由、malformed JSON、413、泄漏扫描、__proto__、CORS） | 6 / 6 | PASS |
| I | 并发与负载（60 并发读、300 顺序读、30 并发点赞/取消、20 混合读写） | 6 / 6 | PASS |
| J | 持久化与重启（SIGTERM 优雅关闭、同库重启、删除清理、再次 seed 幂等） | 6 / 6 | PASS |
| **合计** | | **116 / 116** | **PASS（0 FAIL）** |

本轮新增/强化检查：
- **G17a–G17e（新增，`GET /api/admin/posts/:id` 追加接口）**：
  - **G17a**：缺失 Authorization、空 Bearer、乱码 token、篡改签名、错误密钥、过期 token 访问该接口（published fixture 与 draft 均测）全部 401 JSON，响应不含 `post`/`token`。
  - **G17b**：新建 draft 后带 token GET `/api/admin/posts/{id}` → 200 `{post}`，`id/slug/status=draft/body/title/excerpt/game/tags/views/likes/createdAt/updatedAt` 与创建内容一致；该草稿不在公共 `/api/posts` 列表且公共详情 404 `POST_NOT_FOUND`；published fixture 同样可取且字段一致。
  - **G17c**：PUT 修改 body 后再次 GET → 200 返回最新 `body`（与 PUT 后存储值一致），`updatedAt` 严格变新且与 PUT 响应一致，`id/slug/status=draft/title` 不变。
  - **G17d**：不存在 id `999999` 与非法 id `abc`、`1.5` → 全部 404 JSON `POST_NOT_FOUND`（无 `post` 字段）。
  - **G17e**：DELETE 草稿 204 后 GET `/api/admin/posts/{id}` 连续两次均 404 JSON `POST_NOT_FOUND`，DB `posts` 行数为 0，admin 列表恢复为删除前数量减一且不再包含该文，公共详情 404。
- **A06**：生产 8787 健康计数精确 `12/12/0/5/37/0`，12 篇种子详情逐字段对照最新契约（含 `penacony-after-dark` 封面 `/images/gallery/hsr-penacony.jpg` 与内联图 `![Acheron in the neon hush of Penacony](/images/gallery/hsr-acheron.jpg)`）。
- **A07**：生产 `/api/gallery` 37 条与 `shared/gallery.json` 逐条逐字段一致，`?game=hsr` 7 条精确一致，并抽查真实标题/credit（`pgr-cover.jpg` = "Dusk on the Broken Overpass"、`wuwa-cover.jpg` = "The Cast Before the Lament"、`hsr-penacony.jpg` = "Golden Hour over Penacony"、`hsr-acheron.jpg` = "Acheron: Violet Stillness"）。
- **B10c（强化）**：`q` 对 JSON 结构字符与 SQL 特殊字符的精确语义断言（详见第 5 节 P2 #1 验证）。
- **B10e（新增）**：标签文字搜索回归——`q=Cover Story`（post1 标签独有短语）仅命中 `the-long-winter-of-babylonia`；`q=Cover`、`q=story` 命中集合与全字段真值一致且包含 post1；`q=Penacony` 命中集合与真值一致且包含 `penacony-after-dark`。

---

## 3. 关键稳定性指标（独立实例，2026-12-19 最终回归）

所有并发/延迟统计为本地回环网络下数值，延迟单位 ms，p95 采用 nearest-rank 方法。

| 场景 | 请求数 | 失败 / 5xx / 非 JSON | 延迟 min / median / p95 / max | 备注 |
|---|---:|---|---|---|
| 并发 60 混合读（health/posts/详情/gallery，60 线程） | 60 | 0 / 0 / 0 | 3.245 / 10.289 / 21.736 / 26.528 | 全部 200、形状校验通过；wall 71.40 ms |
| 顺序 300 混合读（keep-alive Session） | 300 | 0 / 0 / 0 | 0.884 / 1.083 / 1.413 / 2.412 | mean 1.126 ms；wall 346.20 ms |
| 并发 30 不同 clientId 点赞 | 30 | 0 / 0 / 0 | 3.775 / 7.797 / 15.763 / 15.864 | 响应 likes 集合恰为 1..30；详情 `likes` 0→30；DB `post_likes` 30 行；wall 38.04 ms |
| 并发 30 取消点赞 | 30 | 0 / 0 / 0 | 3.602 / 8.508 / 15.211 / 15.846 | 全部 `liked:false`；`likes` 恢复 0；DB `post_likes` 0 行；wall 36.43 ms |
| 并发 20 混合读+写（16 读 + 2 评论 + 2 草稿创建） | 20 | 0 / 0 / 0 | 1.813 / 6.142 / 11.137 / 13.312 | 写入全部生效；无 `SQLITE_BUSY`/`database is locked`/`Unhandled error`；服务端日志干净；wall 26.31 ms |

其他稳定性相关观察：

- 全量测试期间所有预期 4xx/5xx 响应审计（H04）：**全部为 JSON**、均含 `error` 字符串，**无 HTML 错误页、无堆栈、无 `/workspace`/`node_modules` 路径泄露、无 5xx**。
- 限流：未触发 429。写入受限接口（like/comment/subscriber）单实例生命周期内调用约 120 次（阈值 240/min），登录约 9 次（阈值 120/min）；脚本有意未去压测限流阈值。
- 优雅关闭：两次 SIGTERM 均返回退出码 0（分别约 68.37 ms / 68.81 ms 退出），日志含 `SIGTERM received — shutting down gracefully…`，8899 端口立即释放；测试结束临时目录已清理，无残留进程（J06 通过）。
- 持久化：重启后文章/评论完整保留，`gallery` 启动时重新同步为 37 条；连续两次 `seed` 均重置为 12 posts / 12 published / 0 drafts / 5 comments / 37 gallery / 0 subscribers / 0 post_likes。
- 生产只读：`/api/health` 200（`12/12/0/5/37/0`、uptime 数字、timestamp 合法）；`/`、`/journal`、`/gallery`、`/studio`、`/journal/the-long-winter-of-babylonia`、随机不存在路径全部 200 HTML 且为同一 SPA `index.html`；`/api/nope` 为 404 JSON；响应头无 `x-powered-by`、有 `nosniff` 与 CORS；12 篇种子详情与最新契约逐字段一致；37 条 gallery 与最新 `shared/gallery.json` 逐字段一致。

---

## 4. 已验证的关键边界

- **默认与实现一致性（B）**：`/api/games` 5 个游戏 id/name/shortName/studio/year/color 精确匹配，`postCount` = `{pgr:3, wuwa:3, genshin:2, hsr:2, zzz:2}`（总和 12）；默认 12 篇仅 `published`、`createdAt DESC`、`tags` 为数组、`featured` 布尔、`commentCount` 与评论表联动（2/2/1/0…）。
- **分页/边界（B）**：`limit` 0→1、负数→1、999→50、非数字/空→12、`2.9`→2；`offset` 负数/非法→0、超大→空数组且 `total` 不变；`total` 恒为过滤后总数。`sort=popular`（likes DESC）、`sort=quick`（readTime ASC, createdAt DESC）逐项断言，未知 sort 回退 latest。
- **搜索与筛选（B）**：`q` 大小写不敏感，覆盖标题、作者、标签、**正文独有词**（动态选取）、**摘要独有词**（动态选取）；`%`、`_`、`'` 按字面匹配（`%`/`_` 转义生效），SQLi 字符串按字面返回空结果不报错；`q="` 与 JSON 结构片段 `["`、`"]`、`","`、`, "` 精确 0；`q=[`、`q=]` 仅命中正文 Markdown 图片语法含方括号的 6 篇（不再误命中全库 12 篇）；`q=,` 命中全字段真值 12 篇（正文/摘要/标题中合法逗号），不再来自 tags JSON 结构；标签文字 `Cover Story`/`Cover`/`story` 命中 post1、`Penacony` 命中 `penacony-after-dark`；纯空格等价于无 q（12 篇）；500 字符超长 q 截断到 100 字符且不 500；`tag=` 大小写不敏感精确匹配（`cul` 不匹配 `Culture`）；`game` 逐游戏计数 3/3/2/2/2，未知 game 200 空数组；`game+tag+sort+limit+offset`、`q+game+sort`、`q+game+tag`、冲突组合均有断言。
- **12 篇详情（B）**：字段（标题/游戏/封面/作者/角色/readTime/featured/tags/views/likes/commentCount）与最新契约表逐项一致；每篇正文含 ≥3 个 `##`、引用、列表，post 1–5 含契约指定的完整内联图 Markdown（含 alt 与路径）；GET 详情不修改 `views`/`likes`；未知 slug 返回 404 `{code:"POST_NOT_FOUND"}`。
- **Gallery（C）**：默认 37 条与 `shared/gallery.json` 逐条逐字段一致（含 `src=/images/gallery/<file>`、排序 `(order ASC, id ASC)`）；各游戏 8/8/7/7/7 条；`featured=true` 6 条全为 featured；`game+featured` 组合各 1/2/1/1/1；未知 game 为空。测试时 `frontend/dist/images/gallery` 中 37/37 个文件均已存在。
- **生产数据同步（A06/A07）**：生产 12 篇种子与契约基线完全一致；`penacony-after-dark` cover=`/images/gallery/hsr-penacony.jpg`，正文含 `![Acheron in the neon hush of Penacony](/images/gallery/hsr-acheron.jpg)`，旧内联图不存在；`/api/gallery` 37 条与 manifest 无差异，`/api/gallery?game=hsr` 7 条（`hsr-cover.jpg`、`hsr-express.jpg`、`hsr-penacony.jpg`、`hsr-acheron.jpg`、`hsr-firefly.jpg`、`hsr-kafka.jpg`、`hsr-march.jpg`）及真实标题/credit/caption/sourceUrl 逐字段一致。
- **点赞（D）**：缺失/空/过短/过长（81）/非字符串（数字、数组、null、对象、布尔）均 400 `VALIDATION_ERROR` 且 `fields.clientId`；未知与 draft slug 均 404 且不计数；首次切换 `liked:true` 且 `likes` 1（响应/详情/列表三方联动、类型 bool/int）；再次切换还原 0；A/B/C 三个 clientId 独立累加到 3，再依次取消 2→1→0，DB `post_likes` 归零。
- **评论（E）**：种子评论 post1=2（Mono 最新、Aster）、post2=2（Wren 最新、Kite）、post3=1（Halo），时间倒序；合法创建 201 且 author/body 两端 trim；缺失/空/过短、author>40、body>800、纯空白、非字符串均 400 `VALIDATION_ERROR` 且 `fields` 指明字段；author=40 与 body=800 最大边界（输入带首尾空格）201；未知/草稿 slug 404；XSS payload `<script>alert(1)</script><img src=x onerror="alert(2)">` 原样存取且 JSON 响应；其他文章（含种子 4 篇）评论计数不变，`health.counts` 同步正确。
- **订阅（F）**：首个合法邮箱 201 `alreadySubscribed:false`、count 1；同邮箱重复 200 `true` 计数不变；全大写、首尾空格、大写+空格变体均 200 `true`；无 @/无域名/无点域名/内部空格/空/纯空白/>254/非字符串（数字、null、数组）全部 400 `VALIDATION_ERROR` 且 `fields.email`；第二个混合大小写+空格邮箱 201 后小写重复 200，count=2；`/api/subscribers/count` 与 `health.counts.subscribers` 一致。
- **鉴权（G）**：错误密码 401 `INVALID_CREDENTIALS`；空/非字符串/缺失密码 400 或 401 且不发 token；`honeycomb` 登录 200 返回 token/`expiresAt`（约 12h 后）/`role:"editor"`；`/api/auth/me` 200 且 expiresAt 与登录一致；缺失/空 Bearer/Basic/乱码/篡改 payload/篡改签名/多余字符/错误密钥签名/过期 token/错误角色 token/三段 token 全部 401；`GET /api/admin/posts`、`GET /api/admin/posts/:id`（无头/空 Bearer/乱码/篡改签名/错误密钥/过期，fixture 与 draft 均测）、`POST /api/posts`、`PUT /api/posts/1`、`DELETE /api/posts/1` 未授权均 401，且种子文章未被改写/删除、admin total 不变。
- **admin 文章详情（G17）**：`GET /api/admin/posts/:id` 对 draft 与 published 均 200 返回 `{post}` 完整正文（id/slug/status/body 等与创建/更新内容一致）；PUT 修改 body 后再次 GET 立即反映最新 body 且 `updatedAt` 推进并与 PUT 一致；不存在的 `999999` 与非法 `abc`/`1.5` 均 404 JSON `POST_NOT_FOUND`；DELETE 草稿后连续 GET 均 404、DB 行清除、admin 列表恢复；草稿不进入公共列表且公共详情 404。
- **Studio CRUD（G）**：admin 列表 14 条（12 种子 + fixture + draft），含 draft/published，按 `updatedAt DESC`；草稿公共列表不可见、详情 404、admin 可见；仅必填创建 201：标题/摘要/正文 trim、slug 派生、`status=draft`、`tags=[]`、`cover=/images/gallery/{game}-cover.jpg`、`coverAlt=title`、`author="Nectar Desk"`、`authorRole="Contributor"`、`readTime=5`、`featured=false`、`views/likes=0`、`createdAt=updatedAt`；显式重复 slug 409 `SLUG_TAKEN`；同标题三次派生 `base`/`-2`/`-3`；非法 slug（大写/空格/下划线/前导连字符/双连字符/81 字符/非字符串）全部 400 且 `fields.slug`；必填缺失/空、超长与非法枚举（12 字段批量）、错误类型（12 字段批量）、tags 元素级非法、readTime 小数/null/"5.5"、cover 路径穿越均 400 且 `fields` 全键、文章总数不变；未知字段与 `__proto__`/`constructor` 被忽略（views/likes 仍 0，响应无额外键）；全部最大合法边界（title 140、excerpt 300、body 30000、tags 6×24、readTime 60、author/authorRole 60、coverAlt 200、featured true、published）创建 201 并原样返回；PUT 仅改 title/excerpt 时其他字段与 slug/createdAt 不变、updatedAt 变新；发布后公共可见、admin 置顶；取消发布后公共 404 且列表隐藏；featured/tags/readTime/author/authorRole/cover/coverAlt/game 更新生效；PUT slug 冲突 409；未知/非数字 id 404；空 body `{}` 返回 200 内容不变（仅 updatedAt 刷新，合理）；尝试改 id/views/likes 被忽略保持原值；PUT 非法 title 400 且文章不变；DELETE 返回 204 空 body、随后详情/评论/点赞 404、admin 移除，DB `posts/comments/post_likes` 对应行均为 0；重复/未知/非数字 id 删除 404；删除后可用同一显式 slug 重建再删。
- **错误处理与安全（H）**：未知 `/api/*`（GET/POST/DELETE/PATCH，含 `/api/posts`、`/api/posts/1` PATCH）统一 404 JSON `NOT_FOUND`；malformed JSON（subscribers/login/posts，`Content-Type: application/json`）400 JSON `INVALID_JSON` 且无副作用；1.2MB body（subscribers/posts）413 JSON `PAYLOAD_TOO_LARGE` 且无副作用；全量错误日志扫描通过；`__proto__`/`constructor` 请求体不异常不污染响应；CORS 预检 OPTIONS 返回 2xx，允许 POST/PUT/DELETE/GET 与 `content-type,authorization`，API 与 Gallery 响应含 `access-control-allow-origin`，`x-content-type-options: nosniff`，无 `x-powered-by`。
- **并发（I）**：见第 3 节；删除 fixture 后其评论/点赞级联清除（DB 直查三表归零），health 恢复 `12/12/0/5/37/2`（2 为 F 组订阅），公共/admin 均 12 篇，仅剩 12 篇种子 + 2 条测试订阅。
- **持久化（J）**：创建 published 文章 + 评论 → SIGTERM 优雅退出码 0 → 同 DB_PATH 重启 → 文章字段与 1 条评论仍在、公共列表 13 篇、gallery 重新同步 37 条、counts `13/13/0/6/37/2`；DELETE 后级联清除并回到 `12/12/0/5/37/2`；再连续两次 `seed` 幂等重置为 `12/12/0/5/37/0` 且无任何 `qa-*` 残留 slug；8899 无残留监听、`/tmp/nectar-qa-api` 已删除。

---

## 5. 缺陷清单与观察项处置

### 阻塞发布缺陷

**无。** 本轮未发现 P0/P1 缺陷，也未发现违反契约且阻塞 API 发布的 P2 缺陷。

### 原 P2 观察项处置结果

1. **P2 #1 — `q` 搜索 JSON 结构字符误命中：✅ 已修复并验证（FIXED / VERIFIED）**
   - 修复位置：`backend/src/app.js:503`，标签条件由 `lower(p.tags) LIKE ?` 改为 `EXISTS (SELECT 1 FROM json_each(p.tags) je WHERE lower(je.value) LIKE ? ESCAPE '\')`。
   - 本轮验证（独立新种子实例，B10c / B10e 全部 PASS）：
     - `q="`：`total=0`（修复前为 12，因 tags JSON 文本含引号）。
     - `q=["`、`q="]`、`q=","`、`q=, "`：均 `total=0`（修复前这些 JSON 序列化片段会命中全部多标签文章）。
     - `q=[`、`q=]`：`total=6`，精确等于全字段真值（`the-long-winter-of-babylonia`、`beyond-the-tides-wuthering-waves`、`penacony-after-dark`、`the-quiet-radicalism-of-teyvat`、`new-eridu-style-guide`、`teyvats-table` 正文内 Markdown 图片语法 `![alt](path)` 合法含 `[`/`]`），**不再误命中全库 12 篇**。
     - `q=,`：`total=12`，精确等于全字段真值（12 篇正文/摘要/标题中均有合法英文逗号），但命中已来自正文/摘要/标题而非 tags JSON 结构（结构逗号已由上述 `","` / `, "` / `["` / `"]` 全 0 反证）。
     - 说明：编排者期望 `q=[`、`q=]`、`q=,`“对全库 total=0”，但按契约 `q` 覆盖 `body` 等字段，种子正文本身合法含 `[]`（6 篇）与 `,`（12 篇），因此精确 0 只适用于 `"` 及 JSON 结构片段；脚本以全字段真值（`matches_q`）做精确断言，未硬编码与内容事实不符的 0，避免假失败/假通过。
     - 标签文字搜索回归：`q=Cover Story`（post1 标签独有短语，标题/摘要/正文/作者均不含）仅命中 `the-long-winter-of-babylonia`（1 篇）；`q=Cover`、`q=story` 命中集合与真值一致且均含 post1；`q=Penacony` 命中集合与真值一致且含 `penacony-after-dark`。
     - 原有 `%`、`_`、`'`、`a_b`、SQLi 字符串测试全部继续通过（按字面匹配、无 500/注入）。

2. **P2 #2 — 生产 8787 数据同步：✅ 已同步并验证（SYNCED / VERIFIED）**
   - 生产 `/api/health`：`counts = {posts:12, published:12, drafts:0, comments:5, gallery:37, subscribers:0}`。
   - 生产 `/api/posts/penacony-after-dark`：`cover=/images/gallery/hsr-penacony.jpg`，正文含 `![Acheron in the neon hush of Penacony](/images/gallery/hsr-acheron.jpg)`，旧封面/旧内联图已不存在；A06 对 12 篇种子详情逐字段核对全部一致。
   - 生产 `/api/gallery`：37 条与最新 `shared/gallery.json` 逐条逐字段一致；`/api/gallery?game=hsr` 返回 7 条且逐字段一致（含 `hsr-penacony.jpg` "Golden Hour over Penacony"、`hsr-acheron.jpg` "Acheron: Violet Stillness" 的真实 credit/caption/sourceUrl）；抽查 `pgr-cover.jpg` = "Dusk on the Broken Overpass"、`wuwa-cover.jpg` = "The Cast Before the Lament" 等真实标题/caption/credit 全部与 manifest 一致。

3. **非缺陷记录**：Gallery 静态文件首轮为 21/37，此前已补齐；本轮 37/37 个文件均存在于 `frontend/dist/images/gallery`，未作为失败项。

---

## 6. 未覆盖 / 残余风险

- **生产写接口**：按要求对生产 8787 仅做只读检查；点赞/评论/订阅/登录/CRUD 的正确性均在独立实例上验证，未对生产产生任何写操作。
- **限流边界**：未刻意触发 240/min（写接口）与 120/min（登录）限流，也未验证 429 响应体与 `Retry-After` 文案；脚本写入量保持在阈值内。前端对 429 的提示/重试体验不在本脚本范围。
- **XSS 渲染层**：仅验证 API 原样存取与 JSON 响应（`application/json` + `nosniff`），未在浏览器中执行 payload；渲染端转义/防执行由 E2E 测试覆盖。
- **非 ASCII 大小写搜索**：契约要求 `q` 大小写不敏感，实现依赖 SQLite `lower()`（ASCII 折叠）；本脚本验证了 ASCII 大小写不敏感与 unicode 查询不 500/不注入，未对非 ASCII 大小写折叠做语义断言。
- **Gallery manifest 热变更/缺失容错**：重启时 gallery 37 条同步已由 J 覆盖；未单独构造“运行中替换 manifest 后重启/缺失 manifest”场景（不在本次任务矩阵内）。
- **多进程/真实网络并发**：并发与延迟数据为单 Node 进程 + WAL + 本地回环下的结果；多实例共享 SQLite 或公网延迟下的表现未覆盖。
- **`--base-url` 模式**：仅执行 B–I（跳过 S 与 J，无法控制外部进程/临时库直查）；且假定目标为一次性干净种子实例，不应指向生产。
- **契约同步**：脚本内种子基线表为 2026-12-19 17:16 版本；若 `API_CONTRACT.md` 或 `seed-data.js` 后续再调整种子字段/封面，需要同步更新 `qa/api_stability.py` 顶部的 `SEED_POSTS` / `INLINE_IMAGES` 断言基线。

---

## 7. 重跑方式

```bash
cd /workspace/nectar-blog
python3 qa/api_stability.py
# 全量 116 项（自起 8899 临时实例 + 生产 8787 只读 + 重启/持久化），退出码 0 表示全部通过
# 结果写入 qa/evidence/api-results.json，独立实例日志写入 qa/evidence/api-isolated-server.log
```
