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

顶层字段：`version` (string)、`note` (string)、`github_issues` (array)、`expert_feeds` (array)。

- `github_issues[]`：`name`, `repo` (`owner/name`), `vertical`, `default_region`, `default_bucket`, `limit` (int), `enabled` (bool), `why_track`。
- `expert_feeds[]`：`name`, `url` (`https://...`), `lens`, `default_region`, `default_bucket`, `lang` (`en`/`zh`/`ja`/`ko`), `limit` (int), `enabled` (bool), `why_track`。

## 3. `data/opc_signals_global.json`（本地忽略）

顶层字段：`version` (`"0.6"`)、`captured_at` (str，如 `"2026-12-11 08:23 MST（UTC-7 · 15:23 UTC）"`)、`folded_duplicates` (int)、`dedup_clusters` (`[{primary_title, primary_source, merged_count, related_sources}]`)、`items` (`SignalItem[]`)。

`SignalItem`（16 字段）：
`source`, `industry`, `region`, `region_bucket`, `lang`, `title`, `title_zh`, `url`, `published_at`, `raw_score` (int), `commercial_score` (int, 12–100), `matched_signals` (str[]), `opc_angle` (str), `merged_count` (int), `related_sources` (str[]), `referenced_x_urls` (str[])。

## 4. `data/opc_signal_enrich_global.json`（AI 编写 · 本地忽略）

由 `opc_radar/scoring.py` 中的 `build_enrich_index()` 与 `lookup_enrich()` 解析，推荐新条目优先使用规范化 URL 作键：

1. **主线条目键（优先级从高到低；同时命中时合并，高优先级覆盖低优先级）**：
   - 完整 URL（`https://...` / `http://...`）或显式 `url:<地址>` 前缀，按 `canonicalize_url()` 规范化匹配（自动剥离 scheme、`www.` 与 `TRACKING_PARAMS`）。
   - 原始 `item.title` 精确字符串（兼容旧缓存）。
   - 经 `clean_text()` 归一空白后的 `item.title` 字符串。
   - 可覆盖字段：`title_zh`（必填）、`region`、`region_bucket`、`industry`、`opc_angle`。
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

## 5. `data/opc_insights_global.json`（AI 编写 · 本地忽略）

顶层字段：
- `headline` (str，必填)
- `matrix_title` (str，必填)
- `merchant_brief` (object，**推荐** · 渲染器向后兼容，可省)：跨条目的**商人行动与消费避坑速览**
  - `do_watch` (str[])：本期最值得中国 ↔ 海外商人顺手跟进/询价/核验的 2–4 个动作
  - `dont_buy` (str[])：本期提醒自己**先别花钱买/别囤货/别续费**的 2–4 个消费避坑项
- `opportunities` (array，必填，建议 4–6 项)
- `rejected` (array，必填，建议 3–5 项)

### `opportunities[]` 字段契约

**基础必填字段（向后兼容 v0.6 渲染器）**：
- **标识与标题**：`id`, `short_label`, `plot_label`（6–12 字）, `title`, `target_region`, `priority`。
- **证据引用**：`signals` (`[{title, url, region}]`，**必须全部来自本期真实快照**)。
- **2×2 SVG 矩阵定位**：`difficulty_x` (`1.0–10.0`), `margin_speed_y` (`1.0–10.0`), `label_dx` (int), `label_dy` (int), `label_anchor` (`"start"` | `"end"`), `color_token` (`"var(--accent)"` | `"var(--accent-2)"`)。
- **表格与参考边界字段**：`tech_num`, `gtm_num`, `comp_num`（如 `"2.5/5"`）, `startup_range`, `monthly_range`, `time_to_mvp`, `payback_short`, `payback_est`, `cost_breakdown` (str[])。**无实测依据的费用或回本禁止伪装为事实，统一写 `"待查证"` 或明注 `"仅成本边界参考"`。**
- **叙事与正反清单**：`business_logic`, `mvp_and_gtm`, `ksf` (str[]), `failure_modes` (str[])。

**强烈推荐的逻辑链与外贸商人字段（`render_logic_chain_block()` 自动渲染）**：
- `gap_type` (str)：`"bidirectional"`（**双向信息差 · 已交叉**，两侧均有本期公开信号）或 `"one_sided_pending"`（**单侧线索 · 待补对侧验证**，绝不硬凑）。
- `info_gap` (str)：精确描述中国侧与海外侧的信息/价格/供给/合规落差；若为单侧线索，明写缺失哪一侧证据。
- `trade_mechanism` (str)：外贸/跨境传导路径、交易模式（B2B 询盘/改款/海外仓/合规服务/跨境工具）、付费买家与预算来源。
- `evidence_chain` (array)：逐环因果数组，每项含：
  - `step` (str)：环节名（如 `"1. 一手事实"` / `"2. 直接摩擦"` / `"3. 信息差"` / `"4. 交易变现"`）
  - `status` (str)：`"verified"`（渲染为 `已证实`）或 `"unverified"`（渲染为 `待验证`）
  - `claim` (str)：该环节单一、可证伪的判断（**不混杂拍脑袋数字**）
  - `source_or_check` (str)：`verified` 写对应信号来源/编号；`unverified` 写具体核验动作
- `merchant_verdict` (object)：站在自己掏钱的商人立场输出：
  - `stance` (str)：`"可立刻推进"` | `"小额试单"` | `"先核验再掏钱"` | `"仅作观察"` | `"直接 Pass"`
  - `verify_before_spend` (str[])：掏钱前先做的 2–3 个最小成本验证动作与止损线
  - `dont_spend_on` (str[])：现阶段明确别买/别囤/别重投入开发的项
  - `cashflow_risks` (str[])：压款、MOQ、清关、退货/拒付、汇率、平台/上游替代等硬账本风险

`rejected[]` 字段：`topic` (str)、`region` (str)、`reason` (str)。

示例（合成占位数据）：

```json
{
  "headline": "示例：37 路全球多语种雷达与中外信息差洞察",
  "matrix_title": "有明确合规/故障触发点的轻资产方向优先进入核验区",
  "merchant_brief": {
    "do_watch": ["向 2 家服务欧盟客户的合作外贸会计核实电子发票 XML 校验痛点是否普遍。"],
    "dont_buy": ["在未核对上游官方路线图前，勿为单一格式的年付转换工具提前锁单。"]
  },
  "opportunities": [
    {
      "id": "opp-1",
      "short_label": "欧标发票预检",
      "plot_label": "欧标发票预检",
      "title": "面向对欧 B2B 出口商的电子发票 XML 字段预检与退票防错工具",
      "target_region": "中国对欧出口商 / 德国与欧盟买家",
      "priority": "P1 · 合规触发",
      "gap_type": "one_sided_pending",
      "info_gap": "海外开源财务仓库已出现欧盟电子发票字段报错的一手 Issue（海外侧已有事实）；中国中小出口商现有 ERP/开票软件是否普遍存在同类导出退票尚未核实（缺中国侧证据，需补查）。",
      "trade_mechanism": "中国 B2B 出口商向欧盟企业买家结算时，若发票 XML 不合规会被拒收或拖延回款；可切入低客单预检工具或外贸代理记账配套校验服务，买家为财务/单证负责人。",
      "evidence_chain": [
        { "step": "1. 一手事实", "status": "verified", "claim": "海外某开源开票工具公开 Issue 报告反向征税 XML 校验失败。", "source_or_check": "Example Issue #101（本期快照）" },
        { "step": "2. 摩擦成本", "status": "unverified", "claim": "同类字段错误是否导致中国对欧中小外贸商普遍延迟回款。", "source_or_check": "访谈 5 位对德/法 B2B 外贸单证或货代财务" },
        { "step": "3. 供给缺口", "status": "unverified", "claim": "现有国内主流外贸 ERP 与免费官方校验器是否已覆盖该场景。", "source_or_check": "实测 3 款主流工具导出样本并通过德国官方校验器" },
        { "step": "4. 付费意愿", "status": "unverified", "claim": "目标客户愿为单次校验或包月插件支付的真实价格区间。", "source_or_check": "用静态页 + 人工代检报价测试 10 个真实询盘" }
      ],
      "merchant_verdict": {
        "stance": "先核验再掏钱",
        "verify_before_spend": ["先用 0 元成本实测现有免费校验器，确认真实缺口存在。", "找 5 位对欧 B2B 财务看样票，至少 2 人愿意付费代检再写代码。"],
        "dont_spend_on": ["先别买付费域名集群或开发全套跨境 ERP。", "别提前采购高价第三方税务 API 年框。"],
        "cashflow_risks": ["若涉及税务合规声明可能引入误报纠纷，须限定为“格式预检而非税务建议”。", "上游 ERP 若下季度原生修复，独立工具留存会骤降。"]
      },
      "signals": [
        { "title": "Example Issue #101", "url": "https://example.com/issue/101", "region": "欧盟" }
      ],
      "difficulty_x": 3.5,
      "margin_speed_y": 7.0,
      "label_dx": 12,
      "label_dy": 4,
      "label_anchor": "start",
      "color_token": "var(--accent-2)",
      "tech_num": "2.5/5",
      "gtm_num": "3.5/5",
      "comp_num": "3.0/5",
      "startup_range": "待查证（MVP 先 0 成本验证）",
      "monthly_range": "待查证",
      "time_to_mvp": "待核验通过后约 1–2 周",
      "payback_short": "待查证",
      "payback_est": "待完成 10 个真实询盘报价测试后测算",
      "cost_breakdown": ["当前验证阶段仅投入个人调研时间", "域名/托管等固定开支待验证通过后再计入"],
      "business_logic": "基于欧盟电子发票格式强校验约束，围绕单证退票与回款延迟切入，而非泛财务管理。",
      "mvp_and_gtm": "先提供人工/轻量 CLI 样本预检，从外贸单证社群与开源仓库同问题评论者验证真实痛点。",
      "ksf": ["严格对齐官方最新校验规则版本", "给出可定位到具体 XML 节点的中文改错提示", "明确定位为辅助预检工具"],
      "failure_modes": ["中国侧出口商大多已由买家/ERP 解决导致需求伪成立", "各国细分变体维护成本过高", "误报引发客户信任危机"]
    }
  ],
  "rejected": [
    { "topic": "无差别的泛欧盟全品类独立站代建", "region": "欧洲", "reason": "缺乏具体合规或供应信息差支点，陷入低价服务内卷。" }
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
