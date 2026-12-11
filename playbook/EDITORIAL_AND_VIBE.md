# EDITORIAL_AND_VIBE.md — 判断标准、编辑口吻与视觉规范

脚本负责“把 37 路噪声压缩成结构化候选”，真正决定这份日报价值的，是 AI Agent 在整理、筛选、写作与排版时坚持的一套稳定审美与商业标尺。

## 1. 目标读者与核心视角

- **读者画像**：一人公司（OPC / Indie Hacker / Solo B2B Builder）创始人，追求**低启动成本、低运维负担、明确付费触发点、快回本**的细分软件/插件/合规微工具。
- **跨区域套利眼光**：优先捕捉“同一痛点在多个语言区同时冒头”或“地区法规/生态变动倒逼中小团队付费”的线索（例如欧美 SaaS 涨价/计费重构、欧盟电子发票 `XRechnung`/`ZUGFeRD` 与税务合规、日韩工具迁移讨论、开源项目高频部署断点）。
- **证据优先于热闹**：GitHub Issues 里带复现环境和评论讨论的真实阻断点、社区里的直接付费/替代求助、官方监管公告，权重远高于融资新闻和情绪化社媒热帖。

## 2. 多语种中文导读规范（`opc_signal_enrich_global.json`）

1. **零未翻译残留**：渲染前确保本期所有非中文主线条目和 X Community Notes Top 10 均具备自然、准确的中文 `title_zh`。
2. **保留关键原词**：遇到跨语言检索或本地市场特有的强痛点词时，可在括号或短语中保留原词，方便后续做 SEO / 需求验证（如日语 `乗り換え` 换工具、`代替` 替代、`料金` 费用；德/欧 `XRechnung`、`ZUGFeRD`、Reverse Charge）。
3. **直白、克制、信息前置**：用一句陈述句交代“谁 / 什么产品 + 出了什么具体问题或动作 + 影响是什么”；禁止标题党（“震惊”“彻底颠覆”“史诗级”）。
4. **X Community Notes 摘要隔离原则**：为 `cn:<note_id>` 编写**原创客观的中文事件概括**（例如“社区注释澄清某促销帖并非官方活动，原服务仅通过数字订阅提供”），用中性转述说明“被澄清的核心误读/争议点是什么”，绝不照搬大段第三方英文/西语原文。

## 3. 商业洞察筛选与 Kill-Gate 标尺（`opc_insights_global.json`）

### 候选商机（`opportunities`，4–6 个）
- **真凭实据**：每个方向的 `signals` 数组必须引用**本期真实快照**中的条目（标题、原链接、区域均须逐字核对），禁止复用上期已过时指标，禁止编造 GitHub Issue 编号或 `tweetId`。
- **切口要窄到 1–4 周能出 MVP**：宁可写“n8n / Open WebUI 的某类具体故障告警与回滚卫士”，也不写“下一代企业级 AI 自动化平台”。
- **必须回答冷启动路径**：`mvp_and_gtm` 需给出可验证的首批客户获取动作（例如先发布开源只读诊断 CLI、在具体 Issue/社区场景下验证付费意愿），不能只写“通过社交媒体和 SEO 推广”。
- **财务估算保守透明**：`startup_range`、`monthly_range`、`payback_short`、`payback_est`、`cost_breakdown` 均按独立开发常规口径保守估算，避免夸大收入承诺。
- **区分优先级**：按执行难度与首单速度给出梯度标签（`P0` 最快可验证、`P1` 趋势共振/需一定获客、`P2` 合规稳健但周期略长）。

### 一票否决（`rejected`，3–5 个 Kill-Gate）
保留热度高但不适合一人公司下场的话题并说明原因，常见否决条件：
- 重资本/重算力/重牌照壁垒（基础大模型、银行清算、持牌医疗诊断）。
- 平台一句话更新即可彻底吞并、且缺乏独立分发或工作流粘性的薄壳功能。
- 一次性新闻热点或纯情绪争议，无持续复购或明确预算归属。
- 高度依赖大规模线下地推、重度人工客服或低客单价 C 端流量内卷。

## 4. 视觉与排版系统（Utilitarian Editorial Brief）

如修改 `scripts/opc_radar_demo.py` 中的 HTML/CSS/SVG 模板，保持以下硬性设计纪律：

- **整体气质**：冷静、紧凑、结论先行的工具型决策简报（Editorial / Utilitarian），**`0px` 圆角、0 阴影卡片、极简细分割线**。
- **核心色板（CSS Custom Properties）**：
  - 纸面 `--paper: #FFFFFF`，浅灰通栏区 `--band: #F4F6F9`
  - 正文墨色 `--ink: #0F172A` / `--ink2: #1E293B` / 辅助色 `--mute: #334155`
  - 细线 `--hair: #CBD5E1` / `--hair-soft: #E2E8F0`
  - 主强调（钴蓝）：`--accent: #1D4ED8` / 文字 `--accent-text: #1E3A8A`
  - 次强调（青绿）：`--accent-2: #0F766E` / 文字 `--accent-2-text: #115E59`
  - 警示/否决（暗红）：`--danger-text: #7F1D1D`
- **字体栈**：`"Inter", "Noto Sans SC", -apple-system, BlinkMacSystemFont, sans-serif`；数字、日期、版本号与编号使用 `"IBM Plex Mono", "Noto Sans SC", monospace`。
- **结构预算**：
  - **0 JavaScript**（禁止 `<script>`、交互依赖或第三方追踪统计代码）。
  - 唯一允许的外部样式表域名：`https://fonts.googleapis.com/`。
  - **3 张内联 SVG**：区域分布横向柱状图（青绿）、行业/Issues/社区分布柱状图（钴蓝）、2×2 难度–变现矩阵散点图。修改 `opportunities` 坐标时，需检查 `label_dx`、`label_dy`、`label_anchor`（`"start"` / `"end"`），确保标签彼此不重叠、不裁出画布边界。
  - **1 张开放式横向对比表**（移动端 `.table-wrap` 支持横向滚动）。
- **页面导航与合规底栏**：
  - `nav_mode="latest"`（`docs/index.html`）：显示 `历史归档` + `版权与免责`。
  - `nav_mode="archive"`（`docs/archive/YYYY-MM-DD.html`）：显示 `← 返回最新一期` + `全部归档` + `版权与免责`。
  - `nav_mode="standalone"`（本地单文件预览）：显示 `版权与免责`。
  - 页脚 `<footer id="legal-notice" class="site-footer">` 必须保留版权归属、第三方排除、AS-IS 免责与 `canking666@gmail.com` 下架联系链接。
- **打印与移动端**：保留 `@media screen and (max-width: 900px / 720px)` 响应规则与 `@media print` A4 分页控制（`break-inside: avoid` / `break-after: avoid`）。
