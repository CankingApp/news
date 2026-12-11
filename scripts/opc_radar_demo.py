#!/usr/bin/env python3
"""OPC Global Multilingual Hotspot & Demand Radar (v0.6 · 37 active sources).

Thin, backward-compatible CLI entrypoint backed by the pure-stdlib ``opc_radar`` package:
- Combines 20 embedded regional/community base feeds with active GitHub Issues (8 enabled,
  4 standby) and expert Atom/RSS feeds (9 enabled) from ``config/opc_watchlist.json``.
- Scores multilingual signals (ZH/EN/JA/KO), applies 2-stage cross-outlet event deduplication,
  and resolves ``opc_signal_enrich_global.json`` by canonical URL first (with exact and
  whitespace-normalized title fallbacks, plus ``cn:<note_id>`` for X Community Notes).
- Optionally ingests ``x_community_notes_digest.json`` produced independently by
  ``x_community_notes_radar.py`` (official T+48h public cumulative TSV snapshot).
- Renders a static, zero-JS editorial HTML brief (``opc_daily_report.html``) and, when
  ``--publish-dir`` is passed, emits a public-safe GitHub Pages bundle (``index.html``,
  ``archive/YYYY-MM-DD.html``, ``archive/index.html``, ``archive/manifest.json``,
  ``.nojekyll``, and ``robots.txt``) with ``public_mode=True`` enforced.

Examples:
  OPC_OUT_DIR=data python3 scripts/opc_radar_demo.py --watchlist config/opc_watchlist.json
  OPC_OUT_DIR=data python3 scripts/opc_radar_demo.py --from-cache --publish-dir docs
  python3 scripts/opc_radar_demo.py --self-test
"""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import os
import sys
from collections import Counter
from dataclasses import asdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

_SCRIPT_DIR = str(Path(__file__).resolve().parent)
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)

from opc_radar import (  # noqa: E402,F401
    EN_STOPWORDS,
    PAIN_AND_BIZ_RULES,
    PUBLISHER_SUFFIX_RE,
    REGION_RULES,
    SOURCE_CONFIG,
    TIMEOUT,
    TRACKING_PARAMS,
    USER_AGENT,
    X_STATUS_RE,
    SignalItem,
    build_enrich_index,
    build_svg_bar_chart,
    build_svg_matrix_chart,
    canonicalize_url,
    clean_text,
    detect_region,
    dispatch_source,
    enrich_and_score,
    extract_edition_date,
    fetch_github_issues,
    fetch_hn,
    fetch_reddit_arctic,
    fetch_rss_any,
    fetch_v2ex,
    http_get,
    is_same_event,
    load_sources,
    lookup_enrich,
    publish_static_site,
    render_archive_index,
    render_html_report,
    render_logic_chain_block,
    render_merchant_brief,
    render_x_notes_section,
    score_for_opc,
    strip_tag,
    title_tokens,
)


def run_self_test() -> None:
    """Runs offline unit tests for enrich lookup precedence, dedup guards, dates, and public mode."""
    enrich_map = {
        "https://www.Example.com/post?utm_source=hn&ref=front": {
            "title_zh": "按规范化 URL 优先命中",
            "region": "全球 / 测试",
        },
        "url:example.org/item/42": {"title_zh": "按 url: 前缀命中"},
        "Original   Title With  Spaces": {"title_zh": "按清洗后标题回退命中"},
        "Same Title Both": {"title_zh": "标题命中（应被 URL 覆盖）", "region": "仅标题提供的区域"},
        "https://example.com/both?utm_campaign=x": {"title_zh": "URL 覆盖标题"},
        "cn:9001": {"title_zh": "原创中文社区注释导读"},
        "https://twitter.com/i/status/9002": {"title_zh": "按推文规范链接回退命中"},
    }
    idx = build_enrich_index(enrich_map)
    assert lookup_enrich(idx, url="http://example.com/post/", title="Changed title")["title_zh"] == "按规范化 URL 优先命中"
    assert lookup_enrich(idx, url="https://www.example.org/item/42/", title="Other")["title_zh"] == "按 url: 前缀命中"
    assert lookup_enrich(idx, url="https://unmatched.test/a", title="Original Title With Spaces")["title_zh"] == "按清洗后标题回退命中"
    merged = lookup_enrich(idx, url="http://www.example.com/both", title="Same Title Both")
    assert merged["title_zh"] == "URL 覆盖标题" and merged["region"] == "仅标题提供的区域"
    assert lookup_enrich(idx, url="https://twitter.com/i/status/9001", note_id="9001")["title_zh"] == "原创中文社区注释导读"
    assert lookup_enrich(idx, url="http://www.twitter.com/i/status/9002?utm_source=share", note_id="9999")["title_zh"] == "按推文规范链接回退命中"

    # Cross-outlet fold vs same-GitHub-repo non-collapse guard
    rows = [
        {"source": "Hacker News", "industry": "科技", "lang": "en", "title": "Anthropic launches billing guard for enterprise teams", "url": "https://a.test/1?utm_source=x", "raw_score": 120},
        {"source": "GeekNews (KR)", "industry": "科技", "lang": "en", "title": "Anthropic launches billing guard for enterprise teams", "url": "https://b.test/2", "raw_score": 40},
        {"source": "GitHub · demo", "industry": "开源", "lang": "en", "title": "Docker auth token refresh fails silently on macOS startup", "url": "https://github.com/o/r/issues/1", "raw_score": 15},
        {"source": "GitHub · demo", "industry": "开源", "lang": "en", "title": "Docker auth token refresh fails silently on macOS reboot", "url": "https://github.com/o/r/issues/2", "raw_score": 12},
    ]
    items, folded, _ = enrich_and_score(rows, {})
    assert folded == 1 and len(items) == 3, f"Unexpected dedup result: folded={folded}, len={len(items)}"
    assert extract_edition_date("2025-07-04 02:00 MST（UTC-7 · 09:00 UTC）") == "2025-07-04"

    # Public mode omits long verbatim third-party Community Notes text when cn:<id> digest exists
    secret_verbatim = "LONG_VERBATIM_THIRD_PARTY_NOTE_BODY_SHOULD_NOT_APPEAR"
    html_pub = render_x_notes_section(
        {
            "snapshot_date": "2026-12-11",
            "max_ts_utc": "2026-12-09 00:00 UTC",
            "window_hours": 72,
            "total_rows_scanned": 10,
            "window_rows": 5,
            "unique_tweets": 1,
            "items": [{
                "note_id": "9001",
                "tweet_id": "9001",
                "tweet_url": "https://twitter.com/i/status/9001",
                "created_at_utc": "2026-12-09 00:00 UTC",
                "current_status": "CURRENTLY_RATED_HELPFUL",
                "matched_topics": ["定价"],
                "note_summary": secret_verbatim,
                "notes_on_tweet": 2,
                "opc_score": 80,
            }],
        },
        enrich_map,
        public_mode=True,
    )
    assert "原创中文社区注释导读" in html_pub and secret_verbatim not in html_pub

    assert asdict(items[0])["source"] == items[0].source
    # Trade / customs scoring rule and zero-assumption logic-chain renderer checks
    t_score, _, _ = score_for_opc("EU customs tariff and XRechnung e-invoicing hit cross-border suppliers")
    assert t_score >= 36, f"expected trade signal boost, got {t_score}"
    zh_score, _, _ = score_for_opc("对欧外贸清关与海外仓退货率上升引发卖家换货代")
    assert zh_score >= 36, f"expected ZH trade signal boost, got {zh_score}"
    mb_html = render_merchant_brief({"do_watch": ["核实工厂 MOQ"], "dont_buy": ["勿提前锁年付"]})
    assert "核实工厂 MOQ" in mb_html and "勿提前锁年付" in mb_html
    lc_html = render_logic_chain_block({
        "gap_type": "one_sided_pending",
        "info_gap": "仅见海外侧报错，待补中国侧核验",
        "trade_mechanism": "对欧 B2B 单证校验",
        "evidence_chain": [
            {"step": "1. 事实", "status": "verified", "claim": "公开 Issue 报错", "source_or_check": "#101"},
            {"step": "2. 需求", "status": "unverified", "claim": "出口商痛点普遍度", "source_or_check": "访谈 5 家"},
        ],
        "merchant_verdict": {"stance": "先核验再掏钱", "verify_before_spend": ["先访谈"], "dont_spend_on": ["别囤货"], "cashflow_risks": ["上游修复"]},
    })
    assert "单侧线索 · 待补对侧验证" in lc_html and "已证实" in lc_html and "待验证" in lc_html and "先核验再掏钱" in lc_html
    assert render_logic_chain_block({}) == "" and render_merchant_brief(None) == ""
    wl = load_sources(Path("."))
    assert len(wl) >= 20, f"expected >= 20 sources, got {len(wl)}"
    print(f"OPC-RADAR SELF-TEST PASSED: enrich lookup, dedup ({len(items)} kept/{folded} folded), date parse, public mode OK.")


def main() -> None:
    parser = argparse.ArgumentParser(description="OPC Global Multilingual Hotspot & Demand Radar v0.6")
    parser.add_argument("--from-cache", action="store_true", help="Re-score, re-cluster, and render from existing opc_signals_global.json")
    parser.add_argument("--watchlist", type=Path, default=None, help="Path to opc_watchlist.json")
    parser.add_argument("--public-mode", action="store_true", help="Omit long verbatim third-party Community Notes text when Chinese digest exists")
    parser.add_argument("--publish-dir", type=Path, default=None, help="Publish static GitHub Pages bundle (index.html, archive/, .nojekyll, robots.txt)")
    parser.add_argument("--edition-date", default=None, help="Override archive date YYYY-MM-DD")
    parser.add_argument("--self-test", action="store_true", help="Run offline unit tests and exit")
    args = parser.parse_args()

    if args.self_test:
        run_self_test()
        return

    out_dir = Path(os.environ.get("OPC_OUT_DIR", "."))
    out_dir.mkdir(parents=True, exist_ok=True)
    snap_path = out_dir / "opc_signals_global.json"
    status_path = out_dir / "opc_source_status.json"

    if args.from_cache and snap_path.exists():
        print(f"Loading cached global snapshot from {snap_path}...")
        payload = json.loads(snap_path.read_text(encoding="utf-8"))
        raw_rows = payload if isinstance(payload, list) else payload.get("items", [])
        now_str = payload.get("captured_at", "2026-12-11 UTC") if isinstance(payload, dict) else "2026-12-11 UTC"
        prev_folded = int(payload.get("folded_duplicates", 0)) if isinstance(payload, dict) else 0
        source_status = json.loads(status_path.read_text(encoding="utf-8")) if status_path.exists() else {}
    else:
        active_sources = load_sources(out_dir, args.watchlist)
        print(f"Concurrently fetching {len(active_sources)} global multilingual, GitHub Issues & expert sources...")
        raw_rows = []
        source_status = {}
        with concurrent.futures.ThreadPoolExecutor(max_workers=10) as ex:
            for name, ok, rows in ex.map(dispatch_source, active_sources):
                source_status[name] = len(rows)
                raw_rows.extend(rows)
                state = "OK  " if ok else "SKIP"
                print(f"  [{state}] {name:24s} -> {len(rows)} items")
        now_utc = datetime.now(timezone.utc)
        tz_offset_h = float(os.environ.get("OPC_TZ_OFFSET", "-7"))
        tz_label = os.environ.get("OPC_TZ_LABEL", "MST")
        sign = "+" if tz_offset_h >= 0 else "-"
        off_str = f"UTC{sign}{int(abs(tz_offset_h))}" if tz_offset_h.is_integer() else f"UTC{sign}{abs(tz_offset_h):g}"
        local_dt = now_utc + timedelta(hours=tz_offset_h)
        now_str = f"{local_dt.strftime('%Y-%m-%d %H:%M')} {tz_label}（{off_str} · {now_utc.strftime('%H:%M UTC')}）"
        prev_folded = 0
        status_path.write_text(json.dumps(source_status, ensure_ascii=False, indent=2), encoding="utf-8")

    enrich_path = out_dir / "opc_signal_enrich_global.json"
    enrich_map = json.loads(enrich_path.read_text(encoding="utf-8")) if enrich_path.exists() else {}

    items, folded_now, clusters = enrich_and_score(raw_rows, enrich_map)
    folded_total = prev_folded + folded_now if args.from_cache else folded_now
    snap_path.write_text(
        json.dumps(
            {
                "version": "0.6",
                "captured_at": now_str,
                "folded_duplicates": folded_total,
                "dedup_clusters": clusters,
                "items": [asdict(x) for x in items],
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    x_digest_path = out_dir / "x_community_notes_digest.json"
    x_digest = json.loads(x_digest_path.read_text(encoding="utf-8")) if x_digest_path.exists() else None

    insights_path = out_dir / "opc_insights_global.json"
    insights_payload = (
        json.loads(insights_path.read_text(encoding="utf-8"))
        if insights_path.exists()
        else {"opportunities": [], "rejected": []}
    )

    html_out = render_html_report(
        items,
        source_status,
        insights_payload,
        now_str,
        folded_count=folded_total,
        x_digest=x_digest,
        enrich_map=enrich_map,
        public_mode=args.public_mode,
        nav_mode="standalone",
    )
    html_path = out_dir / "opc_daily_report.html"
    html_path.write_text(html_out, encoding="utf-8")

    if args.publish_dir is not None:
        edition_date = args.edition_date or extract_edition_date(now_str)
        latest_html = render_html_report(
            items,
            source_status,
            insights_payload,
            now_str,
            folded_count=folded_total,
            x_digest=x_digest,
            enrich_map=enrich_map,
            public_mode=True,
            nav_mode="latest",
        )
        archive_html = render_html_report(
            items,
            source_status,
            insights_payload,
            now_str,
            folded_count=folded_total,
            x_digest=x_digest,
            enrich_map=enrich_map,
            public_mode=True,
            nav_mode="archive",
        )
        non_us_cnt = sum(1 for x in items if x.region_bucket != "美国 / 北美")
        non_us_pct = round(non_us_cnt * 100 / len(items)) if items else 0
        meta = {
            "captured_at": now_str,
            "headline": insights_payload.get("headline", "全球多语种热点与 OPC 商业洞察日报"),
            "total_signals": len(items),
            "ok_sources": sum(1 for v in source_status.values() if v > 0),
            "total_sources": len(source_status),
            "non_us_pct": non_us_pct,
            "x_cn_unique": int((x_digest or {}).get("unique_tweets", 0)),
        }
        publish_static_site(args.publish_dir, edition_date, latest_html, archive_html, meta)
        print(f"Published static site to {args.publish_dir} (edition {edition_date}, public_mode=True)")

    print(
        f"\nDone! Unique signals: {len(items)} | Folded duplicates: {folded_total} | "
        f"High-potential (>=25): {sum(1 for x in items if x.commercial_score >= 25)}"
    )
    if clusters:
        print("Merged event clusters:", clusters[:5])
    print("Regions:", dict(Counter(x.region_bucket for x in items)))
    print("Industries:", dict(Counter(x.industry for x in items)))


if __name__ == "__main__":
    main()
