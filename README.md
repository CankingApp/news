# OPC 全球多语种热点与商业洞察日报

以**自身商人视角**聚焦**全球（尤其是中国 ↔ 其他地区）双向信息差与外贸/跨境商业机会**的多语种信号观察站，坚持**逐环证实、不拍脑袋假设**的逻辑链（同时输出机会拆解与采购/消费避坑提醒）。覆盖中/英/日/韩社区与商业媒体、8 个活跃开源仓库 Issues、9 路专家原生 Atom/RSS、8 路采购、制造、风险与替代线索（共 45 路启用信源），以及解耦运行的官方 X Community Notes（T+48h）延迟争议快照。

- **最新一期**：[https://www.canking.win/news/](https://www.canking.win/news/)
- **历史归档**：[https://www.canking.win/news/archive/](https://www.canking.win/news/archive/)
- **时区口径**：America/Phoenix · MST（`UTC-7`，无夏令时）
- **更新节奏**：主线日报每日约凌晨 2:00（MST）更新；X Community Notes 延迟快照每 3 天刷新一次

## 每日商业决策

首屏依次回答今天查什么、能省什么、哪些投入应暂缓、有哪些履约风险。每个候选写明买家、现有预算、替代方案、验证动作和停止条件。两个市场同时出现信号最多证明两侧有关注，进一步判断需要可比证据。允许零候选。

**现有定时任务升级**　外部任务先读取 [AGENTS.md](AGENTS.md) 和 [每日流程](playbook/RUNBOOKS_AND_PITFALLS.md)，由人或 AI 按 [新版契约](playbook/SCHEMAS.md) 撰写导读与洞察。仅执行 Python 命令不会自动产生商业结论。旧版洞察不能直接发布。保留运行机上被忽略的 `data/`，跨日复盘依赖这里的本地记录。

## 目录结构

```text
.
├── AGENTS.md                       # 跨 AI Agent 通用总契约（唯一事实源）
├── CLAUDE.md / GEMINI.md           # 各 Agent 自动加载的薄入口（指向 AGENTS.md）
├── playbook/                       # 深度工程与编辑规范（不对外发布至 docs/）
│   ├── ARCHITECTURE.md             # 架构数据流、45 路信源盘点、函数与算法阈值
│   ├── SCHEMAS.md                  # 配置文件、本地 data/*.json 与 manifest.json 契约
│   ├── EDITORIAL_AND_VIBE.md       # OPC 选品标尺、多语种导读与零 JS 视觉规范
│   └── RUNBOOKS_AND_PITFALLS.md    # 操作手册、已验证踩坑记录与演进 Backlog
├── config/
│   └── opc_watchlist.json          # 可维护追踪名单（GitHub 仓库与专家订阅）
├── scripts/
│   ├── opc_radar/                  # 主线雷达模块化包（config / fetchers / scoring / render / publish）
│   ├── opc_radar_demo.py           # 向后兼容的 CLI 入口与离线 --self-test
│   ├── x_community_notes_radar.py  # 独立流式扫描 X Community Notes T+48h 官方快照
│   └── verify_repo.py              # 发布前递归编译、双自测、静态 HTML 与凭据卫生校验
├── docs/                           # GitHub Pages 发布根目录（仅纯静态产出）
│   ├── .nojekyll
│   ├── robots.txt
│   ├── index.html                  # 最新一期日报（公开精简模式）
│   └── archive/
│       ├── index.html              # 历史归档索引页
│       ├── manifest.json           # 仅含期次日期、标题与计数，不含第三方明细
│       └── YYYY-MM-DD.html         # 按日归档静态页
├── .github/
│   ├── copilot-instructions.md     # GitHub Copilot 入口（指向 AGENTS.md）
│   └── ISSUE_TEMPLATE/
│       └── takedown-request.md     # 内容更正/下架请求模板
├── LICENSE                         # 分层权利声明（All Rights Reserved，非开源）
└── DISCLAIMER.md                   # 免责声明与下架政策
```

## AI Agent 协作接手指南

将本仓库 `git clone` 到任意环境后，主流 AI 编程助手（Claude Code、Codex、Gemini CLI、Cursor、Windsurf、GitHub Copilot 等）会自动识别根目录的 [AGENTS.md](AGENTS.md)（或对应薄入口 `CLAUDE.md`、`GEMINI.md`、`.github/copilot-instructions.md`），无需重复口头交代上下文：

- 查系统结构、算法与参数：阅读 [playbook/ARCHITECTURE.md](playbook/ARCHITECTURE.md)
- 写中文导读、商业洞察或改名单：阅读 [playbook/SCHEMAS.md](playbook/SCHEMAS.md)
- 对齐 OPC 商业判断与极简视觉风格：阅读 [playbook/EDITORIAL_AND_VIBE.md](playbook/EDITORIAL_AND_VIBE.md)
- 跑发布流程、处理下架、避开历史坑或挑下一步优化项：阅读 [playbook/RUNBOOKS_AND_PITFALLS.md](playbook/RUNBOOKS_AND_PITFALLS.md)

## 本地运行与发布前校验

仅使用 Python 3 标准库，无需额外依赖（原始中间快照写入被 `.gitignore` 忽略的 `data/` 目录）：

```bash
# 1. 运行主线 45 路信源采集并输出到 data/
OPC_OUT_DIR=data OPC_TZ_OFFSET=-7 OPC_TZ_LABEL=MST \
  python3 scripts/opc_radar_demo.py --watchlist config/opc_watchlist.json

# 2. （每 3 天）离线流式拉取 X Community Notes T+48h 快照（自动清理临时 zip）
OPC_TZ_OFFSET=-7 OPC_TZ_LABEL=MST \
  python3 scripts/x_community_notes_radar.py --hours 72 --top 20 --join-status --oembed-top 10 --out-dir data

# 3. X 更新后刷新队列，阅读 review_queue.json，按契约完成导读和商业判断
OPC_OUT_DIR=data python3 scripts/opc_radar_demo.py --from-cache --prepare
python3 scripts/verify_repo.py --check-data data

# 审核通过后从本地快照生成 docs/ 和私有决策记录
OPC_OUT_DIR=data python3 scripts/opc_radar_demo.py \
  --from-cache --watchlist config/opc_watchlist.json --publish-dir docs

# 4. 推送前运行全量卫生与质量校验
python3 scripts/verify_repo.py
```

## 项目卫生与权利声明

- **不提交原始数据**：原始抓取快照（`data/`、`opc_signals*.json`、`x_community_notes_digest.*`、`*.tsv`、`*.zip` 等）及任何本地凭据均已通过 `.gitignore` 排除，并由 `scripts/verify_repo.py` 二次校验。
- **公开精简与防收录**：`--publish-dir` 自动启用公开安全模式，X Community Notes 区块仅输出原创中文导读与原帖跳转链接；所有 HTML 页面内置 `<meta name="robots" content="noindex, nofollow" />` 与 `referrer="no-referrer"`（`docs/robots.txt` 亦已写入 `Disallow: /`）。
- **版权与下架**：本仓库原创内容、脚本、配置与规则文档均 **保留所有权利（All Rights Reserved）**，禁止未经书面许可的商业使用、批量抓取或二次分发；所引用第三方标题、商标与外部链接版权归原作者或原平台所有。详见 [LICENSE](LICENSE) 与 [DISCLAIMER.md](DISCLAIMER.md)。如需更正或删除引用条目，请联系 `canking666@gmail.com` 或提交 [下架请求 Issue](.github/ISSUE_TEMPLATE/takedown-request.md)。
