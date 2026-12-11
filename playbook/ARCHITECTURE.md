# ARCHITECTURE.md — 系统架构与能力盘点

本文档对应仓库当前状态（主线脚本 `v0.6`、延迟 X 脚本 `v1.0`），面向后续接手维护或重构的 AI Agent 与开发者。

## 1. 端到端数据流

```text
[config/opc_watchlist.json]          [官方 ton.twimg.com 累计 TSV ZIP]
  (9 路专家 + 8 路 GitHub)              (500 MB+ 分片, ~T+48h 延迟)
            │                                       │
            ▼                                       ▼
┌───────────────────────────┐       ┌──────────────────────────────────┐
│ Pipeline A (每日轻跑, 秒级) │       │ Pipeline B (每 3 天离线流式扫描)  │
│ scripts/opc_radar_demo.py │       │ scripts/x_community_notes_radar  │
│  + 20 路内置多语种基础信源  │       │  + noteStatusHistory 状态关联     │
│  → 10 线程并发抓取         │       │  + publish.twitter.com/oembed    │
│  → 四语种启发式打分         │       │  → 自动删除临时 zip 压缩包        │
│  → 两级跨媒体事件去重       │       └───────────────┬──────────────────┘
└─────────────┬─────────────┘                       │
              ▼                                     ▼
  data/opc_signals_global.json        data/x_community_notes_digest.json
  data/opc_source_status.json         data/x_community_notes_digest.md
              │                                     │
              └──────────────┬──────────────────────┘
                             ▼
            ┌────────────────────────────────┐
            │    AI Synthesis Layer (人工/Agent) │
            │  1. data/opc_signal_enrich_global.json │
            │     (非中文导读 + cn:<note_id>)         │
            │  2. data/opc_insights_global.json       │
            │     (跨区域商机拆解 + Kill-Gate)        │
            └────────────────┬───────────────┘
                             ▼
      opc_radar_demo.py --from-cache --publish-dir docs
      (强制 public_mode=True, 零 JS, noindex, 页脚免责)
                             ▼
     docs/index.html + docs/archive/YYYY-MM-DD.html
     docs/archive/index.html + docs/archive/manifest.json
                             ▼
             python3 scripts/verify_repo.py
                             ▼
         git push origin main → GitHub Pages (/docs)
```

**为什么要解耦两条采集管线？** Pipeline A 仅请求轻量 RSS/Atom/JSON API，数秒内完成；Pipeline B 需下载并流式扫描数百 MB 级累计 TSV 压缩包（且上游本身有约 48 小时滞后）。解耦后，每日主线日报不会因为上游大包下载或波动而卡死。

## 2. 活跃信源盘点（共 37 路）

`load_sources()` 会保留内置 `SOURCE_CONFIG` 中的 **20 路基础区域/社区信源**，并动态替换为 `config/opc_watchlist.json` 中 `enabled: true` 的专家订阅与 GitHub 仓库。

- **按抓取通道 (`kind`)**：`rss` 22 路 · `github_issues` 8 路 · `reddit_arctic` 3 路 · `v2ex` 2 路 · `hn` 2 路。
- **按默认区域桶 (`default_bucket`)**：`美国 / 北美` 12 · `欧洲 / 英国` 10 · `中国 / 华语区` 6 · `其他地区 / 跨国` 4 · `日本` 3 · `韩国` 2。
- **按报告渲染行业桶（`industry_order` 固定展示顺序）**：
  1. `社区直白痛点（Reddit / V2EX / HN）`（6 路）：V2EX 奇思妙想、V2EX 热门、Reddit r/SaaS、Reddit r/smallbusiness、Reddit r/Entrepreneur、Ask HN
  2. `开源生态真实 Issues（GitHub）`（8 路启用 + 4 路备用）
  3. `专家博客与 X 二手精选`（9 路启用）
  4. `科技与开发者 / SaaS`（6 路）：少数派、Tech.eu、Hatena IT、Zenn (JP)、GeekNews (KR)、Hacker News
  5. `全球商业与金融`（6 路）：36氪、DW 商业、BBC Business、Japan Times、Korea Herald、Google News Business
  6. `宏观政策与监管`（1 路）：BBC Europe
  7. `医疗健康与监管`（1 路）：Google News Health

### 动态名单（`config/opc_watchlist.json` v0.6）

- **启用中的 GitHub Issues（8）**：`n8n-io/n8n`、`langgenius/dify`、`ollama/ollama`、`anthropics/claude-code`、`open-webui/open-webui`、`twentyhq/twenty`、`documenso/documenso`、`invoiceninja/invoiceninja`。
  - *限额提示*：未设置 `GITHUB_TOKEN` 时，GitHub Search API 匿名限额为 **10 次/分钟**，建议保持同时启用数 `<= 8`；配置 `GITHUB_TOKEN` 后可放开备用仓。
- **禁用中的备用 GitHub Issues（4）**：`calcom/cal.diy`、`unclecode/crawl4ai`、`modelcontextprotocol/servers`、`supabase/supabase`。
- **启用中的专家原生 Atom/RSS（9）**：Simon Willison、Latent Space、Techmeme、Interconnects、Pragmatic Engineer、Lenny's Newsletter、Stratechery、Krebs on Security、阮一峰周刊。

## 3. 核心脚本与函数地图

### `scripts/opc_radar/` + `scripts/opc_radar_demo.py`（纯标准库模块化结构）

`scripts/opc_radar_demo.py` 为向后兼容的薄 CLI 入口（同时 re-export 全部公开符号并提供 `--self-test`），核心逻辑拆分在 `scripts/opc_radar/` 内：

| 模块 | 关键符号 | 说明 |
| :--- | :--- | :--- |
| `opc_radar/config.py` | `USER_AGENT`, `TRACKING_PARAMS`, `SignalItem`, `PAIN_AND_BIZ_RULES`, `REGION_RULES`, `SOURCE_CONFIG`, `load_sources` | 常量、数据模型、打分/区域规则与 watchlist 加载（`--watchlist` → `<out_dir>/opc_watchlist.json` → `<out_dir>/config/opc_watchlist.json` → `<repo>/config/opc_watchlist.json` → `SOURCE_CONFIG`） |
| `opc_radar/scoring.py` | `strip_tag`, `clean_text`, `canonicalize_url`, `title_tokens`, `is_same_event`, `detect_region`, `score_for_opc`, `build_enrich_index`, `lookup_enrich`, `enrich_and_score` | 文本清洗、URL 规范化、**URL 优先（含标题与清洗后标题回退）**的导读索引查找、商业打分与两级跨媒体去重 |
| `opc_radar/fetchers.py` | `install_ipv4_first`, `http_get`, `fetch_rss_any`, `fetch_github_issues`, `fetch_v2ex`, `fetch_hn`, `fetch_reddit_arctic`, `dispatch_source` | 单次安装 IPv4 优先 socket 兼容（修复 Substack IPv6 超时）；并发抓取与降级；`fetch_rss_any` 自动用 `X_STATUS_RE` 提取内嵌公开 X URL |
| `opc_radar/render.py` | `build_svg_bar_chart`, `build_svg_matrix_chart`, `render_x_notes_section`, `render_merchant_brief`, `render_logic_chain_block`, `render_html_report` | 生成 3 张内联 SVG、7 类数据账本、延迟 X 争议条带（支持 `public_mode` 与 `lookup_enrich`）、可选商人观察/避坑速览、可选中外信息差与 `已证实`/`待验证` 逻辑链面板、1 张对比表与深度拆解 |
| `opc_radar/publish.py` | `extract_edition_date`, `render_archive_index`, `publish_static_site` | 输出 `index.html`、`archive/YYYY-MM-DD.html`、`archive/index.html`、`archive/manifest.json`、`.nojekyll`、`robots.txt` |
| `scripts/opc_radar_demo.py` | `run_self_test`, `main` | 保持既有 CLI 命令行与模块导入兼容，内置离线单元测试 |

### `scripts/x_community_notes_radar.py`（651 行，纯标准库）

| 职责分组 | 关键符号 | 说明 |
| :--- | :--- | :--- |
| 快照发现与下载 | `head_exists`, `resolve_snapshot_date`, `discover_shards`, `download_file` | 自动向前回溯探测 `BASE_URL/YYYY/MM/DD` 的 `notes` 与 `noteStatusHistory` 分片，按 `1 MiB` 分块流式落盘 |
| 流式扫描与聚合 | `iter_tsv_rows_from_zip`, `iter_tsv_rows_from_file`, `scan_notes_sources` | `csv.field_size_limit` 放宽至 1,000 万字符；HTML 反转义；按时间窗口过滤、多语种打分、政治/体育噪音惩罚、按 `tweetId` 聚合与同类诈骗/活动级摘要去重 |
| 状态与元数据补全 | `join_status_history`, `fetch_x_oembed` | 关联评分状态（剔除 `CURRENTLY_RATED_NOT_HELPFUL`）；对 Top N 调官方免认证 oEmbed，将 URL 规范为 `https://twitter.com/i/status/<id>` |
| 产物与自测 | `score_note_summary`, `render_markdown`, `run_self_test`, `main` | 输出 JSON（含 `*_utc` 与 `*_local` 字段）和 Markdown 摘要；默认在 `finally` 中自动删除下载的 zip；支持离线 `--self-test` |

## 4. 关键算法与过滤阈值

### 主线商业分 (`score_for_opc` + `enrich_and_score`)
- 基础分 **`12`**，叠加命中的 `PAIN_AND_BIZ_RULES` 正则权重（含直白付费痛点、安全/故障、政策关税合规、竞品平替、开源部署断点、AI/自动化、**中/英/日/韩跨境外贸/清关/海运/供应链/OEM-ODM 信息差**），封顶 **`100`**；`>= 25` 视为高潜商业信号。
- GitHub Issues 额外加权：在抓取排序阶段，命中 `(bug|feature|enhancement|docker|auth|perf|mac)` 标签 `+6`，互动加权 `min(20, comments * 2 + reactions)`；在 `enrich_and_score` 阶段，`raw_score >= 10` 时再 `+8`（封顶 100）。
- GitHub Issues 噪音过滤：使用 Search API 查询 `is:issue is:open -label:documentation -label:docs`（带全局锁 `_GH_SEARCH_LOCK` 限速：无 Token `0.75s`/次，有 Token `0.25s`/次；失败降级至 `/repos/{repo}/issues`），跳过含 `pull_request` 字段、作者以 `[bot]` 结尾、标题长度 `< 12`，或标题匹配 `^(?:\[?docs\]?|doc)[:\(\s/-]|\btypo\b|broken link|readme` 的条目。

### 两级跨媒体事件去重 (`enrich_and_score` + `is_same_event`)
先按 `(commercial_score, raw_score, len(referenced_x_urls))` 降序排列以保留信息密度最高的主标题，随后依次判定：
1. **规范化 URL 精确命中**（`canonicalize_url` 剥离 scheme、`www.` 与追踪参数）。
2. **去媒体后缀、去标点小写后前 48 字符精确命中**。
3. **跨源事件相似度聚类**（同一 GitHub 仓库内不做模糊折叠，避免误并不同 Issue）：
   - Latin 词元（长度 `>= 3`、非停用词、非纯数字）：交集 `>= 3` 且 `(Jaccard >= 0.45 或 smaller >= 4 且 overlap >= 0.72)`。
   - CJK 二元组：交集 `>= 5` 且 `(Jaccard >= 0.45 或 smaller >= 6 且 overlap >= 0.70)`。

### X Community Notes 规则 (`BIZ_NOTE_RULES` / `NOISE_PENALTY_RE`)
- 9 组正向商业主题规则，覆盖 **EN / JA / ZH / ES**：定价/订阅陷阱（+26）、虚假宣传/贴牌欺诈（+24）、故障/泄露/合规处罚（+22）、日语消费安全（+22）、中文消费安全（+22）、AI/软件夸大或开源许可争议（+20）、西语消费欺诈（+20）、具体工具/硬件/金融痛点（+12）、主流商业平台生态（+10）。
- 西语规则与英语规则分离（避免英文 `phishing` 重复计分）；纯政治、地缘冲突、体育与娱乐八卦通过 `NOISE_PENALTY_RE` 压制。

## 5. 环境变量与 CLI 参数

| 环境变量 | 默认值 | 适用脚本 | 说明 |
| :--- | :--- | :--- | :--- |
| `OPC_OUT_DIR` | `.` | 两者 | 本地快照读写目录（**强烈建议设为 `data`**） |
| `OPC_TZ_OFFSET` | `-7` | 两者 | 相对 UTC 的小时偏移（MST = `-7`） |
| `OPC_TZ_LABEL` | `MST` | 两者 | 报告与 JSON 中展示的本地时区标签 |
| `GITHUB_TOKEN` | 空 | `opc_radar_demo.py` | 可选；仅用于提升公开 GitHub Search API 限额与将请求间隔从 `0.75s` 缩至 `0.25s` |

- **`opc_radar_demo.py` 参数**：`--from-cache`、`--watchlist PATH`、`--public-mode`、`--publish-dir DIR`（自动强制 `public_mode=True`）、`--edition-date YYYY-MM-DD`、`--self-test`。
- **`x_community_notes_radar.py` 参数**：`--date YYYY-MM-DD`、`--hours 72`、`--min-score 26`、`--top 20`、`--max-shards 10`、`--join-status`、`--oembed-top 0`、`--out-dir DIR`、`--cache-dir /tmp/x_cn_cache`、`--keep-zip`、`--local-zip ...`、`--local-tsv ...`、`--status-zip ...`、`--self-test`。
