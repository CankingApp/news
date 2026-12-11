# RUNBOOKS_AND_PITFALLS.md — 操作手册、踩坑沉淀与演进清单

## 1. 标准操作手册（Runbooks）

### Runbook A：每日主线日报发布
1. 同步远端：`git pull --ff-only origin main`。
2. 实时采集（输出写入被忽略的 `data/`）：
   ```bash
   mkdir -p data
   OPC_OUT_DIR=data OPC_TZ_OFFSET=-7 OPC_TZ_LABEL=MST \
     python3 scripts/opc_radar_demo.py --watchlist config/opc_watchlist.json
   ```
3. 审阅 `data/opc_signals_global.json` 中新增的非中文条目，按 `playbook/SCHEMAS.md` 与 `playbook/EDITORIAL_AND_VIBE.md` 更新 `data/opc_signal_enrich_global.json`（保留仍在使用的 `cn:<note_id>` 键）。
4. 基于本期真实信号，更新 `data/opc_insights_global.json`（从**中国 ↔ 海外双向信息差与外贸/跨境**视角筛选；填写 `gap_type`、`info_gap`、`trade_mechanism`、`evidence_chain` 逐环标明 `verified`/`unverified`、缺失数字一律写 `待查证` 并配核验动作；补齐 `merchant_verdict` 与顶层 `merchant_brief` 消费避坑；核对每条 `signals[].url` 存在于本期快照并检查 2×2 矩阵标签防重叠）。
5. 发布公开安全静态站：
   ```bash
   OPC_OUT_DIR=data python3 scripts/opc_radar_demo.py \
     --from-cache --watchlist config/opc_watchlist.json --publish-dir docs
   ```
6. 校验并推送：
   ```bash
   python3 scripts/verify_repo.py
   git status --short
   git add docs/
   git commit -m "data: publish YYYY-MM-DD OPC daily report"
   git push origin main
   ```

### Runbook B：每 3 天刷新 X Community Notes 延迟快照
1. 流式扫描官方公开快照（不加 `--keep-zip`，结束后自动清理 `/tmp/x_cn_cache` 下的压缩包）：
   ```bash
   mkdir -p data
   OPC_TZ_OFFSET=-7 OPC_TZ_LABEL=MST \
     python3 scripts/x_community_notes_radar.py \
     --hours 72 --top 20 --join-status --oembed-top 10 --out-dir data
   ```
2. 核对 `/tmp/x_cn_cache` 无大体积 `.zip` 残留（单次累计压缩包通常达 500–800 MB）。
3. 审阅 `data/x_community_notes_digest.json` 的 Top 10，为每条写入 `cn:<note_id>` 原创中文导读至 `data/opc_signal_enrich_global.json`。
4. 若本地已有当日 `data/opc_signals_global.json` 则执行 Runbook A 第 5–6 步重渲染并推送；否则先跑第 2 步再发布。

### Runbook C：增删或替换追踪信源
1. 仅修改 `config/opc_watchlist.json`（切换 `enabled` 或增删条目），无需改动 Python 代码。
2. 新增 **GitHub 仓库**前必须实测：
   - 确认有持续活跃的 **非 PR** 开放 Issue（不要被 `pull_request` 数量误导）。
   - 无 `GITHUB_TOKEN` 时保持同时启用的 `github_issues` 不超过 **8 个**（规避 Search API 10 次/分钟匿名限额）。
3. 新增 **专家 Atom/RSS** 前必须实测：返回 HTTP 200、近期仍有更新（排除半年停更源）、XML 可被标准库正常解析。
4. 用临时采集验证连通率与条数，运行 `python3 scripts/verify_repo.py` 后提交（`feat: update watchlist sources`）。

### Runbook D：处理版权或下架请求（Notice & Takedown）
1. 核对请求涉及的具体日期页面（`docs/index.html`、`docs/archive/YYYY-MM-DD.html`）与目标条目 URL。
2. 从对应本地缓存（`data/opc_signals_global.json`、`data/x_community_notes_digest.json`、`data/opc_signal_enrich_global.json`、`data/opc_insights_global.json`）及受影响的已归档 HTML 中移除或更正该条目（**勿**在公开提交信息中泄露投诉人私人联系方式）。
3. 若为当日最新期，用 `--from-cache --publish-dir docs` 重渲染并运行 `python3 scripts/verify_repo.py`。
4. 推送更新（`chore: remove referenced item per takedown request`），并在验证线上页面刷新后回复请求方。

### 安全 Git 推送方式（跨机器通用）
- 克隆到本地开发机后优先使用 **SSH 密钥** 或系统凭据管理器；在无交互环境中推送时，将单仓最小权限 Fine-grained PAT（仅需 `Contents: Read and write`）保存在**仓库外**且权限为 `0600` 的文件中，通过临时 `GIT_ASKPASS` 脚本注入，**切勿**写入 `git remote set-url`、`.git/config` 或任何被跟踪文件：
  ```bash
  git config user.name "changxing.ai"
  git config user.email "canking666@gmail.com"
  GIT_TERMINAL_PROMPT=0 GIT_ASKPASS=/path/outside/repo/git_askpass.sh git push origin main
  ```

## 2. 关键决策记录与已验证踩坑（不要重走弯路）

| 主题 | 已验证事实 / 踩坑 | 当前约定 / 规避方式 |
| :--- | :--- | :--- |
| X 平台数据合规 | 非官方抓取接口（如 `syndication.twitter.com`）与私密接口存在合规/封禁风险；Nitter 主仓库已于 2026-10-09 归档，公共镜像不可靠 | 仅使用官方公开 Community Notes TSV 快照与官方免认证 oEmbed；必要时才把专家博客内嵌的公开 X URL 作为辅助引用 |
| X oEmbed URL 格式坑 | `publish.twitter.com/oembed` 查询 `https://x.com/i/web/status/<id>` 会返回 **HTTP 404** | `fetch_x_oembed()` 强制改写为 **`https://twitter.com/i/status/<id>`**（实测 HTTP 200） |
| Substack IPv6 异常 | 部分运行环境访问 Substack 等 RSS 时 IPv6 容易挂起或超时 | `opc_radar_demo.py` 启动时注入 `_ipv4_first_getaddrinfo` 优先 IPv4 |
| GitHub Issues 混入 PR | `/repos/{owner}/{repo}/issues` 接口默认同时返回 Pull Request，且匿名限额敏感 | 主路径使用 Search API `is:issue is:open -label:documentation -label:docs`，加线程锁限速，并在结果中再次过滤 `"pull_request" in it`、bot 账号及 docs/typo 标题 |
| Community Notes 重复计分与水军刷屏 | 早期英文 `phishing` 同时出现在西语正则导致双倍加分；Gift-card 类诈骗在大量不同推文上重复出现同一注释 | 分离西语正则、先做 HTML 反转义，并增加活动级（campaign-level）相似摘要折叠与 `similar_tweets_count` 计数 |
| `enrich_map` 键匹配（已于 v0.1.0 治理） | 早期仅按精确标题匹配，空格或标点变动易漏译 | 现由 `build_enrich_index()` / `lookup_enrich()` 优先按规范化 URL（支持 `https://` 与 `url:`）匹配，并兼容精确标题与 `clean_text()` 空白归一标题回退 |
| 子路径 GitHub Pages 防收录 | 当前部署在 `www.canking.win/news/` 子路径，爬虫默认只抓根域名的 `/robots.txt` | 每页 `<head>` 强制输出 `<meta name="robots" content="noindex, nofollow" />`；同时保留 `docs/robots.txt` 以备将来迁往独立子域名 |
| GitHub Pages 可见性与 HTTPS | GitHub 免费版仅 Public 仓支持 Pages；即便升级 Pro/Team 用 Private 仓，Pages 网页仍对全网公开。当前自定义域名 HTTPS 已可返回 200，但 `https_enforced` 默认关闭 | 默认采用 `--public-mode` 精简输出 + 零原始数据入库；如需强制 HTTPS 可在仓库 **Settings → Pages** 手动勾选；如需彻底私密访问，建议迁至 **Private GitHub 仓 + Cloudflare Pages + Cloudflare Access** |
| 权利文件被误判为开源 | 使用 MIT/Apache/CC 模板会授予他人商用或不可撤销的再分发权 | 根目录 `LICENSE` 使用分层 **All Rights Reserved** 声明，GitHub 识别为 `Other / NOASSERTION`，并显式排除第三方内容 |
| 时区口径统一 | 早期版本硬编码 `UTC+8`（北京时间），与维护者所在地不一致 | 统一为 `America/Phoenix` · **MST（`UTC-7`，无夏令时）**，通过 `OPC_TZ_OFFSET` / `OPC_TZ_LABEL` 配置；`x_community_notes_radar.py` 同时保留 `*_utc` 与 `*_local` 字段兼容 |

### 曾评估并淘汰的候选信源（避免重复加入）
- `polarsource/polar`：探测时开放条目全部为 PR（0 条非 PR Issue）。
- `paperless-ngx/paperless-ngx`：开放 Issue 极少（仅 7 条），日更信号密度不足。
- `calcom/cal.com`：Issue 已迁往 `calcom/cal.diy`（后者已作为禁用备用仓收录在 `config/opc_watchlist.json`）。
- `Bits about Money`：最近更新停留在 2026-05，频率过低。
- `Bootstrapped Founder`：最近更新停留在 2026-04，已停滞。
- `NHK Business (cat5.xml)`：数据源冻结于 2026-08-08，已替换为 `Japan Times`。

## 3. 优先级演进清单（Backlog）

后续用任何 AI Agent 继续优化该项目时，可直接按优先级认领：

- **P0 · 外贸/跨境与海运关税专项信源扩展（待实测后入库）**：评估并实测补充权威海运/货运指数 RSS、跨境电商/亚马逊卖家社区、海关/贸易救济官方公告 RSS（如 USITC / EU Trade / 商务部贸易救济）及中国制造业供应链观察源，补强中国 ↔ 海外双向交叉命中率。
- **P0 · `takedown_blocklist.json` 持久化过滤**：支持在 `config/` 维护待排除 URL/tweetId 哈希列表，采集与渲染阶段自动跳过，避免下架条目在后续缓存重渲染中复活。
- **P0 · GitHub Actions 纯校验 CI（只跑 lint，不跑采集）**：新增轻量 workflow，在 push/PR 时自动运行 `python3 scripts/verify_repo.py`，防止人工或 Agent 误提交原始 JSON、脚本标签或硬编码路径。
- ~~**P1 · `enrich_map` 支持规范化 URL 作为主键**~~（已于 `v0.1.0` 完成，见 `scripts/opc_radar/scoring.py`）。
- **P1 · 跨期增量标记（`NEW` / `CARRIED`）**：在本地 `data/seen_urls.json` 记录历史已报道 URL 哈希与首次出现日期，帮助读者一眼识别今日新冒头的痛点与连续多日升温的趋势。
- **P1 · `opc_insights_global.json` 结构校验**：在 `scripts/verify_repo.py` 增加可选 `--check-data data` 参数，校验必填字段齐全、无空 `title_zh`、且每条 `signals[].url` 都能在 `data/opc_signals_global.json` 或 `data/x_community_notes_digest.json` 中命中。
- **P1 · 2×2 矩阵自动避让布局**：为 `build_svg_matrix_chart()` 增加基于边界盒碰撞检测的标签位置微调，减少每次手动调 `label_dx`/`label_dy` 的成本。
- ~~**P2 · 模块化拆分 `opc_radar_demo.py`**~~（已于 `v0.1.0` 拆分为 `scripts/opc_radar/{config,scoring,fetchers,render,publish}.py`，同步 docstring 并保留向后兼容入口与 `--self-test`）。
- **P2 · HTTP 条件请求缓存**：为 RSS/Atom 抓取增加本地 `ETag` / `Last-Modified` 缓存，减少重复带宽消耗与被上游限流的概率。
- **P2 · 私密化迁移预案**：若未来希望报告完全不对公网可见（例如纳入付费研报或私有竞品追踪），可将仓库转为 Private，并接入 **Cloudflare Pages + Cloudflare Access**（Zero Trust 免费额度支持小团队身份鉴权）。
