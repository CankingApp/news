#!/usr/bin/env python3
"""
X Community Notes Delayed OPC Controversy & Product-Gap Radar (v1.0)

Decoupled offline batch processor for official X Community Notes daily public
cumulative TSV snapshots (`ton.twimg.com/birdwatch-public-data/YYYY/MM/DD/...`).

Why decoupled from `opc_radar_demo.py`?
- Official snapshots are cumulative normalized TSV zips (500 MB+ across shards),
  delayed ~48 hours before publication on a best-effort daily cadence.
- Running this as a standalone batch job (e.g. every 2-3 days or weekly) keeps
  the core RSS/API daily radar finishing in seconds while adding zero-cost,
  official, full-platform delayed X signals.

Compliance note:
- Reads only official public Community Notes snapshots and (optionally) the
  public unauthenticated X oEmbed endpoint for a small curated shortlist.
- Notes reference posts by `tweetId` only; this script does not scrape X pages
  or bypass authentication walls. Deleted notes drop out of later snapshots.
- For any commercial output, deliver your own synthesis and links rather than
  redistributing raw bulk exports.

Examples:
  python3 x_community_notes_radar.py --hours 72 --top 20
  python3 x_community_notes_radar.py --hours 72 --join-status --oembed-top 5
  python3 x_community_notes_radar.py --local-zip notes-00000.zip notes-00001.zip
  python3 x_community_notes_radar.py --self-test
"""

from __future__ import annotations

import argparse
import csv
import html
import io
import json
import os
import re
import shutil
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

USER_AGENT = (
    "Mozilla/5.0 (compatible; Google-Agent; "
    "+https://developers.google.com/crawling/docs/crawlers-fetchers/google-agent)"
)
BASE_URL = "https://ton.twimg.com/birdwatch-public-data"
OEMBED_URL = "https://publish.twitter.com/oembed"
CHUNK_BYTES = 1024 * 1024  # 1 MiB streaming download

# Allow very long Community Notes summaries
csv.field_size_limit(min(sys.maxsize, 10_000_000))

# Commercial / product / pricing / AI-hype / consumer-pain positive scoring rules
BIZ_NOTE_RULES: List[Tuple[str, int, str]] = [
    (
        r"\b(subscription|auto[- ]?renew\w*|cancel(?:lation|ling)?|hidden fee\w*|price hike|pricing|overcharg\w*|billing|refund\w*|chargeback\w*|paywall|free trial|upsell|tier|per month|/mo)\b",
        26,
        "定价 / 订阅陷阱 / 退款争议",
    ),
    (
        r"\b(dropship\w*|aliexpress|temu|alibaba|white[- ]?label|counterfeit|knockoff|fake review\w*|astroturf\w*|undisclosed ad|sponsored|affiliate link|scam|phishing|impersonat\w*|ponzi|rug ?pull|malware|trojan|spyware)\b",
        24,
        "虚假宣传 / 贴牌暴利 / 欺诈预警",
    ),
    (
        r"\b(ai[- ]generated|deepfake|not actually ai|staged demo|mocked up|vaporware|benchmark\w*|cherry[- ]picked|hallucinat\w*|llm|chatgpt|openai|anthropic|claude|gemini|cursor|copilot|midjourney|sora|nvidia|saas|api|open[- ]source|license|gpl|mit license)\b",
        20,
        "AI / 软件产品夸大宣传或开源许可争议",
    ),
    (
        r"\b(outage|downtime|data breach|leaked|vulnerability|cve-\d{4}-\d+|recall(?:ed)?|class action|ftc|gdpr|sec filing|fined|lawsuit|terms of service|privacy policy|tos\b|deprecated|shutting down|discontinued)\b",
        22,
        "故障 / 泄露 / 召回 / 合规处罚",
    ),
    (
        r"\b(shopify|stripe|paypal|amazon|apple|google|microsoft|meta|adobe|tesla|uber|doordash|airbnb|ticketmaster|steam|spotify|netflix|aws|cloudflare|github|notion|figma|slack|zoom|salesforce)\b",
        10,
        "主流商业/平台生态相关",
    ),
    (
        r"\b(app store|play store|chrome extension|browser extension|plugin|software|hardware|battery|warranty|shipping|tariff|customs|invoice|tax credit|insurance|mortgage|apr\b|interest rate)\b",
        12,
        "具体工具 / 硬件 / 金融消费痛点",
    ),
    # Multilingual product/pricing/scam cues (JA / ZH / ES)
    (
        r"(サブスク|解約|詐欺|フィッシング|ステマ|偽物|値上げ|料金|返金|個人情報|乗っ取り|生成AI|規約|障害)",
        22,
        "日语消费/订阅/安全争议",
    ),
    (
        r"(订阅|自动续费|退款|割韭菜|诈骗|钓鱼|虚假宣传|涨价|泄露|跑路|开源协议|倒闭)",
        22,
        "中文消费/订阅/安全争议",
    ),
    (
        r"\b(estafa|suscripci[oó]n|reembolso|publicidad enga[ñn]osa|cuenta falsa|suplantaci[oó]n|precio)\b",
        20,
        "西语消费/订阅/欺诈争议",
    ),
]

# Negative suppression filter for pure politics / geopolitics / sports / celebrity chatter
NOISE_PENALTY_RE = re.compile(
    r"\b(democrat\w*|republican\w*|gop\b|senator|congressman|parliament|election|ballot|voter\w*|"
    r"president trump|joe biden|kamala harris|keir starmer|macron|putin|zelensky\w*|netanyahu|"
    r"gaza|hamas|idf\b|ukraine war|airstrike|ceasefire|immigrant\w*|deportation|abortion|"
    r"premier league|champions league|nfl\b|nba\b|mlb\b|fifa|touchdown|goalkeeper|red card|"
    r"box office|grammy|oscar|taylor swift|kardashian|anime episode|spoiler)\b",
    re.I,
)

URL_RE = re.compile(r"https?://[^\s<>\"'\)\]]+")


def score_note_summary(summary: str, classification: str) -> Tuple[int, List[str]]:
    text = (summary or "").strip()
    if len(text) < 40:
        return 0, []
    score = 0
    matched: List[str] = []
    for pattern, weight, label in BIZ_NOTE_RULES:
        if re.search(pattern, text, re.I):
            score += weight
            matched.append(label)
    if not matched:
        return 0, []

    if classification == "MISINFORMED_OR_POTENTIALLY_MISLEADING":
        score += 6
    if URL_RE.search(text):
        score += 4

    noise_hits = len(NOISE_PENALTY_RE.findall(text))
    if noise_hits >= 1:
        score -= 22 * noise_hits

    return max(0, min(score, 100)), list(dict.fromkeys(matched))


def head_exists(url: str, timeout: int = 12) -> Optional[int]:
    req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            if resp.status == 200:
                cl = resp.headers.get("Content-Length")
                return int(cl) if cl and cl.isdigit() else 0
    except Exception:
        return None
    return None


def resolve_snapshot_date(explicit_date: Optional[str], kind: str = "notes") -> Tuple[str, List[Tuple[str, int]]]:
    candidates: List[str] = []
    if explicit_date:
        dt = datetime.strptime(explicit_date, "%Y-%m-%d")
        candidates.append(dt.strftime("%Y/%m/%d"))
    else:
        now_utc = datetime.now(timezone.utc)
        for delta in (0, 1, 2, 3):
            candidates.append((now_utc - timedelta(days=delta)).strftime("%Y/%m/%d"))

    for date_path in candidates:
        first_url = f"{BASE_URL}/{date_path}/{kind}/{kind}-00000.zip"
        size = head_exists(first_url)
        if size is not None:
            return date_path.replace("/", "-"), [(first_url, size)]
    raise RuntimeError(f"Could not locate official {kind} snapshot for dates: {', '.join(candidates)}")


def discover_shards(date_str: str, kind: str, max_shards: int = 10) -> List[Tuple[str, int]]:
    date_path = date_str.replace("-", "/")
    shards: List[Tuple[str, int]] = []
    for idx in range(max_shards):
        url = f"{BASE_URL}/{date_path}/{kind}/{kind}-{idx:05d}.zip"
        size = head_exists(url)
        if size is None:
            if idx == 0:
                continue
            break
        shards.append((url, size))
    return shards


def download_file(url: str, dest: Path, timeout: int = 120) -> Path:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    t0 = time.time()
    written = 0
    with urllib.request.urlopen(req, timeout=timeout) as resp, open(dest, "wb") as out:
        while True:
            buf = resp.read(CHUNK_BYTES)
            if not buf:
                break
            out.write(buf)
            written += len(buf)
    elapsed = max(0.01, time.time() - t0)
    mb = written / (1024 * 1024)
    print(f"  Downloaded {dest.name}: {mb:.1f} MB in {elapsed:.1f}s ({mb / elapsed:.1f} MB/s)")
    return dest


def iter_tsv_rows_from_zip(zip_path: Path) -> Iterable[Dict[str, str]]:
    with zipfile.ZipFile(zip_path, "r") as zf:
        for member in zf.namelist():
            if not member.lower().endswith(".tsv"):
                continue
            with zf.open(member, "r") as raw_stream:
                text_stream = io.TextIOWrapper(raw_stream, encoding="utf-8", errors="replace", newline="")
                reader = csv.DictReader(text_stream, delimiter="\t")
                for row in reader:
                    yield row


def iter_tsv_rows_from_file(tsv_path: Path) -> Iterable[Dict[str, str]]:
    with open(tsv_path, "r", encoding="utf-8", errors="replace", newline="") as f:
        reader = csv.DictReader(f, delimiter="\t")
        for row in reader:
            yield row


def scan_notes_sources(
    sources: List[Tuple[str, Path]],
    hours: int,
    min_score: int,
) -> Dict[str, Any]:
    """
    Two-pass constant-memory scan (notes files are cumulative and not sorted by date):
    - Pass 1: find exact maximum `createdAtMillis` across all shards (plus fast-path
      retention relative to wall-clock minus `hours + 96h` so Pass 2 is unnecessary
      when data is within the expected 48h lag window!).
    """
    now_ms = int(datetime.now(timezone.utc).timestamp() * 1000)
    wide_cutoff_ms = now_ms - (hours + 96) * 3600 * 1000
    max_ms = 0
    total_rows = 0
    recent_buffer: List[Dict[str, Any]] = []

    def row_iter(kind: str, path: Path) -> Iterable[Dict[str, str]]:
        return iter_tsv_rows_from_zip(path) if kind == "zip" else iter_tsv_rows_from_file(path)

    for kind, path in sources:
        for row in row_iter(kind, path):
            total_rows += 1
            raw_ts = row.get("createdAtMillis", "")
            try:
                ts_ms = int(raw_ts)
            except (ValueError, TypeError):
                continue
            if ts_ms > max_ms:
                max_ms = ts_ms
            if ts_ms >= wide_cutoff_ms:
                recent_buffer.append(
                    {
                        "noteId": str(row.get("noteId", "")),
                        "tweetId": str(row.get("tweetId", "")),
                        "createdAtMillis": ts_ms,
                        "classification": row.get("classification", ""),
                        "isMediaNote": row.get("isMediaNote", "0") == "1",
                        "summary": re.sub(r"\s+", " ", html.unescape(row.get("summary") or "")).strip(),
                    }
                )

    if max_ms == 0:
        return {
            "total_rows_scanned": total_rows,
            "max_ms": 0,
            "min_ms": 0,
            "window_rows": 0,
            "matched_rows": 0,
            "unique_tweets": 0,
            "by_tweet": {},
        }

    cutoff_ms = max_ms - hours * 3600 * 1000
    # If snapshot is older than wide_cutoff_ms (e.g. historical local zip or self-test), do Pass 2
    if cutoff_ms < wide_cutoff_ms:
        recent_buffer = []
        for kind, path in sources:
            for row in row_iter(kind, path):
                try:
                    ts_ms = int(row.get("createdAtMillis", ""))
                except (ValueError, TypeError):
                    continue
                if ts_ms >= cutoff_ms:
                    recent_buffer.append(
                        {
                            "noteId": str(row.get("noteId", "")),
                            "tweetId": str(row.get("tweetId", "")),
                            "createdAtMillis": ts_ms,
                            "classification": row.get("classification", ""),
                            "isMediaNote": row.get("isMediaNote", "0") == "1",
                            "summary": re.sub(r"\s+", " ", html.unescape(row.get("summary") or "")).strip(),
                        }
                    )

    window_rows = 0
    matched_rows = 0
    tweet_note_counts: Counter = Counter()
    by_tweet: Dict[str, Dict[str, Any]] = {}

    for rec in recent_buffer:
        if rec["createdAtMillis"] < cutoff_ms:
            continue
        window_rows += 1
        tid = rec["tweetId"]
        if not tid:
            continue
        tweet_note_counts[tid] += 1
        sc, topics = score_note_summary(rec["summary"], rec["classification"])
        if sc < min_score:
            continue
        matched_rows += 1
        ev_urls = list(dict.fromkeys(u.rstrip(".,;:)") for u in URL_RE.findall(rec["summary"])))[:4]
        prev = by_tweet.get(tid)
        if prev is None or (sc, rec["createdAtMillis"]) > (prev["base_score"], prev["createdAtMillis"]):
            by_tweet[tid] = {
                "note_id": rec["noteId"],
                "tweet_id": tid,
                "tweet_url": f"https://x.com/i/web/status/{tid}",
                "createdAtMillis": rec["createdAtMillis"],
                "created_at_utc": datetime.fromtimestamp(rec["createdAtMillis"] / 1000, tz=timezone.utc).strftime(
                    "%Y-%m-%d %H:%M UTC"
                ),
                "classification": rec["classification"],
                "is_media_note": rec["isMediaNote"],
                "base_score": sc,
                "matched_topics": topics,
                "note_summary": rec["summary"][:420],
                "evidence_urls": ev_urls,
                "current_status": "UNJOINED",
            }

    for tid, item in by_tweet.items():
        n_cnt = tweet_note_counts[tid]
        item["notes_on_tweet"] = n_cnt
        # Boost viral tweets that triggered multiple independent Community Notes
        spike_bonus = min(18, max(0, (n_cnt - 1) * 4))
        item["opc_score"] = min(100, item["base_score"] + spike_bonus)

    return {
        "total_rows_scanned": total_rows,
        "max_ms": max_ms,
        "min_ms": cutoff_ms,
        "window_rows": window_rows,
        "matched_rows": matched_rows,
        "unique_tweets": len(by_tweet),
        "by_tweet": by_tweet,
    }


def join_status_history(status_sources: List[Tuple[str, Path]], by_tweet: Dict[str, Dict[str, Any]]) -> Counter:
    needed = {v["note_id"]: tid for tid, v in by_tweet.items()}
    if not needed:
        return Counter()
    for kind, path in status_sources:
        rows = iter_tsv_rows_from_zip(path) if kind == "zip" else iter_tsv_rows_from_file(path)
        for row in rows:
            nid = str(row.get("noteId", ""))
            tid = needed.get(nid)
            if tid is not None:
                status = row.get("currentStatus", "") or "NEEDS_MORE_RATINGS"
                by_tweet[tid]["current_status"] = status
                if status == "CURRENTLY_RATED_HELPFUL":
                    by_tweet[tid]["opc_score"] = min(100, by_tweet[tid]["opc_score"] + 15)
                elif status == "CURRENTLY_RATED_NOT_HELPFUL":
                    by_tweet[tid]["opc_score"] = max(0, by_tweet[tid]["opc_score"] - 20)
    return Counter(v["current_status"] for v in by_tweet.values())


def fetch_x_oembed(tweet_url: str, timeout: int = 8) -> Optional[Dict[str, str]]:
    """Fetches public author metadata & embed quote via official unauthenticated X oEmbed API."""
    m = re.search(r"/status/(\d+)", tweet_url)
    query_url = f"https://twitter.com/i/status/{m.group(1)}" if m else tweet_url
    q = urllib.parse.urlencode({"url": query_url, "omit_script": "true", "dnt": "true"})
    req = urllib.request.Request(f"{OEMBED_URL}?{q}", headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
            raw_html = data.get("html", "")
            text_only = re.sub(r"<[^>]+>", " ", raw_html)
            text_only = re.sub(r"\s+", " ", text_only).strip()
            return {
                "author_name": data.get("author_name", ""),
                "author_url": data.get("author_url", ""),
                "canonical_url": data.get("url", tweet_url),
                "embed_text_preview": text_only[:280],
            }
    except Exception:
        return None


def render_markdown(payload: Dict[str, Any]) -> str:
    lines = [
        f"# X Community Notes 延迟争议与产品痛点简报（快照 {payload['snapshot_date']}）",
        "",
        f"- **数据口径**：官方公开累计 TSV 快照（滞后约 48 小时），扫描分片 `{payload['shards_scanned']}` 个，共 `{payload['total_rows_scanned']:,}` 条累计注释。",
        f"- **筛选窗口**：快照内最新时间 `{payload['max_ts_utc']}` 往前 `{payload['window_hours']}` 小时，窗口内总计 `{payload['window_rows']:,}` 条注释；命中商业/产品/AI/定价/欺诈规则 `{payload['matched_rows']:,}` 条，按 `tweetId` 去重聚合为 `{payload['unique_tweets']:,}` 条独立帖子。",
        f"- **状态表关联**：{'已关联 `noteStatusHistory`' if payload['status_joined'] else '未关联（可加 `--join-status` 开启）'}。",
        "- **合规边界**：以下仅保留官方公开注释摘要、来源佐证链接与原帖 URL，用于内部需求与争议洞察，不批量抓取或转售原帖全文。",
        "",
        "| 得分 | 同帖注释数 | 状态 / 分类 | 命中商业标签 | 注释摘要与原帖链接 |",
        "| ---: | ---: | --- | --- | --- |",
    ]
    status_zh = {
        "CURRENTLY_RATED_HELPFUL": "Helpful",
        "NEEDS_MORE_RATINGS": "待更多评分",
        "CURRENTLY_RATED_NOT_HELPFUL": "Not Helpful",
        "UNJOINED": "未关联状态",
    }
    for it in payload["items"]:
        st = status_zh.get(it["current_status"], it["current_status"])
        cls = "潜在误导" if "MISLEADING" in it["classification"] and not it["classification"].startswith("NOT_") else "补充背景"
        topics = "；".join(it["matched_topics"][:2])
        summary = it["note_summary"].replace("|", "｜").replace("\n", " ")[:200]
        if len(it["note_summary"]) > 200:
            summary += "…"
        extra = ""
        if it.get("oembed", {}).get("author_name"):
            extra = f"（原帖作者：{it['oembed']['author_name']}）"
        if it.get("similar_tweets_count", 1) > 1:
            extra += f" · 同类模式 {it['similar_tweets_count']} 帖"
        lines.append(
            f"| **{it['opc_score']}** | {it['notes_on_tweet']} | {st} / {cls} | {topics} | {summary}{extra} [查看原帖]({it['tweet_url']}) |"
        )
    lines.append("")
    return "\n".join(lines)


def run_self_test() -> None:
    now_ms = int(datetime(2026, 12, 9, 12, 0, tzinfo=timezone.utc).timestamp() * 1000)
    sample_notes = (
        "noteId\tparticipantId\tcreatedAtMillis\ttweetId\tclassification\tisMediaNote\tsummary\n"
        f"1001\tp1\t{now_ms - 3600_000}\t90001\tMISINFORMED_OR_POTENTIALLY_MISLEADING\t0\t"
        "This AI SaaS app charges a hidden $49/mo auto-renewing subscription after the free trial and users report difficult cancellation and denied refunds. See https://example.com/pricing\n"
        f"1002\tp2\t{now_ms - 1800_000}\t90001\tMISINFORMED_OR_POTENTIALLY_MISLEADING\t0\t"
        "Multiple users confirm this billing auto-renews monthly after trial. https://example.com/terms\n"
        f"1003\tp3\t{now_ms - 7200_000}\t90002\tMISINFORMED_OR_POTENTIALLY_MISLEADING\t0\t"
        "Senator claim during the election rally about ballot counts is contradicted by state records.\n"
    )
    sample_status = (
        "noteId\tcurrentStatus\n"
        "1001\tCURRENTLY_RATED_HELPFUL\n"
        "1002\tNEEDS_MORE_RATINGS\n"
    )
    with tempfile.TemporaryDirectory(prefix="cn_test_") as td:
        tp = Path(td)
        nz = tp / "notes-00000.zip"
        sz = tp / "noteStatusHistory-00000.zip"
        with zipfile.ZipFile(nz, "w") as zf:
            zf.writestr("notes-00000.tsv", sample_notes)
        with zipfile.ZipFile(sz, "w") as zf:
            zf.writestr("noteStatusHistory-00000.tsv", sample_status)
        res = scan_notes_sources([("zip", nz)], hours=72, min_score=24)
        assert res["total_rows_scanned"] == 3
        assert "90001" in res["by_tweet"] and "90002" not in res["by_tweet"]
        assert res["by_tweet"]["90001"]["notes_on_tweet"] == 2
        st = join_status_history([("zip", sz)], res["by_tweet"])
        assert st["CURRENTLY_RATED_HELPFUL"] == 1 and res["by_tweet"]["90001"]["note_id"] == "1001"
        print("SELF-TEST PASSED:", res["by_tweet"]["90001"]["opc_score"], st)


def main() -> None:
    parser = argparse.ArgumentParser(description="X Community Notes delayed OPC radar (v1.0)")
    parser.add_argument("--date", help="Snapshot UTC date YYYY-MM-DD (default: auto-probe latest)")
    parser.add_argument("--hours", type=int, default=72, help="Lookback window in hours from snapshot max timestamp")
    parser.add_argument("--min-score", type=int, default=26, help="Minimum base commercial relevance score (0-100)")
    parser.add_argument("--top", type=int, default=20, help="Number of top aggregated tweets to emit")
    parser.add_argument("--max-shards", type=int, default=10, help="Max shard index to probe per table")
    parser.add_argument("--local-zip", nargs="+", help="Use local notes zip file(s) instead of downloading")
    parser.add_argument("--local-tsv", nargs="+", help="Use local notes TSV file(s) instead of downloading")
    parser.add_argument("--join-status", action="store_true", help="Also scan noteStatusHistory for Helpful ratings")
    parser.add_argument("--status-zip", nargs="+", help="Local noteStatusHistory zip file(s)")
    parser.add_argument("--keep-zip", action="store_true", help="Keep downloaded zip archives in --cache-dir")
    parser.add_argument("--cache-dir", default="/tmp/x_cn_cache", help="Temporary download directory")
    parser.add_argument("--oembed-top", type=int, default=0, help="Fetch public X oEmbed metadata for top N tweets")
    parser.add_argument("--out-dir", default=os.environ.get("OPC_OUT_DIR", "."), help="Output directory")
    parser.add_argument("--self-test", action="store_true", help="Run synthetic schema self-test and exit")
    args = parser.parse_args()

    if args.self_test:
        run_self_test()
        return

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    cache_dir = Path(args.cache_dir)
    downloaded_paths: List[Path] = []
    sources: List[Tuple[str, Path]] = []
    snapshot_date = args.date or "local"

    try:
        if args.local_zip:
            sources = [("zip", Path(p)) for p in args.local_zip]
        elif args.local_tsv:
            sources = [("tsv", Path(p)) for p in args.local_tsv]
        else:
            cache_dir.mkdir(parents=True, exist_ok=True)
            snapshot_date, _ = resolve_snapshot_date(args.date, "notes")
            shards = discover_shards(snapshot_date, "notes", max_shards=args.max_shards)
            print(f"Resolved X Community Notes snapshot {snapshot_date}: {len(shards)} shard(s)")
            for url, size in shards:
                fname = Path(urllib.parse.urlparse(url).path).name
                dest = cache_dir / f"{snapshot_date}_{fname}"
                if not dest.exists() or (size and dest.stat().st_size != size):
                    print(f"Downloading {url} ({size / (1024 * 1024):.1f} MB)...")
                    download_file(url, dest)
                    downloaded_paths.append(dest)
                sources.append(("zip", dest))

        t0 = time.time()
        print(f"Streaming {len(sources)} notes source(s) (window={args.hours}h, min_score={args.min_score})...")
        result = scan_notes_sources(sources, hours=args.hours, min_score=args.min_score)
        print(
            f"Scanned {result['total_rows_scanned']:,} cumulative notes in {time.time() - t0:.1f}s | "
            f"in-window: {result['window_rows']:,} | biz-matched: {result['matched_rows']:,} "
            f"({result['unique_tweets']:,} unique tweets)"
        )

        status_joined = False
        status_breakdown: Dict[str, int] = {}
        if args.join_status or args.status_zip:
            st_sources: List[Tuple[str, Path]] = []
            if args.status_zip:
                st_sources = [("zip", Path(p)) for p in args.status_zip]
            elif snapshot_date != "local":
                st_shards = discover_shards(snapshot_date, "noteStatusHistory", max_shards=args.max_shards)
                for url, size in st_shards:
                    fname = Path(urllib.parse.urlparse(url).path).name
                    dest = cache_dir / f"{snapshot_date}_{fname}"
                    if not dest.exists() or (size and dest.stat().st_size != size):
                        print(f"Downloading {url} ({size / (1024 * 1024):.1f} MB)...")
                        download_file(url, dest)
                        downloaded_paths.append(dest)
                    st_sources.append(("zip", dest))
            if st_sources:
                print(f"Joining status history from {len(st_sources)} shard(s)...")
                status_breakdown = dict(join_status_history(st_sources, result["by_tweet"]))
                status_joined = True
                print("Status breakdown:", status_breakdown)

        ranked = sorted(
            result["by_tweet"].values(),
            key=lambda x: (x["opc_score"], x["notes_on_tweet"], x["createdAtMillis"]),
            reverse=True,
        )
        # Drop notes explicitly rated NOT_HELPFUL if status was joined
        if status_joined:
            ranked = [x for x in ranked if x["current_status"] != "CURRENTLY_RATED_NOT_HELPFUL"]
        # Collapse copy-paste scam campaigns (e.g. dozens of identical fake gift card lures)
        def _toks(txt: str):
            clean = URL_RE.sub("", txt).lower()
            return {w for w in re.findall(r"[a-z0-9]{4,}|[\u4e00-\u9fff\u3040-\u30ff]{2}", clean)}

        deduped = []
        dedup_toks = []
        for cand in ranked:
            ct = _toks(cand["note_summary"])
            merged = False
            for idx_d, et in enumerate(dedup_toks):
                if ct and et:
                    inter = len(ct & et)
                    smaller = min(len(ct), len(et))
                    if smaller >= 6 and (inter / len(ct | et) >= 0.36 or inter / smaller >= 0.58):
                        deduped[idx_d]["similar_tweets_count"] += 1
                        merged = True
                        break
            if not merged:
                cand["similar_tweets_count"] = 1
                deduped.append(cand)
                dedup_toks.append(ct)
            if len(deduped) >= args.top:
                break
        top_items = deduped

        oembed_ok = 0
        if args.oembed_top > 0:
            for item in top_items[: args.oembed_top]:
                meta = fetch_x_oembed(item["tweet_url"])
                if meta:
                    item["oembed"] = meta
                    if meta.get("canonical_url"):
                        item["tweet_url"] = meta["canonical_url"]
                    oembed_ok += 1
                time.sleep(0.25)
            print(f"Enriched {oembed_ok}/{min(args.oembed_top, len(top_items))} shortlisted tweets via X oEmbed")

        for item in top_items:
            item.pop("createdAtMillis", None)

        max_utc = (
            datetime.fromtimestamp(result["max_ms"] / 1000, tz=timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
            if result["max_ms"]
            else "N/A"
        )
        min_utc = (
            datetime.fromtimestamp(result["min_ms"] / 1000, tz=timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
            if result["min_ms"]
            else "N/A"
        )
        tz_offset_h = float(os.environ.get("OPC_TZ_OFFSET", "-7"))
        tz_label = os.environ.get("OPC_TZ_LABEL", "MST")
        local_tz = timezone(timedelta(hours=tz_offset_h))
        def _fmt_local(ms_val):
            return datetime.fromtimestamp(ms_val / 1000, tz=local_tz).strftime(f"%Y-%m-%d %H:%M {tz_label}") if ms_val else "N/A"
        payload = {
            "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
            "generated_at_local": datetime.now(local_tz).strftime(f"%Y-%m-%d %H:%M {tz_label}"),
            "min_ts_local": _fmt_local(result["min_ms"]),
            "max_ts_local": _fmt_local(result["max_ms"]),
            "snapshot_date": snapshot_date,
            "shards_scanned": len(sources),
            "total_rows_scanned": result["total_rows_scanned"],
            "window_hours": args.hours,
            "min_ts_utc": min_utc,
            "max_ts_utc": max_utc,
            "window_rows": result["window_rows"],
            "matched_rows": result["matched_rows"],
            "unique_tweets": result["unique_tweets"],
            "status_joined": status_joined,
            "status_breakdown": status_breakdown,
            "items": top_items,
        }

        json_path = out_dir / "x_community_notes_digest.json"
        md_path = out_dir / "x_community_notes_digest.md"
        json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        md_path.write_text(render_markdown(payload), encoding="utf-8")
        print(f"Saved {json_path.name} and {md_path.name} ({len(top_items)} shortlisted items)")
    finally:
        if not args.keep_zip and downloaded_paths:
            for p in downloaded_paths:
                try:
                    p.unlink(missing_ok=True)
                except OSError:
                    pass
            if cache_dir.exists() and not any(cache_dir.iterdir()):
                shutil.rmtree(cache_dir, ignore_errors=True)


if __name__ == "__main__":
    main()
