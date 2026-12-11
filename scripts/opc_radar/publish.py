"""Static GitHub Pages publisher (index, archive, strict metadata manifest, nojekyll, robots)."""

from __future__ import annotations

import html
import json
import os
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List


def extract_edition_date(now_str: str) -> str:
    m = re.search(r"(\d{4}-\d{2}-\d{2})", now_str or "")
    if m:
        return m.group(1)
    tz_offset_h = float(os.environ.get("OPC_TZ_OFFSET", "-7"))
    return (datetime.now(timezone.utc) + timedelta(hours=tz_offset_h)).strftime("%Y-%m-%d")


def render_archive_index(entries: List[Dict[str, Any]]) -> str:
    rows = []
    for i, e in enumerate(entries):
        d = html.escape(str(e.get("date", "")))
        fn = html.escape(str(e.get("file", f"{d}.html")), quote=True)
        hl = html.escape(str(e.get("headline", "全球多语种热点与 OPC 商业洞察日报")))
        cap = html.escape(str(e.get("captured_at", d)))
        sig = int(e.get("total_signals", 0))
        ok_s = int(e.get("ok_sources", 0))
        tot_s = int(e.get("total_sources", 0))
        non_us = int(e.get("non_us_pct", 0))
        xcn = int(e.get("x_cn_unique", 0))
        badge = ' <span class="badge-latest mono">LATEST</span>' if i == 0 else ""
        xcn_txt = f" · X 延迟快照命中 {xcn:,} 帖" if xcn else ""
        rows.append(
            f'<div class="arch-row">'
            f'<div class="arch-date mono">{d}{badge}</div>'
            f'<div class="arch-main">'
            f'<a href="./{fn}" class="arch-title">{hl}</a>'
            f'<div class="arch-meta">{cap} · {sig} 条去重信号（{ok_s}/{tot_s} 源）· 非美占比 {non_us}%{xcn_txt}</div>'
            f'</div>'
            f'</div>'
        )
    body_rows = "".join(rows) if rows else '<p class="empty">暂无历史归档。</p>'
    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<meta name="robots" content="noindex, nofollow" />
<meta name="referrer" content="no-referrer" />
<title>历史归档 · 全球多语种热点与 OPC 商业洞察日报</title>
<link rel="preconnect" href="https://fonts.googleapis.com" />
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />
<link href="https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:wght@400;500;600&family=Inter:wght@400;500;600;700&family=Noto+Sans+SC:wght@400;500;700&display=swap" rel="stylesheet" />
<style>
:root {{
  --paper: #FFFFFF;
  --ink: #0F172A;
  --ink2: #1E293B;
  --mute: #334155;
  --hair: #CBD5E1;
  --hair-soft: #E2E8F0;
  --accent-text: #1E3A8A;
  --accent-2-text: #115E59;
  --pad-x: clamp(24px, 9vw, 108px);
}}
* {{ box-sizing: border-box; }}
html, body {{
  margin: 0;
  padding: 0;
  background: var(--paper);
  color: var(--ink);
  font-family: "Inter", "Noto Sans SC", -apple-system, BlinkMacSystemFont, sans-serif;
  font-size: 16px;
  line-height: 1.65;
}}
body {{ padding: 44px var(--pad-x) 80px; }}
.mono {{ font-family: "IBM Plex Mono", "Noto Sans SC", monospace; }}
.top-nav {{
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: center;
  gap: 10px 20px;
  padding-bottom: 14px;
  margin-bottom: 28px;
  border-bottom: 1px solid var(--hair);
  font-size: 13.5px;
}}
.top-nav-brand {{ font-size: 12px; font-weight: 600; letter-spacing: 0.06em; color: var(--mute); }}
.top-nav-links {{ display: flex; gap: 10px; align-items: center; }}
.top-nav-links span {{ color: var(--hair); }}
.top-nav-links a {{ color: var(--accent-text); text-decoration: none; font-weight: 500; }}
.top-nav-links a:hover {{ text-decoration: underline; }}
h1 {{ font-size: clamp(28px, 3.2vw, 38px); line-height: 1.2; letter-spacing: -0.02em; margin: 0 0 10px; }}
.lead {{ color: var(--mute); margin: 0 0 32px; max-width: 68ch; font-size: 15px; }}
.arch-list {{ border-top: 2px solid var(--ink); }}
.arch-row {{
  display: grid;
  grid-template-columns: 190px 1fr;
  gap: 10px 28px;
  padding: 18px 0;
  border-bottom: 1px solid var(--hair-soft);
  align-items: baseline;
}}
.arch-date {{ font-size: 14px; font-weight: 600; color: var(--ink2); white-space: nowrap; }}
.badge-latest {{
  display: inline-block;
  margin-left: 8px;
  padding: 1px 6px;
  border: 1px solid var(--accent-2-text);
  color: var(--accent-2-text);
  font-size: 11px;
  font-weight: 600;
  vertical-align: middle;
}}
.arch-title {{
  display: block;
  font-size: 17px;
  font-weight: 600;
  color: var(--ink);
  text-decoration: none;
  line-height: 1.4;
}}
.arch-title:hover {{ color: var(--accent-text); text-decoration: underline; }}
.arch-meta {{ font-size: 13px; color: var(--mute); margin-top: 4px; }}
.site-footer {{
  margin-top: 56px;
  padding-top: 22px;
  border-top: 2px solid var(--ink);
  font-size: 13px;
  line-height: 1.7;
  color: var(--mute);
}}
.site-footer p {{ margin: 0 0 8px; max-width: 82ch; }}
.site-footer p:last-child {{ margin-bottom: 0; }}
.site-footer strong {{ color: var(--ink); }}
.site-footer a {{ color: var(--accent-text); text-decoration: underline; text-underline-offset: 2px; }}
@media screen and (max-width: 720px) {{
  .arch-row {{ grid-template-columns: 1fr; gap: 4px; }}
}}
</style>
</head>
<body>
<main>
  <nav class="top-nav" aria-label="页面导航">
    <span class="top-nav-brand mono">OPC GLOBAL RADAR · ARCHIVE</span>
    <div class="top-nav-links">
      <a href="../">← 返回最新一期</a><span>·</span><a href="#legal-notice">版权与免责</a>
    </div>
  </nav>
  <h1>日报历史归档</h1>
  <p class="lead">按 MST（UTC-7）日期归档，共收录 {len(entries)} 期。仅保留公开静态报告与基础期次元数据，不包含原始抓取快照。</p>
  <div class="arch-list">{body_rows}</div>
  <footer id="legal-notice" class="site-footer">
    <p><strong>&copy; 2026 changxing.ai · All Rights Reserved.</strong> 本站原创中文导读、评分框架、排版与商业洞察均保留所有权利，未经书面许可禁止商业使用、批量抓取或二次分发；所引用的第三方标题、商标与外部链接版权归原作者或原平台所有。</p>
    <p>本报告按“原样（AS IS）”提供，仅供个人研究参考。如需更正或下架引用条目，请联系 <a href="mailto:canking666@gmail.com">canking666@gmail.com</a> · <a href="https://github.com/CankingApp/news/blob/main/LICENSE" target="_blank" rel="noopener noreferrer">权利声明（LICENSE）</a> · <a href="https://github.com/CankingApp/news/blob/main/DISCLAIMER.md" target="_blank" rel="noopener noreferrer">免责与下架说明（DISCLAIMER）</a></p>
  </footer>
</main>
</body>
</html>
"""


def publish_static_site(
    publish_dir: Path,
    edition_date: str,
    latest_html: str,
    archive_html: str,
    meta: Dict[str, Any],
) -> None:
    arch_dir = publish_dir / "archive"
    arch_dir.mkdir(parents=True, exist_ok=True)
    (publish_dir / ".nojekyll").write_text("", encoding="utf-8")
    (publish_dir / "robots.txt").write_text(
        "User-agent: *\nDisallow: /\n",
        encoding="utf-8",
    )
    (publish_dir / "index.html").write_text(latest_html, encoding="utf-8")
    edition_file = f"{edition_date}.html"
    (arch_dir / edition_file).write_text(archive_html, encoding="utf-8")

    manifest_path = arch_dir / "manifest.json"
    entries: List[Dict[str, Any]] = []
    if manifest_path.exists():
        try:
            loaded = json.loads(manifest_path.read_text(encoding="utf-8"))
            if isinstance(loaded, list):
                entries = loaded
        except Exception:
            entries = []
    entries = [e for e in entries if e.get("date") != edition_date]
    entries.append({**meta, "date": edition_date, "file": edition_file})
    entries.sort(key=lambda e: str(e.get("date", "")), reverse=True)
    manifest_path.write_text(json.dumps(entries, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (arch_dir / "index.html").write_text(render_archive_index(entries), encoding="utf-8")
