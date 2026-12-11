# OPC 全球多语种热点与商业洞察日报

面向一人公司（OPC）的全球多语种热点与需求信号观察站，覆盖中/英/日/韩技术与痛点社区、8 个活跃开源仓库 Issues、9 路专家原生 Atom/RSS，以及解耦运行的官方 X Community Notes（T+48h）延迟争议快照。

- **最新一期**：[http://www.canking.win/news/](http://www.canking.win/news/)
- **历史归档**：[http://www.canking.win/news/archive/](http://www.canking.win/news/archive/)
- **时区口径**：America/Phoenix · MST（`UTC-7`，无夏令时）
- **更新节奏**：主线日报每日约凌晨 2:00（MST）更新；X Community Notes 延迟快照每 3 天刷新一次

## 目录结构

```text
.
├── config/
│   └── opc_watchlist.json          # 可维护追踪名单（GitHub 仓库与专家订阅）
├── scripts/
│   ├── opc_radar_demo.py           # 主线采集与静态 HTML 发布脚本（支持 --publish-dir）
│   └── x_community_notes_radar.py  # 独立流式扫描 X Community Notes T+48h 官方快照
├── docs/                           # GitHub Pages 发布根目录（仅纯静态产出）
│   ├── .nojekyll
│   ├── robots.txt
│   ├── index.html                  # 最新一期日报（公开精简模式）
│   └── archive/
│       ├── index.html              # 历史归档索引页
│       ├── manifest.json           # 仅含期次日期、标题与计数，不含第三方明细
│       └── YYYY-MM-DD.html         # 按日归档静态页
├── .github/ISSUE_TEMPLATE/
│   └── takedown-request.md         # 内容更正/下架请求模板
├── LICENSE                         # 分层权利声明（All Rights Reserved，非开源）
└── DISCLAIMER.md                   # 免责声明与下架政策
```

## 项目卫生与收录说明

- **不提交原始数据**：原始抓取快照（`opc_signals*.json`、`x_community_notes_digest.*`、`*.tsv`、`*.zip` 等）及任何本地凭据均已通过 `.gitignore` 排除，不进入版本历史。
- **公开精简模式**：`--publish-dir` 自动启用公开安全模式，X Community Notes 区块仅输出原创中文导读与原帖跳转链接，不搬运大段第三方注释原文。
- **防收录标记**：所有生成的 HTML 页面均内置 `<meta name="robots" content="noindex, nofollow" />` 与 `referrer="no-referrer"`。`docs/robots.txt` 亦已写入 `Disallow: /`（注：因当前部署在 `www.canking.win/news/` 子路径下，搜索引擎主要依据页面 `noindex` 标签，若需站点级 `robots.txt` 需在根域名仓配置）。

## 本地运行

仅使用 Python 3 标准库，无需额外依赖（建议通过 `OPC_OUT_DIR` 将中间快照写入被 `.gitignore` 忽略的 `data/` 目录）：

```bash
# 1. 运行主线 37 路信源采集并输出到 data/
OPC_OUT_DIR=data python3 scripts/opc_radar_demo.py --watchlist config/opc_watchlist.json

# 2. （每 3 天）离线流式拉取 X Community Notes T+48h 快照（自动清理临时 zip）
python3 scripts/x_community_notes_radar.py --hours 72 --top 20 --join-status --oembed-top 10 --out-dir data

# 3. 从本地快照渲染并发布到 docs/（自动更新最新页与归档索引）
OPC_OUT_DIR=data python3 scripts/opc_radar_demo.py --from-cache --watchlist config/opc_watchlist.json --publish-dir docs
```

## 权利声明与联系

本仓库的原创报告、中文导读、商业洞察与脚本均 **保留所有权利（All Rights Reserved）**，禁止未经书面许可的商业使用、批量抓取或二次分发；所引用的第三方标题、商标与链接版权归原作者或原平台所有。详见 [LICENSE](LICENSE) 与 [DISCLAIMER.md](DISCLAIMER.md)。

如需更正或删除引用条目，请联系 `canking666@gmail.com` 或提交 [下架请求 Issue](.github/ISSUE_TEMPLATE/takedown-request.md)。
