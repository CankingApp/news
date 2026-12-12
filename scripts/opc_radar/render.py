"""Static zero-JS Utilitarian HTML brief and inline SVG chart renderer."""

from __future__ import annotations

import html
from collections import Counter
from typing import Any, Dict, List, Optional

from .config import SignalItem
from .governance import LEVELS
from .scoring import build_enrich_index, lookup_enrich


def build_svg_bar_chart(counts: Counter, label_suffix_fn, total: int, accent_mode: str = "blue", aria: str = "") -> str:
    rows = [k for k, _ in counts.most_common()]
    if not rows:
        return ""
    row_h = 50
    top_pad = 24
    bottom_pad = 20
    left_pad = 236
    right_pad = 166
    width = 720
    height = top_pad + len(rows) * row_h + bottom_pad
    max_val = max(counts.values()) or 1
    bar_max_w = width - left_pad - right_pad

    grid = [
        f'<line x1="{left_pad + f * bar_max_w:.1f}" y1="{top_pad - 8}" x2="{left_pad + f * bar_max_w:.1f}" y2="{height - bottom_pad}" stroke="var(--hair)" stroke-width="1" />'
        for f in (0.25, 0.5, 0.75, 1.0)
    ]
    bars = []
    compact = []
    for idx, k in enumerate(rows):
        y = top_pad + idx * row_h
        cnt = counts[k]
        w = max(14.0, (cnt / max_val) * bar_max_w)
        if accent_mode == "blue":
            fill = "var(--accent)" if idx < 2 else "#475569"
        else:
            fill = "var(--accent-2)" if idx < 3 else "#64748B"
        disp_k = (
            k.replace("社区直白痛点（Reddit / V2EX / HN）", "社区痛点 · Reddit/V2EX/HN")
            .replace("开源生态真实 Issues（GitHub）", "开源 Issues · GitHub")
            .replace("专家博客与 X 二手精选", "专家 Atom 与 X 二手精选")
        )
        safe_k = html.escape(disp_k)
        suffix = html.escape(label_suffix_fn(k, cnt, total))
        compact.append(f'<li><span>{safe_k}</span><b>{suffix}</b></li>')
        bars.append(
            f'<g class="bar-row">'
            f"<title>{safe_k}：{suffix}</title>"
            f'<text x="{left_pad - 14}" y="{y + 20}" text-anchor="end" class="svg-label">{safe_k}</text>'
            f'<rect x="{left_pad}" y="{y + 5}" width="{w:.1f}" height="22" rx="2" fill="{fill}" />'
            f'<text x="{left_pad + w + 10:.1f}" y="{y + 20}" class="svg-val">{suffix}</text>'
            f"</g>"
        )
    return (
        f'<svg viewBox="0 0 {width} {height}" width="100%" role="img" aria-label="{html.escape(aria)}">'
        + "".join(grid)
        + "".join(bars)
        + '</svg><ul class="compact-chart">' + "".join(compact) + "</ul>"
    )


def reference_links(urls):
    return " ".join(f'<a href="{html.escape(u, quote=True)}" rel="noopener noreferrer">原文 {i}</a>'
                    for i, u in enumerate(urls, 1))


def render_decisions(report):
    esc = html.escape
    brief = report.get("merchant_brief", {})
    blocks = []
    for key, title in (("do_watch", "今天先查"), ("save", "可省的支出"),
                       ("dont_buy", "暂缓投入"), ("protect", "履约与风险")):
        lines = "".join(f"<li>{esc(t)}</li>" for t in brief.get(key, []))
        if lines:
            style = "mb-dont" if key in ("dont_buy", "protect") else "mb-watch"
            blocks.append(f'<div class="mb-col {style}"><h4>{title}</h4><ul>{lines}</ul></div>')
    parts = ['<div class="merchant-brief">' + "".join(blocks) + "</div>",
             '<div class="sub-meta">决策依据　' + reference_links(brief.get("urls", [])) + "</div>"]
    opportunities = report.get("opportunities", [])
    active = {opp["id"] for opp in opportunities}
    if report.get("changes"):
        parts.append('<h2 class="sec">上期判断有何变化</h2>')
        for row in report["changes"]:
            anchor = ""
            if row["state"] == "待核验" and row["id"] not in active:
                anchor = f' id="lead-{esc(row["id"])}"'
            parts.append(f'<p><strong{anchor}>{esc(row["title"])}</strong>　{esc(row["previous"])} → '
                         f'{esc(row["state"])}　{esc(row["change"])} {reference_links(row["urls"])}</p>')
    if not opportunities:
        parts.append('<p class="sec">本期没有新增可推荐的商机。继续核验已有线索，暂缓新投入。</p>')
    else:
        parts.append('<h2 class="sec">商机核验清单</h2>')
    for i, opp in enumerate(opportunities, 1):
        anchor = "" if opp["merchant_verdict"]["stance"] == "直接 Pass" else f' id="lead-{esc(opp["id"])}"'
        level = opp["level"]
        links = "　".join(f'<a href="{esc(s["url"], quote=True)}">{esc(s["title"])}</a>'
                         for s in opp["signals"])
        parts.append(
            f'<article class="opp-article"><div class="opp-top"><div class="opp-num">{i:02}</div>'
            f'<div class="opp-heading"><h3{anchor}>{esc(opp["title"])}</h3>'
            f'<strong>L{level} · {LEVELS[level]}　/　{esc(opp["effort"])}　/　'
            f'{esc(opp["merchant_verdict"]["stance"])}</strong></div></div>'
            f'<p>{esc(opp["change"])}</p><p><b>买家</b>　{esc(opp["buyer"])}　'
            f'<b>预算</b>　{esc(opp["budget"])}</p>'
            f'<p><b>现有替代</b>　{esc(opp["alternative"])}</p>'
            f'<p class="stop"><b>停止条件</b>　{esc(opp["stop_if"])}</p>'
            f'<p class="opp-signals">{links}</p>{render_logic_chain_block(opp)}</article>')
    return "".join(parts)


def render_x_notes_section(
    x_digest: Optional[Dict[str, Any]],
    enrich_map: Dict[str, Dict[str, str]],
    public_mode: bool = False,
) -> str:
    if not x_digest or not x_digest.get("items"):
        return ""
    items = x_digest["items"][:10]
    status_zh = {
        "CURRENTLY_RATED_HELPFUL": "Helpful",
        "NEEDS_MORE_RATINGS": "待更多评分",
        "UNJOINED": "官方公开快照",
    }
    enrich_index = build_enrich_index(enrich_map)
    rows = []
    for it in items:
        nid = str(it.get("note_id", ""))
        zh = lookup_enrich(enrich_index, url=it.get("tweet_url", ""), note_id=nid).get("title_zh", "") or it.get("title_zh", "")
        summary = html.escape(it.get("note_summary", ""))
        safe_url = html.escape(it.get("tweet_url", ""), quote=True)
        st_lbl = status_zh.get(it.get("current_status", "UNJOINED"), it.get("current_status", ""))
        topics = html.escape(" · ".join(it.get("matched_topics", [])[:2]))
        created = html.escape(it.get("created_at_utc", ""))
        n_cnt = int(it.get("notes_on_tweet", 1))
        author = html.escape((it.get("oembed") or {}).get("author_name", ""))
        author_bit = f" · 原帖作者 {author}" if author else ""
        if public_mode:
            if zh:
                title_block = (
                    f'<div class="title-zh"><a href="{safe_url}" target="_blank" rel="noopener noreferrer" class="title-main-link">{html.escape(zh)}</a></div>'
                    f'<a href="{safe_url}" target="_blank" rel="noopener noreferrer" class="title-en">查看原帖与官方 Community Notes 原文 ↗</a>'
                )
            else:
                title_block = '<div class="title-zh">待补中文导读</div>'
        else:
            title_block = (
                f'<div class="title-zh">{html.escape(zh)}</div>'
                f'<a href="{safe_url}" target="_blank" rel="noopener noreferrer" class="title-en">{summary}</a>'
                if zh
                else f'<div class="title-zh"><a href="{safe_url}" target="_blank" rel="noopener noreferrer" class="title-main-link">{summary}</a></div>'
            )
        rows.append(
            f'<div class="ledger-row">'
            f'<div class="c-score"><span class="score-hi">{it["opc_score"]}</span><div class="sub-meta">{n_cnt} 注释' + (f' / {it["similar_tweets_count"]} 同类' if it.get("similar_tweets_count", 1) > 1 else '') + '</div></div>'
            f'<div class="c-region">{html.escape(st_lbl)}<div class="sub-meta">X 延迟快照</div></div>'
            f'<div class="c-title">{title_block}<div class="sub-meta">{created}{author_bit} · tweetId {html.escape(str(it.get("tweet_id", "")))}</div></div>'
            f'<div class="c-angle">{topics}</div>'
            f"</div>"
        )
    scanned = int(x_digest.get("total_rows_scanned", 0))
    win_rows = int(x_digest.get("window_rows", 0))
    uniq = int(x_digest.get("unique_tweets", 0))
    snap_date = html.escape(str(x_digest.get("snapshot_date", "")))
    max_ts = html.escape(str(x_digest.get("max_ts_utc", "")))
    win_h = int(x_digest.get("window_hours", 72))
    return (
        f'<div class="industry-group">'
        f'<div class="industry-head">'
        f"<h3>X Community Notes 延迟争议信号（T+48h 官方快照 Top {len(items)}）</h3>"
        f'<span class="industry-stat">快照 {snap_date} · 窗口 {win_h}h · 命中 {uniq:,} 帖</span>'
        f"</div>"
        f'<p class="sub-lead">由独立批处理脚本 <code>x_community_notes_radar.py</code> 离线流式扫描 {scanned:,} 条累计公开注释生成（窗口截止 {max_ts}，窗口内 {win_rows:,} 条），已过滤纯政治/体育噪音并按 <code>tweetId</code> 聚合，'
        + ('公开版仅展示原创中文导读与原帖链接，不搬运原帖或官方注释全文。' if public_mode else '仅展示官方注释摘要与原帖链接，不抓取或转售原帖正文。')
        + '</p>'
        f'<div class="ledger">'
        f'<div class="ledger-head">'
        f"<div>线索分</div><div>状态 / 来源</div><div>{'原创中文导读与原帖链接' if public_mode else '官方注释摘要与原帖链接（含中文导读）'}</div><div>命中争议类型</div>"
        f"</div>"
        f"{''.join(rows)}"
        f"</div>"
        f"</div>"
    )


def render_merchant_brief(merchant_brief: Optional[Dict[str, Any]]) -> str:
    """Renders optional cross-cutting merchant watchlist and don't-buy summary strip."""
    if not isinstance(merchant_brief, dict):
        return ""
    do_watch = [str(x) for x in merchant_brief.get("do_watch", []) if x]
    dont_buy = [str(x) for x in merchant_brief.get("dont_buy", []) if x]
    if not do_watch and not dont_buy:
        return ""
    watch_lis = "".join(f"<li>{html.escape(x)}</li>" for x in do_watch)
    dont_lis = "".join(f"<li>{html.escape(x)}</li>" for x in dont_buy)
    return (
        '<div class="merchant-brief">'
        '<div class="mb-col mb-watch">'
        '<h4>商人视角 · 本期优先核验与外贸观察</h4>'
        f'<ul>{watch_lis}</ul>'
        '</div>'
        '<div class="mb-col mb-dont">'
        '<h4>消费与支出避坑 · 先别买 / 先别囤 / 先别重投入</h4>'
        f'<ul>{dont_lis}</ul>'
        '</div>'
        '</div>'
    )


def render_logic_chain_block(opp: Dict[str, Any]) -> str:
    """Renders optional China-global info-gap, zero-assumption evidence chain, and merchant verdict."""
    gap_type = str(opp.get("gap_type", "")).strip()
    info_gap = str(opp.get("info_gap", "")).strip()
    trade_mech = str(opp.get("trade_mechanism", "")).strip()
    chain = opp.get("evidence_chain") if isinstance(opp.get("evidence_chain"), list) else []
    verdict = opp.get("merchant_verdict") if isinstance(opp.get("merchant_verdict"), dict) else {}
    if not any([gap_type, info_gap, trade_mech, chain, verdict]):
        return ""

    parts: List[str] = ['<div class="logic-panel">']
    if gap_type or info_gap or trade_mech:
        if gap_type == "bidirectional":
            badge = '<span class="gap-badge gap-bi mono">双侧有信号 · 差异另行核验</span>'
        elif gap_type == "one_sided_pending":
            badge = '<span class="gap-badge gap-one mono">单侧线索 · 待补对侧验证</span>'
        else:
            badge = f'<span class="gap-badge mono">{html.escape(gap_type)}</span>' if gap_type else ""
        parts.append('<div class="gap-head"><span>中国 ↔ 海外信息差与外贸传导</span>' + badge + '</div>')
        parts.append(
            '<div class="gap-split">'
            f'<div><h5>信息 / 供给 / 规则落差</h5><p>{html.escape(info_gap or "待补查")}</p></div>'
            f'<div><h5>外贸 / 跨境交易机制与买家</h5><p>{html.escape(trade_mech or "待补查")}</p></div>'
            '</div>'
        )

    if chain:
        c_rows = []
        for row in chain:
            if not isinstance(row, dict):
                continue
            step = html.escape(str(row.get("step", "")))
            status = str(row.get("status", "unverified")).strip().lower()
            is_ok = status in {"verified", "已证实", "confirmed"}
            st_cls = "st-ok" if is_ok else "st-wait"
            st_lbl = "已证实" if is_ok else "待验证"
            claim = html.escape(str(row.get("claim", "")))
            src_chk = html.escape(str(row.get("source_or_check", "")))
            meta_prefix = "依据：" if is_ok else "待核验："
            meta_html = f'<div class="chain-meta">{meta_prefix}{src_chk}</div>' if src_chk else ""
            if is_ok:
                meta_html += reference_links(row.get("urls", []))
            c_rows.append(
                '<li class="chain-row">'
                f'<span class="chain-step mono">{step}</span>'
                f'<span class="chain-st {st_cls} mono">{st_lbl}</span>'
                f'<div class="chain-body"><div>{claim}</div>{meta_html}</div>'
                '</li>'
            )
        if c_rows:
            parts.append('<div class="chain-wrap"><h5>交易证据与待核验事项</h5><ol class="chain-list">' + "".join(c_rows) + '</ol></div>')

    if verdict:
        stance = html.escape(str(verdict.get("stance", "先核验再掏钱")))
        def _lis(val: Any) -> str:
            seq = val if isinstance(val, list) else ([val] if val else [])
            return "".join(f"<li>{html.escape(str(x))}</li>" for x in seq if x)
        v_lis = _lis(verdict.get("verify_before_spend"))
        d_lis = _lis(verdict.get("dont_spend_on"))
        r_lis = _lis(verdict.get("cashflow_risks"))
        parts.append(
            '<div class="merchant-box">'
            f'<div class="merchant-head"><span>自身商人立场</span><strong class="mono">{stance}</strong></div>'
            '<div class="merchant-grid">'
            f'<div><h5>掏钱前先核验</h5><ul>{v_lis}</ul></div>'
            f'<div><h5>先别买 / 先别投</h5><ul>{d_lis}</ul></div>'
            f'<div><h5>账本与履约硬风险</h5><ul>{r_lis}</ul></div>'
            '</div>'
            '</div>'
        )

    parts.append('</div>')
    return "".join(parts)


def render_html_report(
    items: List[SignalItem],
    source_status: Dict[str, int],
    insights_payload: Dict[str, Any],
    now_str: str,
    folded_count: int = 0,
    x_digest: Optional[Dict[str, Any]] = None,
    enrich_map: Optional[Dict[str, Dict[str, str]]] = None,
    public_mode: bool = False,
    nav_mode: str = "standalone",
) -> str:
    industry_order = [
        "社区直白痛点（Reddit / V2EX / HN）",
        "开源生态真实 Issues（GitHub）",
        "专家博客与 X 二手精选",
        "科技与开发者 / SaaS",
        "全球商业与金融",
        "宏观政策与监管",
        "医疗健康与监管",
    ]
    by_industry: Dict[str, List[SignalItem]] = {}
    for it in items:
        by_industry.setdefault(it.industry, []).append(it)
    ordered_industries = [k for k in industry_order if k in by_industry] + [
        k for k in by_industry if k not in industry_order
    ]

    ind_counts = Counter({k: len(by_industry[k]) for k in ordered_industries})
    ind_avg = {k: sum(x.commercial_score for x in by_industry[k]) / len(by_industry[k]) for k in ordered_industries}
    reg_counts = Counter(x.region_bucket for x in items)

    high_cnt = sum(1 for x in items if x.commercial_score >= 50)
    ok_sources = sum(1 for v in source_status.values() if v > 0)
    total_sources = len(source_status)
    embedded_x_cnt = sum(len(x.referenced_x_urls) for x in items)


    svg_reg = build_svg_bar_chart(
        reg_counts,
        lambda k, c, t: f"{c} 条（{c / t * 100:.0f}%）",
        len(items),
        accent_mode="teal",
        aria="全球信号按区域分布",
    )
    svg_ind = build_svg_bar_chart(
        ind_counts,
        lambda k, c, t: f"{c} 条 · 均分 {ind_avg[k]:.1f}",
        len(items),
        accent_mode="blue",
        aria="各行业、开源 Issues 与痛点社区采集量及商业均分",
    )

    opportunities = insights_payload.get("opportunities", [])
    rejected = insights_payload.get("rejected", [])


    non_us = sum(v for k, v in reg_counts.items() if k != "美国 / 北美")
    non_us_pct = round(non_us / len(items) * 100) if items else 0
    us_pct = 100 - non_us_pct

    reg_fig_title = f"非美及跨国信号占比  {non_us_pct}%（美国 / 北美占 {us_pct}%）"
    ind_fig_title = f"全库优先核验信号共 {high_cnt} 条"
    hero_h1 = insights_payload.get(
        "headline",
        f"多语种雷达 + 延迟 X 争议扫描：{len(items)} 条主线信号提炼出 {len(opportunities)} 个 OPC 商机",
    )

    ok_list = [f"{k}({v})" for k, v in source_status.items() if v > 0]
    fail_list = [k for k, v in source_status.items() if v == 0]
    source_summary = "、".join(ok_list) if ok_list else "已从本地多语种快照加载"
    if fail_list:
        source_summary += f"；无结果或未连通：{'、'.join(fail_list)}"
    dedup_note = f"跨媒体事件去重已折叠 {folded_count} 条重复或转载条目"
    if embedded_x_cnt:
        dedup_note += f"，并从专家 Atom / 摘要正文中顺藤摸瓜提取出 {embedded_x_cnt} 条公开 X 原帖引用"

    industry_blocks = []
    for ind in ordered_industries:
        ind_items = sorted(by_industry[ind], key=lambda x: (x.commercial_score, x.raw_score), reverse=True)
        hi_in = sum(1 for x in ind_items if x.commercial_score >= 50)
        rows_html = []
        for it in ind_items:
            safe_url = html.escape(it.url, quote=True)
            safe_orig = html.escape(it.title)
            safe_zh = html.escape(it.title_zh) if it.title_zh else ""
            safe_reg = html.escape(it.region)
            safe_src = html.escape(it.source)
            safe_pub = html.escape(it.published_at)
            safe_angle = html.escape(it.opc_angle)
            score_cls = "score-hi" if it.commercial_score >= 50 else "score-lo"
            meta_parts = [safe_pub]
            if it.url in insights_payload.get("carried_urls", set()):
                meta_parts.append("往期已收录")
            if it.merged_count > 1:
                rel = f"（含 {', '.join(it.related_sources[:2])}）" if it.related_sources else ""
                meta_parts.append(html.escape(f"已合并 {it.merged_count} 条同事件{rel}"))
            if it.referenced_x_urls:
                x_links = " ".join(
                    f'<a href="{html.escape(xu, quote=True)}" target="_blank" rel="noopener noreferrer">X 引用 {i + 1}</a>'
                    for i, xu in enumerate(it.referenced_x_urls[:2])
                )
                meta_parts.append(x_links)
            if it.lang == "zh" or not safe_zh or safe_zh == safe_orig:
                title_block = f'<div class="title-zh"><a href="{safe_url}" target="_blank" rel="noopener noreferrer" class="title-main-link">{safe_orig}</a></div>'
            else:
                title_block = (
                    f'<div class="title-zh">{safe_zh}</div>'
                    f'<a href="{safe_url}" target="_blank" rel="noopener noreferrer" class="title-en">{safe_orig}</a>'
                )
            rows_html.append(
                f'<div class="ledger-row">'
                f'<div class="c-score"><span class="{score_cls}">{it.commercial_score}</span></div>'
                f'<div class="c-region">{safe_reg}<div class="sub-meta">{safe_src}</div></div>'
                f'<div class="c-title">{title_block}<div class="sub-meta">{" · ".join(meta_parts)}</div></div>'
                f'<div class="c-angle">{safe_angle}</div>'
                f"</div>"
            )
        industry_blocks.append(
            f'<div class="industry-group">'
            f'<div class="industry-head">'
            f"<h3>{html.escape(ind)}</h3>"
            f'<span class="industry-stat">{len(ind_items)} 条 · 优先核验 {hi_in} 条 · 均分 {ind_avg[ind]:.1f}</span>'
            f"</div>"
            f'<div class="ledger">'
            f'<div class="ledger-head">'
            f"<div>线索分</div><div>国家 / 地区与来源</div><div>热点事件 / Issue / 痛点原帖（含中文导读）</div><div>OPC 切入方向</div>"
            f"</div>"
            f"{''.join(rows_html)}"
            f"</div>"
            f"</div>"
        )

    decisions = render_decisions(insights_payload)
    x_notes_html = render_x_notes_section(x_digest, enrich_map or {}, public_mode=public_mode)
    if nav_mode == "latest":
        nav_links = '<a href="./archive/">历史归档</a><span>·</span><a href="#legal-notice">版权与免责</a>'
    elif nav_mode == "archive":
        nav_links = '<a href="../">← 返回最新一期</a><span>·</span><a href="./">全部归档</a><span>·</span><a href="#legal-notice">版权与免责</a>'
    else:
        nav_links = '<a href="#legal-notice">版权与免责</a>'
    top_nav_html = (
        '<nav class="top-nav" aria-label="页面导航">'
        '<span class="top-nav-brand mono">OPC GLOBAL RADAR · v1.0</span>'
        f'<div class="top-nav-links">{nav_links}</div>'
        '</nav>'
    )

    rej_blocks = [
        f'<div class="rej-item">'
        f'<h3>{html.escape(r["topic"])} <span class="rej-reg">{html.escape(r["region"])}</span></h3>'
        f'<p>{html.escape(r["reason"])}</p>{reference_links(r["urls"])}'
        f"</div>"
        for r in rejected
    ]

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<meta name="robots" content="noindex, nofollow" />
<meta name="referrer" content="no-referrer" />
<title>全球多语种热点与 OPC 商业洞察日报 v1.0 · {html.escape(now_str)}</title>
<link rel="preconnect" href="https://fonts.googleapis.com" />
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />
<link href="https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:wght@400;500;600&family=Inter:wght@400;500;600;700&family=Noto+Sans+SC:wght@400;500;700&display=swap" rel="stylesheet" />
<style>
:root {{
  --paper: #FFFFFF;
  --band: #F4F6F9;
  --ink: #0F172A;
  --ink2: #1E293B;
  --mute: #334155;
  --hair: #CBD5E1;
  --hair-soft: #E2E8F0;
  --accent: #1D4ED8;
  --accent-text: #1E3A8A;
  --accent-2: #0F766E;
  --accent-2-text: #115E59;
  --danger-text: #7F1D1D;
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
  -webkit-font-smoothing: antialiased;
}}
body {{ padding: 44px var(--pad-x) 80px; }}
.measure {{ max-width: 70ch; }}
.mono {{ font-family: "IBM Plex Mono", "Noto Sans SC", monospace; }}

h1 {{
  font-size: clamp(30px, 3.8vw, 44px);
  line-height: 1.18;
  letter-spacing: -0.025em;
  margin: 0 0 16px;
  font-weight: 700;
  color: var(--ink);
  text-wrap: pretty;
}}
h2 {{
  font-size: clamp(23px, 2.6vw, 30px);
  line-height: 1.25;
  letter-spacing: -0.02em;
  margin: 0 0 12px;
  font-weight: 700;
  color: var(--ink);
  text-wrap: pretty;
}}
h3 {{
  font-size: 19.5px;
  line-height: 1.35;
  margin: 0 0 6px;
  font-weight: 700;
  color: var(--ink);
}}
h4 {{
  font-size: 15px;
  line-height: 1.35;
  margin: 0 0 10px;
  font-weight: 700;
  color: var(--ink);
}}
p {{ margin: 0 0 16px; color: var(--ink2); }}
a {{
  color: var(--accent-text);
  text-decoration: none;
  border-bottom: 1px solid rgba(30, 58, 138, 0.32);
}}
a:hover {{ border-bottom-color: var(--accent-text); }}
.title-main-link {{ color: var(--ink); border-bottom-color: rgba(15, 23, 42, 0.25); }}
.title-main-link:hover {{ color: var(--accent-text); border-bottom-color: var(--accent-text); }}

.deck {{
  font-size: 17px;
  line-height: 1.62;
  color: var(--ink2);
  max-width: 72ch;
  margin-bottom: 28px;
}}
.sub-lead {{
  font-size: 13.5px;
  line-height: 1.6;
  color: var(--mute);
  margin: 10px 0 8px;
  max-width: 78ch;
}}

.kpi-strip {{
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 24px;
  border-top: 2px solid var(--ink);
  border-bottom: 1px solid var(--hair);
  padding: 20px 0;
  margin-bottom: 40px;
}}
.kpi-label {{ font-size: 13px; color: var(--mute); margin-bottom: 5px; }}
.kpi-val {{
  font-family: "IBM Plex Mono", "Noto Sans SC", monospace;
  font-size: 27px;
  font-weight: 600;
  color: var(--ink);
  line-height: 1.15;
  white-space: nowrap;
}}
.kpi-note {{ font-size: 12.5px; color: var(--mute); margin-top: 4px; }}

.sec {{ margin-top: 56px; }}
.band {{
  margin-inline: calc(-1 * var(--pad-x));
  padding: 60px var(--pad-x);
  background: var(--band);
  border-top: 2px solid var(--ink);
  border-bottom: 1px solid var(--hair);
}}

figure {{
  margin: 24px 0 40px;
  padding-top: 18px;
  border-top: 1px solid var(--hair-soft);
}}
.fig-title {{
  font-size: 20px;
  font-weight: 700;
  line-height: 1.3;
  color: var(--ink);
  margin-bottom: 12px;
  text-wrap: pretty;
}}
figcaption {{ font-size: 13px; color: var(--mute); margin-top: 8px; line-height: 1.5; }}
svg text {{ font-family: "Inter", "Noto Sans SC", sans-serif; }}
.svg-label {{ font-size: 13.5px; fill: var(--ink); font-weight: 500; }}
.svg-val {{ font-size: 13px; fill: var(--ink); font-family: "IBM Plex Mono", "Noto Sans SC", monospace; font-weight: 500; }}
.svg-axis {{ font-size: 13.5px; fill: var(--ink); font-weight: 600; }}
.svg-tick {{ font-size: 12.5px; fill: var(--mute); font-family: "IBM Plex Mono", "Noto Sans SC", monospace; }}
.quad-hi {{ font-size: 13px; fill: var(--accent-text); font-weight: 700; }}
.quad-lbl {{ font-size: 13px; fill: var(--mute); font-weight: 500; }}
.pt-num {{ font-size: 12px; fill: #FFFFFF; font-family: "IBM Plex Mono", monospace; font-weight: 600; }}
.pt-label {{ font-size: 13.5px; fill: var(--ink); font-weight: 700; }}
.bar-row rect, .pt circle {{ transition: opacity 0.15s ease; }}
.bar-row:hover rect {{ opacity: 0.78; }}
.pt:hover circle {{ opacity: 0.85; }}

.note-split {{
  display: grid;
  grid-template-columns: 1fr 2.2fr;
  gap: 28px;
  padding: 18px 0 6px;
  border-top: 1px solid var(--hair);
}}
.note-split h3 {{ font-size: 16.5px; margin: 0; }}
.note-split p {{ margin: 0; font-size: 14px; line-height: 1.65; color: var(--mute); }}

/* Part 1: Open CSS Grid Ledger */
.industry-group {{ margin-top: 44px; }}
.industry-head {{
  display: flex;
  justify-content: space-between;
  align-items: baseline;
  flex-wrap: wrap;
  gap: 8px 16px;
  padding-bottom: 10px;
  border-bottom: 2px solid var(--ink);
}}
.industry-head h3 {{ margin: 0; font-size: 19.5px; }}
.industry-stat {{
  font-family: "IBM Plex Mono", "Noto Sans SC", monospace;
  font-size: 13px;
  color: var(--mute);
  white-space: nowrap;
}}
.ledger-head, .ledger-row {{
  display: grid;
  grid-template-columns: 68px 164px minmax(0, 1fr) 210px;
  gap: 16px;
  align-items: start;
}}
.ledger-head {{
  font-family: "IBM Plex Mono", "Noto Sans SC", monospace;
  font-size: 12px;
  font-weight: 600;
  color: var(--mute);
  padding: 10px 0;
  border-bottom: 1px solid var(--hair);
}}
.ledger-row {{
  padding: 13px 0;
  border-bottom: 1px solid var(--hair-soft);
  font-size: 15px;
}}
.c-score {{ white-space: nowrap; }}
.score-hi, .score-lo {{
  display: inline-block;
  font-family: "IBM Plex Mono", monospace;
  font-size: 13px;
  font-weight: 600;
  min-width: 36px;
  text-align: center;
  padding: 2px 6px;
}}
.score-hi {{ background: var(--accent); color: #FFFFFF; }}
.score-lo {{ color: var(--ink); border-bottom: 2px solid var(--hair); }}
.c-region {{ font-size: 13.5px; font-weight: 600; color: var(--accent-2-text); line-height: 1.4; }}
.title-zh {{ font-size: 15px; font-weight: 600; color: var(--ink); line-height: 1.45; margin-bottom: 2px; }}
.title-en {{ font-size: 13px; line-height: 1.45; word-break: break-word; }}
.sub-meta {{ font-size: 12px; color: var(--mute); margin-top: 3px; font-weight: 400; }}
.c-angle {{ font-size: 13.5px; color: var(--ink2); line-height: 1.48; }}

/* Part 2: Single Open Comparison Table */
.table-wrap {{ overflow: visible; margin: 26px 0 46px; }}
table {{ width: 100%; border-collapse: collapse; font-size: 14.5px; }}
th {{
  font-family: "IBM Plex Mono", "Noto Sans SC", monospace;
  font-size: 12px;
  font-weight: 600;
  color: var(--mute);
  text-align: left;
  padding: 12px 14px 12px 0;
  border-top: 2px solid var(--ink);
  border-bottom: 1px solid var(--ink);
  white-space: nowrap;
}}
td {{
  padding: 14px 14px 14px 0;
  border-bottom: 1px solid var(--hair);
  vertical-align: top;
  color: var(--ink2);
}}
td strong {{ color: var(--ink); font-weight: 700; }}
.num-cell {{ white-space: nowrap; font-family: "IBM Plex Mono", "Noto Sans SC", monospace; font-size: 13px; color: var(--ink); }}

.merchant-brief {{
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 24px 36px;
  padding: 20px 0 22px;
  margin: 24px 0 28px;
  border-top: 2px solid var(--ink);
  border-bottom: 1px solid var(--hair);
}}
.mb-col {{ border-left: 3px solid var(--accent-2); padding-left: 16px; }}
.mb-dont {{ border-left-color: var(--danger-text); }}
.mb-col h4 {{ margin: 0 0 10px; font-size: 14px; font-weight: 700; color: var(--accent-2-text); }}
.mb-dont h4 {{ color: var(--danger-text); }}
.mb-col ul {{ margin: 0; padding-left: 18px; font-size: 14px; line-height: 1.65; color: var(--ink2); }}
.mb-col li {{ margin-bottom: 7px; }}
.mb-col li:last-child {{ margin-bottom: 0; }}
.logic-panel {{
  margin: 0 0 26px;
  padding: 18px 20px;
  background: var(--paper);
  border: 1px solid var(--hair);
}}
.logic-panel h5 {{
  margin: 0 0 6px;
  font-size: 12.5px;
  font-weight: 700;
  color: var(--mute);
  letter-spacing: 0.02em;
}}
.gap-head {{
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: center;
  gap: 8px 16px;
  padding-bottom: 10px;
  margin-bottom: 14px;
  border-bottom: 1px solid var(--hair);
  font-size: 14px;
  font-weight: 700;
  color: var(--ink);
}}
.gap-badge {{
  font-size: 11.5px;
  font-weight: 600;
  padding: 2px 8px;
  border: 1px solid var(--hair);
  color: var(--mute);
}}
.gap-bi {{ border-color: var(--accent-2-text); color: var(--accent-2-text); }}
.gap-one {{ border-color: var(--danger-text); color: var(--danger-text); }}
.gap-split {{
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 16px 28px;
  margin-bottom: 16px;
}}
.gap-split p {{ margin: 0; font-size: 14px; line-height: 1.65; color: var(--ink2); }}
.chain-wrap {{ padding-top: 14px; border-top: 1px solid var(--hair-soft); margin-bottom: 16px; }}
.chain-list {{ list-style: none; margin: 8px 0 0; padding: 0; }}
.chain-row {{
  display: grid;
  grid-template-columns: 118px 66px minmax(0, 1fr);
  gap: 6px 12px;
  align-items: baseline;
  padding: 8px 0;
  border-bottom: 1px solid var(--hair-soft);
  font-size: 13.8px;
  line-height: 1.55;
  color: var(--ink2);
}}
.chain-row:last-child {{ border-bottom: 0; padding-bottom: 0; }}
.chain-step {{ font-size: 12px; font-weight: 600; color: var(--ink); }}
.chain-st {{ font-size: 11px; font-weight: 600; padding: 1px 6px; border: 1px solid currentColor; text-align: center; }}
.st-ok {{ color: var(--accent-2-text); }}
.st-wait {{ color: var(--danger-text); }}
.chain-meta {{ font-size: 12.5px; color: var(--mute); margin-top: 2px; }}
.merchant-box {{
  padding: 14px 16px;
  border-top: 1px solid var(--hair);
  border-left: 3px solid var(--ink);
  background: var(--band);
}}
.merchant-head {{
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 10px;
  margin-bottom: 10px;
  font-size: 13px;
  color: var(--mute);
}}
.merchant-head strong {{ font-size: 14.5px; color: var(--ink); }}
.merchant-grid {{
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 14px 22px;
}}
.merchant-grid ul {{ margin: 0; padding-left: 16px; font-size: 13.2px; line-height: 1.58; color: var(--ink2); }}
.merchant-grid li {{ margin-bottom: 5px; }}
.merchant-grid li:last-child {{ margin-bottom: 0; }}
/* Deep-Dive Opportunity Blueprints */
.opp-article {{ padding: 38px 0; border-top: 2px solid var(--ink); }}
.opp-article:last-child {{ border-bottom: 1px solid var(--hair); }}
.opp-top {{
  display: grid;
  grid-template-columns: 60px minmax(0, 1fr);
  gap: 18px;
  align-items: start;
  margin-bottom: 20px;
}}
.opp-num {{
  font-family: "IBM Plex Mono", monospace;
  font-size: 36px;
  font-weight: 600;
  line-height: 1;
  color: var(--accent-text);
  letter-spacing: -0.03em;
}}
.opp-heading h3 {{ font-size: 22px; line-height: 1.3; margin: 0 0 8px; }}
.opp-signals {{ font-size: 13.5px; color: var(--mute); margin: 0; line-height: 1.55; }}
.opp-metrics {{
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  gap: 14px 18px;
  padding: 15px 0;
  border-top: 1px solid var(--hair);
  border-bottom: 1px solid var(--hair);
  margin-bottom: 24px;
}}
.m-k {{ font-size: 12px; color: var(--mute); margin-bottom: 4px; }}
.m-v {{ font-size: 13.5px; font-weight: 600; color: var(--ink); line-height: 1.4; }}
.opp-body-split {{
  display: grid;
  grid-template-columns: 1.55fr 1fr;
  gap: 34px;
  margin-bottom: 26px;
}}
.opp-body-split p {{ font-size: 15.5px; line-height: 1.72; margin-bottom: 16px; }}
.opp-body-split p:last-child {{ margin-bottom: 0; }}
.cost-list {{ margin: 0; padding-left: 18px; font-size: 14px; color: var(--ink2); line-height: 1.65; }}
.cost-list li {{ margin-bottom: 9px; }}

.ksf-split {{
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 34px;
  padding-top: 20px;
  border-top: 1px solid var(--hair);
}}
.ksf-col {{ border-top: 3px solid var(--accent-2); padding-top: 12px; }}
.ksf-fail {{ border-top-color: var(--danger-text); }}
.ksf-win h4 {{ color: var(--accent-2-text); }}
.ksf-fail h4 {{ color: var(--danger-text); }}
.ksf-col ul {{ margin: 0; padding-left: 18px; font-size: 14.2px; line-height: 1.65; color: var(--ink2); }}
.ksf-col li {{ margin-bottom: 11px; }}
.ksf-col li:last-child {{ margin-bottom: 0; }}

.rej-grid {{
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 24px 38px;
  margin-top: 22px;
  padding-top: 22px;
  border-top: 1px solid var(--hair);
}}
.rej-item {{ padding-bottom: 18px; border-bottom: 1px solid var(--hair-soft); }}
.rej-item h3 {{ font-size: 16.5px; margin-bottom: 6px; }}
.rej-reg {{ font-size: 13px; font-weight: 500; color: var(--accent-2-text); margin-left: 8px; white-space: nowrap; }}
.rej-item p {{ font-size: 14.2px; margin: 0; line-height: 1.6; }}

.src-list {{ margin: 16px 0 0; padding-left: 22px; font-size: 13.8px; line-height: 1.7; color: var(--ink2); }}
.src-list li {{ margin-bottom: 7px; }}
code {{ font-family: "IBM Plex Mono", monospace; font-size: 13px; color: var(--ink); }}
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
.top-nav-brand {{
  font-size: 12px;
  font-weight: 600;
  letter-spacing: 0.06em;
  color: var(--mute);
}}
.top-nav-links {{ display: flex; flex-wrap: wrap; align-items: center; gap: 10px; }}
.top-nav-links span {{ color: var(--hair); }}
.top-nav-links a {{
  color: var(--accent-text);
  text-decoration: none;
  font-weight: 500;
}}
.top-nav-links a:hover {{ text-decoration: underline; }}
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

@media screen and (max-width: 900px) {{
  .kpi-strip {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }}
  .ledger-head {{ display: none; }}
  .ledger-row {{ grid-template-columns: 60px 1fr; gap: 6px 14px; }}
  .c-region {{ grid-column: 2; }}
  .c-title, .c-angle {{ grid-column: 1 / -1; }}
  .opp-metrics {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }}
  .opp-body-split, .ksf-split, .rej-grid, .note-split, .merchant-brief, .gap-split, .merchant-grid {{ grid-template-columns: 1fr; gap: 18px; }}
  .chain-row {{ grid-template-columns: auto auto; }}
  .chain-body {{ grid-column: 1 / -1; }}
}}
@media screen and (max-width: 720px) {{
  .table-wrap {{ overflow-x: auto; }}
}}

@media print {{
  @page {{ size: A4; margin: 12mm 8mm; background: var(--paper, #fff); }}
  :root {{ --pad-x: 4mm; }}
  html, body {{ -webkit-print-color-adjust: exact; print-color-adjust: exact; }}
  body {{ margin: 0 !important; padding: 0 var(--pad-x) !important; }}
  *:not(.img-wrap) {{ overflow: visible !important; }}
  * {{ white-space: normal !important; }}
  section, .sec, .sec-s {{ margin-top: 32px !important; }}
  table {{ display: table !important; width: 100% !important; max-width: 100% !important; table-layout: auto !important; border-collapse: collapse; font-size: 12px; }}
  thead {{ display: table-header-group; }}
  tfoot {{ display: table-row-group; }}
  th, td {{ overflow-wrap: break-word; padding: 6px 8px !important; }}
  img, svg {{ max-width: 100% !important; max-height: 185mm; height: auto; }}
  pre, code {{ white-space: pre-wrap !important; overflow-wrap: break-word; }}
  tr, li, dt, dd, img, svg, figure, blockquote, pre, article, .ledger-row, .opp-metrics, .ksf-split, .kpi-strip, .rej-item, section > div > div, section > div:has(> h2:last-child, > h3:last-child) {{ break-inside: avoid; }}
  h1, h2, h3, h4, h5, h6, dt, :first-child:has(+ h2, + h3, + h4) {{ break-after: avoid; break-inside: avoid; }}
  p {{ orphans: 3; widows: 3; }}
  main > :last-child, section:last-child, ol:last-child, ul:last-child, li:last-child {{ margin-bottom: 0 !important; }}
}}
body {{ overflow-wrap:anywhere; }}
h1 {{ text-wrap:balance; }}
.deck {{ max-width:none; }}
.deck a {{ white-space:nowrap; }}
.compact-chart {{ display:none; list-style:none; margin:0; padding:0; }}
.compact-chart li {{ display:flex; justify-content:space-between; gap:8px; font-size:13px;
  padding:8px 0; border-bottom:1px solid var(--hair-soft); }}
.compact-chart b {{ white-space:nowrap; color:var(--accent-text); }}
@media screen and (max-width:720px) {{
  .chart-scroll svg {{ display:none; }}
  .compact-chart {{ display:block; }}
}}
summary {{ cursor:pointer; padding:20px 0; font-weight:700; border-block:2px solid var(--ink); }}
.stop {{ color:var(--danger-text); }}
.top-nav, .top-nav-links, .gap-head, .industry-head {{ flex-wrap:wrap; }}
@media (max-width:600px) {{
  body {{ padding-top:20px; }}
  .opp-top {{ grid-template-columns:1fr; gap:6px; }}
  .sec {{ margin-top:32px; }}
  .gap-badge, .industry-stat, .rej-reg {{ white-space:normal; }}
}}
</style>
</head>
<body>
<main>
  {top_nav_html}
  <h1>{html.escape(hero_h1)}</h1>
  <p class="deck">{html.escape(now_str)}　·　{len(opportunities)} 条候选　·　{ok_sources}/{total_sources} 路有结果　·　<a href="#sources">查阅信号账本 ↓</a></p>
  {decisions}
  <section class="sec">
    <h2>暂不投入的方向</h2>
    <div class="rej-grid">{''.join(rej_blocks) or "本期无新增否决项。"}</div>
  </section>
  <details id="sources" class="sec">
    <summary>全球信号账本　{len(items)} 条 · 本地首次收录 {insights_payload.get("new_count", 0)} 条</summary>
    <p>采集与筛选口径　{html.escape(source_summary)}。{html.escape(dedup_note)}。</p>
    <p>分数仅用于安排核验顺序。采购、替换和损失线索可进入优先队列，不能据此推断付费概率。空结果包含访问失败或本次无匹配。</p>
    <figure>
      <div class="fig-title">{html.escape(reg_fig_title)}</div>
      <div class="chart-scroll">{svg_reg}</div>
      <figcaption>统计口径：按事件首要影响区域归入互斥分组，各分组条数之和严格等于 {len(items)} 条主线信号。</figcaption>
    </figure>

    <figure>
      <div class="fig-title">{html.escape(ind_fig_title)}</div>
      <div class="chart-scroll">{svg_ind}</div>
      <figcaption>统计口径：按标题与来源识别意向，线索分达到 50 优先核验。各行业均分不代表市场规模。</figcaption>
    </figure>

    {''.join(industry_blocks)}
    {x_notes_html or "<p>本期未载入 X 延迟快照。</p>"}
  </details>

  <footer id="legal-notice" class="site-footer">
    <p><strong>&copy; 2026 changxing.ai · All Rights Reserved.</strong> 本站原创中文导读、评分框架、排版与商业洞察均保留所有权利，未经书面许可禁止商业使用、批量抓取或二次分发；所引用的第三方标题、商标、来源名称与外部链接版权归原作者或原平台所有，仅作事实索引与研究参考。</p>
    <p>本报告按“原样（AS IS）”提供，不作准确性、完整性或不侵权担保，亦不构成投资、法律、财务或商业收益建议。如需更正或下架任何引用条目，请联系 <a href="mailto:canking666@gmail.com">canking666@gmail.com</a> · <a href="https://github.com/CankingApp/news/blob/main/LICENSE" target="_blank" rel="noopener noreferrer">权利声明（LICENSE）</a> · <a href="https://github.com/CankingApp/news/blob/main/DISCLAIMER.md" target="_blank" rel="noopener noreferrer">免责与下架说明（DISCLAIMER）</a></p>
  </footer>
</main>
</body>
</html>
"""
