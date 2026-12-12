# SCHEMAS.md — 数据契约与目录边界

本仓库严格区分 **入库文件（Tracked）** 与 **本地运行产物（Gitignored，存放于 `data/`）**。任何 `.json` 若不在白名单（`config/opc_watchlist.json`、`docs/archive/manifest.json`）内，均会被 `scripts/verify_repo.py` 拦截。

## 1. 文件归属总览

| 路径 | 是否入库 | 生成者 | 用途 |
| :--- | :--- | :--- | :--- |
| `config/opc_watchlist.json` | **入库** | 人工 / Agent | 维护 GitHub Issues 与专家 Atom/RSS 追踪名单 |
| `docs/archive/manifest.json` | **入库** | `opc_radar` | 归档索引纯元数据（严格字段白名单，零第三方内容） |
| `data/opc_signals_global.json` | 忽略 | `opc_radar` | 主线采集、打分与去重后的完整快照 |
| `data/opc_source_status.json` | 忽略 | `opc_radar` | 各信源本次返回条数映射 `{source_name: int}` |
| `data/opc_signal_enrich_global.json` | 忽略 | **AI Agent** | 非中文条目的原创中文导读、可选区域纠偏，及 `cn:<note_id>` 导读 |
| `data/opc_insights_global.json` | 忽略 | **AI Agent** | 信息差洞察、外贸传导逻辑链、商人决策/避坑速览与 Kill-Gate 列表 |
| `data/x_community_notes_digest.json` | 忽略 | `x_community_notes_radar.py` | 延迟 X 争议 Top N 结构化摘要 |
| `data/x_community_notes_digest.md` | 忽略 | `x_community_notes_radar.py` | 供人快速审阅的 Markdown 摘要 |

## 2. `config/opc_watchlist.json`（入库）

顶层字段：`version` (string)、`note` (string)、`github_issues` (array)、`expert_feeds` (array)、`trade_feeds` (array)。

- `trade_feeds[]` 包含 name、kind（rss 或 ocds）、url、industry、default_region、default_bucket、lang、limit、enabled。include 可选，按标题正则筛选。ocds 限 Contracts Finder 货物公告。

- `github_issues[]`：`name`, `repo` (`owner/name`), `vertical`, `default_region`, `default_bucket`, `limit` (int), `enabled` (bool), `why_track`。
- `expert_feeds[]`：`name`, `url` (`https://...`), `lens`, `default_region`, `default_bucket`, `lang` (`en`/`zh`/`ja`/`ko`), `limit` (int), `enabled` (bool), `why_track`。

## 3. `data/opc_signals_global.json`（本地忽略）

顶层字段：`version` (`"1.0"`)、`captured_at` (str，如 `"2026-12-11 08:23 MST（UTC-7 · 15:23 UTC）"`)、`folded_duplicates` (int)、`dedup_clusters` (`[{primary_title, primary_source, merged_count, related_sources}]`)、`items` (`SignalItem[]`)。

`SignalItem`：
`source`, `industry`, `region`, `region_bucket`, `lang`, `title`, `title_zh`, `url`, `published_at`, `raw_score` (int), `commercial_score` (int, 线索分), `matched_signals` (str[]), `opc_angle` (str), `merged_count` (int), `related_sources` (str[]), `referenced_x_urls` (str[])。

## 4. `data/opc_signal_enrich_global.json`（AI 编写 · 本地忽略）

由 `opc_radar/scoring.py` 中的 `build_enrich_index()` 与 `lookup_enrich()` 解析，推荐新条目优先使用规范化 URL 作键：

1. **主线条目键（优先级从高到低；同时命中时合并，高优先级覆盖低优先级）**：
   - 完整 URL（`https://...` / `http://...`）或显式 `url:<地址>` 前缀，按 `canonicalize_url()` 规范化匹配（自动剥离 scheme、`www.` 与 `TRACKING_PARAMS`）。
   - 原始 `item.title` 精确字符串（兼容旧缓存）。
   - 经 `clean_text()` 归一空白后的 `item.title` 字符串。
   - 可覆盖字段：`title_zh`（必填）、`region`、`region_bucket`、`industry`。意向和角度由打分器生成。
2. **X Community Notes 条目键**：优先匹配 `cn:<note_id>`（例如 `"cn:1234567890123456789"`），未命中时回退匹配规范化后的推文 URL；只需填写 `title_zh`。在 `public_mode=True` 下，渲染器直接将 `title_zh` 渲染为原帖链接文案，不输出长段第三方原文。

示例（合成占位数据）：

```json
{
  "https://example.com/issue/101": {
    "title_zh": "某开源财务工具在欧盟电子发票 XML 导出时缺少反向征税字段",
    "region": "欧盟 / 开源生态",
    "region_bucket": "欧洲 / 英国"
  },
  "cn:1234567890123456789": {
    "title_zh": "社区注释澄清某促销帖系第三方转售白牌商品，并非品牌官方直营"
  }
}
```

## 5. 每期审核与决策文件（全部留在 data/）

- `merchant_profile.json` 可选，格式为 `{"keywords":["现有工具名","主营品类"]}`，只改变本地审阅顺序。禁止写入客户隐私、密钥或订单明细。
- `review_queue.json` 由采集或 `--from-cache --prepare` 生成。阅读 leads 的 matches、new、intent 与 score，检查 open_reviews 和 prior_citations。后者统计历史入选引用条数，不代表收益。
- `decision_journal.json` 仅发布成功后更新。按 MST 日期保存来源引用数、规范化 URL 和稳定 ID 的状态、首见日、最近入选日、复查日、下一动作、停止条件。重发同一天覆盖当天记录。只对过去日期计算增量。新机器在标准目录布局下会从比本地记录更新的上一期归档标题锚点恢复未结 ID 与标题，标记待复查。无法从公开页面恢复私有结果、历史引用统计或完整首次发现日期，需保留原本地台账。
- `opc_insights_global.json` 由编辑撰写。旧的矩阵坐标、回本时间和主观潜力分已退出发布流程。以下为结构示意，示例链接与说明需替换为本期真实内容。

```json
{
  "snapshot_id": "取自最新 review_queue.json，绑定采集快照、来源计数和完整 X 摘要",
  "headline": "用一句话说清本期决策与最重要的限制条件",
  "merchant_brief": {
    "do_watch": ["优先行动与通过线"], "save": ["核对现有支出和更换成本"],
    "dont_buy": ["暂缓事项与理由"], "protect": ["风险范围与核验动作"],
    "urls": ["https://example.org/notice"]
  },
  "opportunities": [{
    "id": "stable-lead-id", "title": "买家和具体交易",
    "buyer": "区分最终用户、经销商和签约方", "budget": "预算来源，金额待查证",
    "alternative": "现有供方或免费方案", "effort": "查资料",
    "stop_if": "拿不到认证文件即停止", "change": "首次发现或相比上期有何变化",
    "signals": [{"url":"https://example.org/notice","side":"overseas"}],
    "gap_type": "one_sided_pending", "info_gap": "缺中国侧同规格报价",
    "trade_mechanism": "谁向谁交付什么，何时收款，为什么有替换空间",
    "evidence_chain": [
      {"step":"事实","status":"verified","claim":"买方发布公告","source_or_check":"原公告品类与交期","urls":["https://example.org/notice"]},
      {"step":"摩擦","status":"unverified","claim":"原供应交期不足，待查证","source_or_check":"核对采购方交期和现货承诺"},
      {"step":"差异","status":"unverified","claim":"价差待查证","source_or_check":"比较同规格含运到岸价"},
      {"step":"付费","status":"unverified","claim":"采购预算待查证","source_or_check":"查标书付款节点"},
      {"step":"交付","status":"unverified","claim":"交付能力待查证","source_or_check":"核验认证和保修主体"},
      {"step":"结果","status":"unverified","claim":"净收益待查证","source_or_check":"核对结算与退换费用"}
    ],
    "merchant_verdict": {
      "stance":"先核验再掏钱","verify_before_spend":["核对响应条件","核对保修责任"],
      "dont_spend_on":["不锁库存"],"cashflow_risks":["验收后回款"]
    }
  }],
  "rejected": [{"topic":"淘汰方向","region":"市场","reason":"断环原因","urls":["https://example.org/notice"]}],
  "reviews": []
}
```

- 所有列表字段必填。opportunities、rejected、reviews 可以为空。简报四组各至少一条，缺证据时明确说明不采取行动，禁止凑数。简报、否决与已证实环节都需引用本期主线或 X 前十条原始 URL。标题与来源由快照回填。
- id 使用 2–64 位小写字母、数字和中划线，首位不能为中划线。effort 取 查资料、访谈、样单、实测。stance 取 仅作观察、先核验再掏钱、小额试单、可立刻推进、直接 Pass。verify_before_spend 至少两项。
- signals 每条标明 china 或 overseas。两侧必须标 bidirectional 且来源独立，单侧标 one_sided_pending。六环顺序固定。每条信号至少被一个 verified 环节引用。unverified 只写核验动作，不能填 urls。
- L1 单侧，L2 双侧，L3 另需已证实摩擦与双方差异，L4 再需付费和交付，L5 再需实际结果。试单至少 L3，推进至少 L4。程序只核对结构、引用与状态，事实和交易可行性由编辑对照原文审查。
- 到期 ID 继续入选则更新 change。未继续入选时写入 reviews，例如 `{"id":"stable-lead-id","state":"待核验","change":"本期未出现新报价，原判断不变"}`。待核验次日重审。终态为证伪、过期、官方解决、放弃、已成交、已节省，必须附本期 urls。后两项另填私有 outcome_basis，不能推算或公开私人流水。没有可引用的公开证据时保持待核验。change 会公开，严禁写入隐私。

## 6. `data/x_community_notes_digest.json`（本地忽略）

- **顶层字段**：`generated_at_utc`, `generated_at_local`, `snapshot_date`, `shards_scanned`, `total_rows_scanned`, `window_hours`, `min_ts_utc`, `max_ts_utc`, `min_ts_local`, `max_ts_local`, `window_rows`, `matched_rows`, `unique_tweets`, `status_joined`, `status_breakdown`, `items`。
- **`items[]`（15 字段）**：`note_id`, `tweet_id`, `tweet_url`, `created_at_utc`, `classification`, `is_media_note`, `base_score`, `matched_topics`, `note_summary`, `evidence_urls`, `current_status`, `notes_on_tweet`, `opc_score`, `similar_tweets_count`, `oembed`。
- **`oembed`（可选，4 字段）**：`author_name`, `author_url`, `canonical_url`, `embed_text_preview`。

## 7. `docs/archive/manifest.json`（入库 · 严格白名单）

数组按 `date` 倒序排列。每条记录**仅允许**包含以下 9 个自产期次元数据字段，禁止写入任何第三方标题、摘要或 URL：

`date`, `file`, `captured_at`, `headline`, `total_signals`, `ok_sources`, `total_sources`, `non_us_pct`, `x_cn_unique`。
