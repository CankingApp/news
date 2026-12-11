# SCHEMAS.md — 数据契约与目录边界

本仓库严格区分 **入库文件（Tracked）** 与 **本地运行产物（Gitignored，存放于 `data/`）**。任何 `.json` 若不在白名单（`config/opc_watchlist.json`、`docs/archive/manifest.json`）内，均会被 `scripts/verify_repo.py` 拦截。

## 1. 文件归属总览

| 路径 | 是否入库 | 生成者 | 用途 |
| :--- | :--- | :--- | :--- |
| `config/opc_watchlist.json` | **入库** | 人工 / Agent | 维护 GitHub Issues 与专家 Atom/RSS 追踪名单 |
| `docs/archive/manifest.json` | **入库** | `opc_radar_demo.py` | 归档索引纯元数据（严格字段白名单，零第三方内容） |
| `data/opc_signals_global.json` | 忽略 | `opc_radar_demo.py` | 主线采集、打分与去重后的完整快照 |
| `data/opc_source_status.json` | 忽略 | `opc_radar_demo.py` | 各信源本次返回条数映射 `{source_name: int}` |
| `data/opc_signal_enrich_global.json` | 忽略 | **AI Agent** | 非中文条目的原创中文导读、可选区域纠偏，及 `cn:<note_id>` 导读 |
| `data/opc_insights_global.json` | 忽略 | **AI Agent** | 头条标题、2×2 矩阵标题、跨区域 OPC 商机拆解与 Kill-Gate 列表 |
| `data/x_community_notes_digest.json` | 忽略 | `x_community_notes_radar.py` | 延迟 X 争议 Top N 结构化摘要 |
| `data/x_community_notes_digest.md` | 忽略 | `x_community_notes_radar.py` | 供人快速审阅的 Markdown 摘要 |

## 2. `config/opc_watchlist.json`（入库）

顶层字段：`version` (string)、`note` (string)、`github_issues` (array)、`expert_feeds` (array)。

- `github_issues[]` 字段：`name`, `repo` (`owner/name`), `vertical`, `default_region`, `default_bucket`, `limit` (int), `enabled` (bool), `why_track`。
- `expert_feeds[]` 字段：`name`, `url` (`https://...`), `lens`, `default_region`, `default_bucket`, `lang` (`en`/`zh`/`ja`/`ko`), `limit` (int), `enabled` (bool), `why_track`。

## 3. `data/opc_signals_global.json`（本地忽略）

顶层字段：`version` (`"0.6"`)、`captured_at` (str，如 `"2026-12-11 08:23 MST（UTC-7 · 15:23 UTC）"`)、`folded_duplicates` (int)、`dedup_clusters` (`[{primary_title, primary_source, merged_count, related_sources}]`)、`items` (`SignalItem[]`)。

`SignalItem` 共 16 个字段：
`source`, `industry`, `region`, `region_bucket`, `lang`, `title`, `title_zh`, `url`, `published_at`, `raw_score` (int), `commercial_score` (int, 12–100), `matched_signals` (str[]), `opc_angle` (str), `merged_count` (int), `related_sources` (str[]), `referenced_x_urls` (str[])。

## 4. `data/opc_signal_enrich_global.json`（AI 编写 · 本地忽略）

以 JSON 对象存储，包含两类键：
1. **主线条目键**：**必须精确等于经过 `clean_text()` 清洗后的原始 `item.title` 字符串**（区分大小写与空格，不以 URL 作键）。可覆盖字段：`title_zh`（必填）、`region`、`region_bucket`、`industry`、`opc_angle`。
2. **X Community Notes 条目键**：格式为 `cn:<note_id>`（例如 `"cn:1234567890123456789"`），只需填写 `title_zh`。在 `public_mode=True` 下，渲染器会直接把 `title_zh` 作为指向原帖的链接文案，而**不**输出长段第三方英文注释原文。

示例（合成占位数据）：

```json
{
  "Example tool silently drops config after macOS reboot": {
    "title_zh": "某开源工具在 macOS 重启后会静默丢弃配置文件",
    "region": "全球 / 开源生态",
    "region_bucket": "其他地区 / 跨国"
  },
  "cn:1234567890123456789": {
    "title_zh": "社区注释澄清某 AI 订阅测试页存在低价首单后高额自动续费提示不足问题"
  }
}
```

## 5. `data/opc_insights_global.json`（AI 编写 · 本地忽略）

顶层 4 个字段：`headline` (str)、`matrix_title` (str)、`opportunities` (array，建议 4–6 项)、`rejected` (array，建议 3–5 项)。

`opportunities[]` 字段契约（共 26 个字段）：

- **标识与标题**：`id` (str，如 `"opp-1"`)、`short_label` (str，表内短名)、`plot_label` (str，矩阵图短标签，尽量控制在 6–12 字)、`title` (str，深度拆解主标题)、`target_region` (str)、`priority` (str，如 `"P0 · 最直白刚需"` / `"P1 · 趋势共振"` / `"P2 · 欧元稳健复购"`)。
- **证据引用**：`signals` (`[{title, url, region}]`，**必须全部来自本期真实快照**，建议每项 2–4 条)。
- **2×2 SVG 矩阵定位**：`difficulty_x` (float, `1.0–10.0`，越低越易 1 人完成)、`margin_speed_y` (float, `1.0–10.0`，越高变现越快/毛利越高)、`label_dx` (int，像素横向偏移)、`label_dy` (int，像素纵向偏移)、`label_anchor` (`"start"` 或 `"end"`)、`color_token` (`"var(--accent)"` 钴蓝 或 `"var(--accent-2)"` 青绿)。
- **三维 5 分制难度与财务估算**：`tech_num` (str，如 `"2.5/5"`)、`gtm_num` (str)、`comp_num` (str)、`startup_range` (str)、`monthly_range` (str)、`time_to_mvp` (str)、`payback_short` (str)、`payback_est` (str)、`cost_breakdown` (str[]，3–5 条明细)。所有费用与周期必须保持保守且作为独立开发常规估算表述。
- **商业论证**：`business_logic` (str)、`mvp_and_gtm` (str)、`ksf` (str[]，成功关键因素，3 条)、`failure_modes` (str[]，主要失败模式与避坑，3 条)。

`rejected[]` 字段契约：`topic` (str)、`region` (str)、`reason` (str)。

示例（合成占位数据）：

```json
{
  "headline": "37 路全球多语种雷达示例：提炼 1 个跨区域 OPC 方向",
  "matrix_title": "轻量化运维守护插件落入 OPC 黄金切入区",
  "opportunities": [
    {
      "id": "opp-1",
      "short_label": "配置守护插件",
      "plot_label": "配置守护插件",
      "title": "面向本地 AI 工具的重启前配置校验与一键回滚小工具",
      "target_region": "北美 / 日本 / 华语区",
      "priority": "P0 · 最直白刚需",
      "signals": [
        { "title": "Example Issue #101", "url": "https://example.com/issue/101", "region": "全球" }
      ],
      "difficulty_x": 3.0,
      "margin_speed_y": 7.8,
      "label_dx": -12,
      "label_dy": 4,
      "label_anchor": "end",
      "color_token": "var(--accent)",
      "tech_num": "2.5/5",
      "gtm_num": "2.5/5",
      "comp_num": "1.5/5",
      "startup_range": "$100–$300",
      "monthly_range": "$10–$30",
      "time_to_mvp": "2 周",
      "payback_short": "2–3 个月",
      "payback_est": "按买断 $19 估算，售出 20 份覆盖初期工具成本",
      "cost_breakdown": ["域名与代码签名约 $120/年", "静态落地页托管 $0", "支付抽成按实际成交计"],
      "business_logic": "直接消除高频重启导致的配置丢失与静默故障，付费理由清晰。",
      "mvp_and_gtm": "先做单平台 CLI + 菜单栏托盘版，在相关社区痛点帖下提供免费只读诊断脚本引流。",
      "ksf": ["零配置自动备份", "清晰差异对比", "支持一键还原"],
      "failure_modes": ["上游官方迅速内置修复", "过度扩展成重型备份平台", "忽略本地隐私说明"]
    }
  ],
  "rejected": [
    {
      "topic": "重资产自研基础大模型",
      "region": "全球",
      "reason": "算力与资金门槛远超一人公司边界，直接触发 Kill-Gate。"
    }
  ]
}
```

## 6. `data/x_community_notes_digest.json`（本地忽略）

- **顶层字段**：`generated_at_utc`, `generated_at_local`, `snapshot_date`, `shards_scanned`, `total_rows_scanned`, `window_hours`, `min_ts_utc`, `max_ts_utc`, `min_ts_local`, `max_ts_local`, `window_rows`, `matched_rows`, `unique_tweets`, `status_joined`, `status_breakdown`, `items`。
- **`items[]`（15 字段）**：`note_id`, `tweet_id`, `tweet_url`, `created_at_utc`, `classification`, `is_media_note`, `base_score`, `matched_topics`, `note_summary`, `evidence_urls`, `current_status`, `notes_on_tweet`, `opc_score`, `similar_tweets_count`, `oembed`。
- **`oembed`（可选，4 字段）**：`author_name`, `author_url`, `canonical_url`, `embed_text_preview`。

## 7. `docs/archive/manifest.json`（入库 · 严格白名单）

数组按 `date` 倒序排列。每条记录**仅允许**包含以下 9 个自产期次元数据字段，禁止写入任何第三方标题、摘要或 URL：

`date`, `file`, `captured_at`, `headline`, `total_signals`, `ok_sources`, `total_sources`, `non_us_pct`, `x_cn_unique`。
