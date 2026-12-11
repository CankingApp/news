"""Static zero-JS Utilitarian HTML brief and inline SVG chart renderer."""

from __future__ import annotations

import html
from collections import Counter
from typing import Any, Dict, List, Optional

from .config import SignalItem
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
        + "</svg>"
    )


def build_svg_matrix_chart(opportunities: List[Dict[str, Any]]) -> str:
    width, height = 720, 420
    left, right, top, bottom = 78, 36, 44, 62
    pw = width - left - right
    ph = height - top - bottom
    mid_x = left + pw * 0.5
    mid_y = top + ph * 0.5

    def sx(val: float) -> float:
        return left + ((max(1.0, min(10.0, val)) - 1.0) / 9.0) * pw

    def sy(val: float) -> float:
        return top + ph - ((max(1.0, min(10.0, val)) - 1.0) / 9.0) * ph

    elems = [
        f'<rect x="{left}" y="{top}" width="{pw * 0.5:.1f}" height="{ph * 0.5:.1f}" fill="#DBEAFE" opacity="0.45" />',
        f'<rect x="{left}" y="{top}" width="{pw}" height="{ph}" fill="none" stroke="var(--hair)" stroke-width="1" />',
        f'<line x1="{mid_x:.1f}" y1="{top}" x2="{mid_x:.1f}" y2="{top + ph}" stroke="#94A3B8" stroke-width="1" stroke-dasharray="4 4" />',
        f'<line x1="{left}" y1="{mid_y:.1f}" x2="{left + pw}" y2="{mid_y:.1f}" stroke="#94A3B8" stroke-width="1" stroke-dasharray="4 4" />',
        f'<text x="{left + 12}" y="{top + 20}" class="quad-hi">OPC 黄金切入区（低门槛 · 快变现）</text>',
        f'<text x="{left + pw - 12}" y="{top + 20}" text-anchor="end" class="quad-lbl">高价值深水区（高门槛 · 高复购）</text>',
        f'<text x="{left + 12}" y="{top + ph - 12}" class="quad-lbl">轻试水 / 引流区（低门槛 · 慢变现）</text>',
        f'<text x="{left + pw - 12}" y="{top + ph - 12}" text-anchor="end" class="quad-lbl">谨慎规避区（重投入 · 周期长）</text>',
        f'<text x="{left + pw / 2:.1f}" y="{height - 16}" text-anchor="middle" class="svg-axis">综合执行难度（技术 + 获客 + 合规，越往右越难 →）</text>',
        f'<text x="24" y="{top + ph / 2:.1f}" text-anchor="middle" transform="rotate(-90 24 {top + ph / 2:.1f})" class="svg-axis">变现速度与毛利潜力（越高越优 →）</text>',
        f'<text x="{left}" y="{top + ph + 20}" text-anchor="middle" class="svg-tick">1 低</text>',
        f'<text x="{mid_x:.1f}" y="{top + ph + 20}" text-anchor="middle" class="svg-tick">5.5 中</text>',
        f'<text x="{left + pw}" y="{top + ph + 20}" text-anchor="middle" class="svg-tick">10 高</text>',
        f'<text x="{left - 12}" y="{top + ph + 4}" text-anchor="end" class="svg-tick">1</text>',
        f'<text x="{left - 12}" y="{mid_y + 4:.1f}" text-anchor="end" class="svg-tick">5.5</text>',
        f'<text x="{left - 12}" y="{top + 8}" text-anchor="end" class="svg-tick">10</text>',
    ]

    for idx, opp in enumerate(opportunities):
        cx = sx(float(opp.get("difficulty_x", 5)))
        cy = sy(float(opp.get("margin_speed_y", 5)))
        dx = float(opp.get("label_dx", 15))
        dy = float(opp.get("label_dy", 4))
        anchor = opp.get("label_anchor", "start")
        col = opp.get("color_token", "var(--accent)")
        plot_lbl = html.escape(f"0{idx + 1} {opp.get('plot_label', opp['short_label'])}")
        tip = html.escape(
            f"0{idx + 1} {opp['title']}｜难度 {opp['difficulty_x']}/10，潜力 {opp['margin_speed_y']}/10｜启动 {opp['startup_range']}"
        )
        elems.append(
            f'<g class="pt">'
            f"<title>{tip}</title>"
            f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="11" fill="{col}" stroke="#FFFFFF" stroke-width="2" />'
            f'<text x="{cx:.1f}" y="{cy + 4:.1f}" text-anchor="middle" class="pt-num">{idx + 1}</text>'
            f'<text x="{cx + dx:.1f}" y="{cy + dy:.1f}" text-anchor="{anchor}" class="pt-label">{plot_lbl}</text>'
            f"</g>"
        )

    return (
        f'<svg viewBox="0 0 {width} {height}" width="100%" role="img" aria-label="OPC 跨区域候选商机四象限矩阵">'
        + "".join(elems)
        + "</svg>"
    )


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
                raw_sum = it.get("note_summary", "").strip()
                short_cue = html.escape((raw_sum[:110].rstrip() + "…") if len(raw_sum) > 110 else raw_sum)
                title_block = f'<div class="title-zh"><a href="{safe_url}" target="_blank" rel="noopener noreferrer" class="title-main-link">{short_cue}</a></div>'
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
        f"<div>商业分</div><div>状态 / 来源</div><div>{'原创中文导读与原帖链接' if public_mode else '官方注释摘要与原帖链接（含中文导读）'}</div><div>命中争议类型</div>"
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
            badge = '<span class="gap-badge gap-bi mono">双向信息差 · 已交叉</span>'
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
            c_rows.append(
                '<li class="chain-row">'
                f'<span class="chain-step mono">{step}</span>'
                f'<span class="chain-st {st_cls} mono">{st_lbl}</span>'
                f'<div class="chain-body"><div>{claim}</div>{meta_html}</div>'
                '</li>'
            )
        if c_rows:
            parts.append('<div class="chain-wrap"><h5>无假设因果逻辑链（逐环标明证实状态）</h5><ol class="chain-list">' + "".join(c_rows) + '</ol></div>')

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

    high_cnt = sum(1 for x in items if x.commercial_score >= 25)
    ok_sources = sum(1 for v in source_status.values() if v > 0)
    total_sources = len(source_status) if source_status else len(SOURCE_CONFIG)
    pain_and_issue_cnt = len(by_industry.get("社区直白痛点（Reddit / V2EX / HN）", [])) + len(
        by_industry.get("开源生态真实 Issues（GitHub）", [])
    )
    embedded_x_cnt = sum(len(x.referenced_x_urls) for x in items)
    x_cn_uniq = int((x_digest or {}).get("unique_tweets", 0))

    top_avg_ind = max(ordered_industries, key=lambda k: ind_avg[k]) if ordered_industries else ""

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
    svg_mat = build_svg_matrix_chart(opportunities)

    non_us = sum(v for k, v in reg_counts.items() if k != "美国 / 北美")
    non_us_pct = round(non_us / len(items) * 100) if items else 0
    us_pct = 100 - non_us_pct

    reg_fig_title = f"扩充开源 Issues 与专家源后，非美/跨国区域信号占比保持 {non_us_pct}%（美国 / 北美占 {us_pct}%）"
    ind_fig_title = f"{top_avg_ind}单条均分最高（{ind_avg[top_avg_ind]:.1f} 分），全库高潜信号共 {high_cnt} 条"
    hero_h1 = insights_payload.get(
        "headline",
        f"27 路多语种雷达 + 延迟 X 争议扫描：{len(items)} 条主线信号提炼出 {len(opportunities)} 个 OPC 商机",
    )

    ok_list = [f"{k}({v})" for k, v in source_status.items() if v > 0]
    fail_list = [k for k, v in source_status.items() if v == 0]
    source_summary = "、".join(ok_list) if ok_list else "已从本地多语种快照加载"
    if fail_list:
        source_summary += f"；本次跳过/超时：{'、'.join(fail_list)}"
    dedup_note = f"跨媒体事件去重已折叠 {folded_count} 条重复或转载条目"
    if embedded_x_cnt:
        dedup_note += f"，并从专家 Atom / 摘要正文中顺藤摸瓜提取出 {embedded_x_cnt} 条公开 X 原帖引用"

    industry_blocks = []
    for ind in ordered_industries:
        ind_items = sorted(by_industry[ind], key=lambda x: (x.commercial_score, x.raw_score), reverse=True)
        hi_in = sum(1 for x in ind_items if x.commercial_score >= 25)
        rows_html = []
        for it in ind_items:
            safe_url = html.escape(it.url, quote=True)
            safe_orig = html.escape(it.title)
            safe_zh = html.escape(it.title_zh) if it.title_zh else ""
            safe_reg = html.escape(it.region)
            safe_src = html.escape(it.source)
            safe_pub = html.escape(it.published_at)
            safe_angle = html.escape(it.opc_angle)
            score_cls = "score-hi" if it.commercial_score >= 25 else "score-lo"
            meta_parts = [safe_pub]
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
            f'<span class="industry-stat">{len(ind_items)} 条 · 高潜 {hi_in} 条 · 均分 {ind_avg[ind]:.1f}</span>'
            f"</div>"
            f'<div class="ledger">'
            f'<div class="ledger-head">'
            f"<div>商业分</div><div>国家 / 地区与来源</div><div>热点事件 / Issue / 痛点原帖（含中文导读）</div><div>OPC 切入方向</div>"
            f"</div>"
            f"{''.join(rows_html)}"
            f"</div>"
            f"</div>"
        )

    merchant_brief_html = render_merchant_brief(insights_payload.get("merchant_brief"))
    x_notes_html = render_x_notes_section(x_digest, enrich_map or {}, public_mode=public_mode)
    if nav_mode == "latest":
        nav_links = '<a href="./archive/">历史归档</a><span>·</span><a href="#legal-notice">版权与免责</a>'
    elif nav_mode == "archive":
        nav_links = '<a href="../">← 返回最新一期</a><span>·</span><a href="./">全部归档</a><span>·</span><a href="#legal-notice">版权与免责</a>'
    else:
        nav_links = '<a href="#legal-notice">版权与免责</a>'
    top_nav_html = (
        '<nav class="top-nav" aria-label="页面导航">'
        '<span class="top-nav-brand mono">OPC GLOBAL RADAR · v0.6</span>'
        f'<div class="top-nav-links">{nav_links}</div>'
        '</nav>'
    )

    comp_rows = []
    for idx, opp in enumerate(opportunities, 1):
        comp_rows.append(
            f"<tr>"
            f'<td><strong>0{idx} {html.escape(opp["short_label"])}</strong><div class="sub-meta">{html.escape(opp["priority"])}</div></td>'
            f'<td>{html.escape(opp["target_region"])}</td>'
            f'<td class="num-cell">{html.escape(opp["startup_range"].split("（")[0])}<div class="sub-meta">月运维 {html.escape(opp["monthly_range"].split("（")[0])}</div></td>'
            f'<td class="num-cell">技 {html.escape(opp["tech_num"])} · 客 {html.escape(opp["gtm_num"])} · 规 {html.escape(opp["comp_num"])}</td>'
            f'<td class="num-cell">{html.escape(opp["time_to_mvp"])}<div class="sub-meta">回本 {html.escape(opp["payback_short"])}</div></td>'
            f"</tr>"
        )

    deep_blocks = []
    source_registry: List[Tuple[str, str, str]] = []
    seen_ref_urls = set()
    for idx, opp in enumerate(opportunities, 1):
        sig_links = []
        for s in opp.get("signals", []):
            sig_links.append(
                f'<a href="{html.escape(s["url"], quote=True)}" target="_blank" rel="noopener noreferrer">{html.escape(s["title"])}</a>'
                f'（{html.escape(s["region"])}）'
            )
            if s["url"] not in seen_ref_urls:
                seen_ref_urls.add(s["url"])
                source_registry.append((s["title"], s["url"], s["region"]))
        logic_html = render_logic_chain_block(opp)
        cost_lis = "".join(f"<li>{html.escape(c)}</li>" for c in opp.get("cost_breakdown", []))
        ksf_lis = "".join(f"<li>{html.escape(k)}</li>" for k in opp.get("ksf", []))
        fail_lis = "".join(f"<li>{html.escape(f)}</li>" for f in opp.get("failure_modes", []))
        deep_blocks.append(
            f'<article class="opp-article">'
            f'<div class="opp-top">'
            f'<div class="opp-num">0{idx}</div>'
            f'<div class="opp-heading">'
            f'<h3>{html.escape(opp["title"])}</h3>'
            f'<p class="opp-signals">触发信号：{"；".join(sig_links)}</p>'
            f"</div>"
            f"</div>"
            f'<div class="opp-metrics">'
            f'<div><div class="m-k">优先国家 / 地区</div><div class="m-v">{html.escape(opp["target_region"])}</div></div>'
            f'<div><div class="m-k">启动成本预估</div><div class="m-v mono">{html.escape(opp["startup_range"])}</div></div>'
            f'<div><div class="m-k">月运维成本预估</div><div class="m-v mono">{html.escape(opp["monthly_range"])}</div></div>'
            f'<div><div class="m-k">三维难度（5分制）</div><div class="m-v">技术 {html.escape(opp["tech_num"])} / 获客 {html.escape(opp["gtm_num"])} / 合规 {html.escape(opp["comp_num"])}</div></div>'
            f'<div><div class="m-k">MVP 与回本估算</div><div class="m-v">{html.escape(opp["time_to_mvp"])} · {html.escape(opp["payback_est"])}</div></div>'
            f"</div>"
            f"{logic_html}"
            f'<div class="opp-body-split">'
            f"<div>"
            f"<h4>深度商业逻辑与 OPC 盈利依据</h4>"
            f'<p>{html.escape(opp["business_logic"])}</p>'
            f"<h4>MVP 形态、定价梯度与冷启动路径</h4>"
            f'<p>{html.escape(opp["mvp_and_gtm"])}</p>'
            f"</div>"
            f"<div>"
            f"<h4>成本结构拆解（独立开发常规估算）</h4>"
            f'<ul class="cost-list">{cost_lis}</ul>'
            f"</div>"
            f"</div>"
            f'<div class="ksf-split">'
            f'<div class="ksf-col ksf-win">'
            f"<h4>成功关键（KSF · 必须做对的细节）</h4>"
            f"<ul>{ksf_lis}</ul>"
            f"</div>"
            f'<div class="ksf-col ksf-fail">'
            f"<h4>失败致命坑（最易踩雷与规避动作）</h4>"
            f"<ul>{fail_lis}</ul>"
            f"</div>"
            f"</div>"
            f"</article>"
        )

    rej_blocks = [
        f'<div class="rej-item">'
        f'<h3>{html.escape(r["topic"])} <span class="rej-reg">{html.escape(r["region"])}</span></h3>'
        f'<p>{html.escape(r["reason"])}</p>'
        f"</div>"
        for r in rejected
    ]

    src_lis = "".join(
        f'<li><a href="{html.escape(u, quote=True)}" target="_blank" rel="noopener noreferrer">{html.escape(t)}</a> — 地区：{html.escape(reg)}</li>'
        for t, u, reg in source_registry
    )

    kpi4_label = "延迟 X 命中争议帖" if x_cn_uniq else "高潜商业信号"
    kpi4_val = f"{x_cn_uniq:,} 帖" if x_cn_uniq else f"{high_cnt} 条"
    kpi4_note = f"官方 Community Notes T+48h 快照" if x_cn_uniq else "启发式打分 ≥ 25 分"

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<meta name="robots" content="noindex, nofollow" />
<meta name="referrer" content="no-referrer" />
<title>全球多语种热点与 OPC 商业洞察日报 v0.6 · {html.escape(now_str)}</title>
<link rel="preconnect" href="https://fonts.googleapis.com" />
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />
<link href="https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:wght@400;500;600&family=Inter:wght@400;500;600;700&family=Noto+Sans+SC:wght@400;500;700&display=swap" rel="stylesheet" />
<style>
/* Utilitarian · Multilingual Global OPC Decision Brief v0.5 · Compact Answer-First Hero · Hero -> Regional Balance SVG (Teal) -> Industry/Issues/Community Bar SVG (Cobalt) -> Part 1 Seven-Category Open Grid Ledgers + Delayed X Community Notes T+48h Strip -> Part 2 Full-Bleed Band (2x2 Matrix SVG + 1 Open Comparison Table + Deep-Dive Cross-Regional Blueprints) -> Kill-Gate Rejections -> Sources & Feed Health · Inter + Noto Sans SC + IBM Plex Mono · Crisp White (#FFFFFF) + Cool Slate Band (#F4F6F9) + Cobalt (#1D4ED8/#1E3A8A) + Teal (#0F766E/#115E59) + Crimson (#7F1D1D) · 0px Radius · 0 Cards · 1 Table · 3 Inline SVGs */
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
</style>
</head>
<body>
<main>
  {top_nav_html}
  <h1>{html.escape(hero_h1)}</h1>
  <p class="deck">采集快照：{html.escape(now_str)}。v0.6 已将追踪名单抽离为可随时增删的 <code>opc_watchlist.json</code>，并发连通 {ok_sources}/{total_sources} 路公开信源：在原有中/欧/日/韩与 Reddit / Ask HN 痛点社区基础上，将 GitHub Issues 扩充为跨 AI 与非 AI B2B 的 8 个高付费意愿仓库（n8n / Dify / Ollama / Claude Code / Open WebUI / Twenty CRM / Documenso / Invoice Ninja，自动过滤 PR 与文档错字），专家原生 Atom/RSS 扩充至 9 路（覆盖 AI 工程、X 精选、SaaS 定价、研发采购、平台战略、支付安全与中文周刊），并继续执行两级跨媒体事件去重。同时解耦接入独立批处理脚本产出的官方 X Community Notes（T+48h）延迟争议快照（商业费用与周期均为独立开发常规估算）。</p>

  <div class="kpi-strip">
    <div>
      <div class="kpi-label">主线去重信号</div>
      <div class="kpi-val">{len(items)} 条</div>
      <div class="kpi-note">连通 {ok_sources}/{total_sources} 源 · 折叠 {folded_count} 条重复</div>
    </div>
    <div>
      <div class="kpi-label">一手痛点与 Issues</div>
      <div class="kpi-val">{pain_and_issue_cnt} 条</div>
      <div class="kpi-note">Reddit + V2EX + Ask HN + GitHub</div>
    </div>
    <div>
      <div class="kpi-label">非美/跨国占比</div>
      <div class="kpi-val">{non_us_pct}%</div>
      <div class="kpi-note">中 / 欧 / 日 / 韩 / 开源生态均衡</div>
    </div>
    <div>
      <div class="kpi-label">{html.escape(kpi4_label)}</div>
      <div class="kpi-val">{html.escape(kpi4_val)}</div>
      <div class="kpi-note">{html.escape(kpi4_note)}</div>
    </div>
  </div>

  <section class="sec">
    <h2>全球区域分布、开源 Issues 与多源信号账本</h2>
    <p class="measure">将「新闻宏观变化（Japan Times / DW / BBC / 36氪）」「社区直白吐槽（Reddit / V2EX / Ask HN）」「开源工程断点（GitHub Issues）」「专家人工降噪（Simon Willison / Latent Space / Techmeme）」与「全站延迟打假（X Community Notes）」分层并置后，可以交叉核验一个痛点是否真实跨平台、跨语种存在。</p>

    <figure>
      <div class="fig-title">{html.escape(reg_fig_title)}</div>
      {svg_reg}
      <figcaption>统计口径：按事件首要影响区域归入互斥分组，各分组条数之和严格等于 {len(items)} 条主线信号。</figcaption>
    </figure>

    <figure>
      <div class="fig-title">{html.escape(ind_fig_title)}</div>
      {svg_ind}
      <figcaption>统计口径：采用中/英/日/韩四语种统一启发式规则打分（满分 100，含开源部署/集成故障加权，并过滤纯文档与错字 Issue）。</figcaption>
    </figure>

    <div class="note-split">
      <h3>本次 {total_sources} 路信源连通与去重明细</h3>
      <p>{html.escape(source_summary)}。{html.escape(dedup_note)}。GitHub Issues 默认免 Key 拉取（设置环境变量 <code>GITHUB_TOKEN</code> 可提升限额）；Reddit 通过免 Key 的 Arctic Shift 接口拉取并支持 Google News RSS 降级。</p>
    </div>

    {''.join(industry_blocks)}
    {x_notes_html}
  </section>

  <section class="sec band">
    <h2>跨区域 OPC 深度商业洞察与可执行拆解</h2>
    {merchant_brief_html}
    <p class="measure">以下 {len(opportunities)} 个候选方向结合了社区直白痛点、GitHub 真实部署断点、多国监管动态与专家/延迟 X 争议线索，按执行难度与首单变现速度排序拆解。</p>

    <figure>
      <div class="fig-title">{html.escape(insights_payload.get("matrix_title", "轻量化痛点工具、开源封装与合规插件落入 OPC 黄金切入区"))}</div>
      {svg_mat}
      <figcaption>坐标说明：横轴为技术、获客与合规三项综合难度（1–10，越低越适合 1 人独立跑通）；纵轴为首单变现速度与毛利潜力（1–10）。悬停圆点查看摘要。</figcaption>
    </figure>

    <div class="table-wrap">
      <table>
        <thead>
          <tr>
            <th>候选项目方向与优先级</th>
            <th>首发国家 / 地区</th>
            <th>启动与月运维预估</th>
            <th>三维难度（5分制）</th>
            <th>MVP 与回本估算</th>
          </tr>
        </thead>
        <tbody>
          {''.join(comp_rows)}
        </tbody>
      </table>
    </div>

    {''.join(deep_blocks)}
  </section>

  <section class="sec">
    <h2>被一票否决的高热度信号（Kill-Gate 复盘）</h2>
    <p class="measure">以下高热话题虽保留在上方数据账本中，但不建议一人公司直接投入开发：</p>
    <div class="rej-grid">
      {''.join(rej_blocks)}
    </div>
  </section>

  <section class="sec">
    <h2>核心参考信源与运行命令</h2>
    <p class="measure">日常轻量更新运行 <code>python3 opc_radar_demo.py</code>（秒级拉取全部 {total_sources} 路启用信源）；离线延迟 X 批处理运行 <code>python3 x_community_notes_radar.py --hours 72 --top 20</code>（可选加 <code>--join-status</code> 与 <code>--oembed-top 5</code>）；重渲染快照运行 <code>python3 opc_radar_demo.py --from-cache</code>。</p>
    <ol class="src-list">
      {src_lis}
    </ol>
  </section>

  <footer id="legal-notice" class="site-footer">
    <p><strong>&copy; 2026 changxing.ai · All Rights Reserved.</strong> 本站原创中文导读、评分框架、排版与商业洞察均保留所有权利，未经书面许可禁止商业使用、批量抓取或二次分发；所引用的第三方标题、商标、来源名称与外部链接版权归原作者或原平台所有，仅作事实索引与研究参考。</p>
    <p>本报告按“原样（AS IS）”提供，不作准确性、完整性或不侵权担保，亦不构成投资、法律、财务或商业收益建议。如需更正或下架任何引用条目，请联系 <a href="mailto:canking666@gmail.com">canking666@gmail.com</a> · <a href="https://github.com/CankingApp/news/blob/main/LICENSE" target="_blank" rel="noopener noreferrer">权利声明（LICENSE）</a> · <a href="https://github.com/CankingApp/news/blob/main/DISCLAIMER.md" target="_blank" rel="noopener noreferrer">免责与下架说明（DISCLAIMER）</a></p>
  </footer>
</main>
</body>
</html>
"""
