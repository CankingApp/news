#!/usr/bin/env python3
"""
OPC Global Hotspot & Demand Radar (v0.6 Configurable Watchlist Edition)
Upgrades over v0.4:
1. Expanded from 19 to 27 live multilingual & builder sources:
   - Replaced stale NHK Business feed (frozen Aug 2026) with Japan Times.
   - Added GitHub Issues API for 4 high-heat open-source ecosystems
     (ollama/ollama, n8n-io/n8n, langgenius/dify, supabase/supabase; PRs skipped).
   - Added practitioner native Atom & curated AI/X secondary digests
     (Simon Willison Atom, Latent Space / AINews RSS, Techmeme RSS) with automatic
     extraction of referenced public X status URLs when embedded in feed excerpts.
   - Added Japan Zenn developer community RSS (activates existing JA pain keywords).
2. Two-stage cross-outlet event-level deduplication:
   - Stage 1: Canonical URL normalization (strips tracking params, scheme, www).
   - Stage 2: Exact prefix match + multilingual token / CJK-bigram similarity
     clustering across outlets, folding syndicated copies into a single primary
     record with `merged_count` and `related_sources` metadata.
3. Optional delayed X Community Notes integration:
   - Reads `x_community_notes_digest.json` produced independently by
     `x_community_notes_radar.py` (T+48h official cumulative TSV snapshot) so the
     core daily radar stays fast and decoupled.
4. Supports `--from-cache` to re-score, re-cluster, and re-render from
   `opc_signals_global.json` without re-fetching.
5. Outputs structured JSON (`opc_signals_global.json`, `opc_source_status.json`)
   and a static, zero-JS editorial HTML decision brief (`opc_daily_report.html`).
"""

import argparse
import concurrent.futures
import html
import json
import os
import re
import socket
import threading
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from collections import Counter
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

_ORIG_GETADDRINFO = socket.getaddrinfo
_GH_SEARCH_LOCK = threading.Lock()
_LAST_GH_SEARCH_TS = 0.0


def _ipv4_first_getaddrinfo(host, port, family=0, type=0, proto=0, flags=0):
    infos = _ORIG_GETADDRINFO(host, port, family, type, proto, flags)
    v4 = [i for i in infos if i[0] == socket.AF_INET]
    return v4 if v4 else infos


socket.getaddrinfo = _ipv4_first_getaddrinfo

USER_AGENT = (
    "Mozilla/5.0 (compatible; Google-Agent; "
    "+https://developers.google.com/crawling/docs/crawlers-fetchers/google-agent)"
)
TIMEOUT = 10

TRACKING_PARAMS = {
    "utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content",
    "ref", "source", "fbclid", "gclid", "mc_cid", "mc_eid", "oc", "rss",
}

EN_STOPWORDS = {
    "the", "and", "for", "with", "that", "this", "from", "are", "was", "were",
    "will", "have", "has", "had", "not", "but", "you", "your", "our", "its",
    "into", "over", "after", "before", "about", "more", "than", "new", "now",
    "how", "why", "what", "when", "who", "all", "can", "could", "would", "should",
    "says", "said", "say", "report", "reports", "update", "using", "use", "via",
    "out", "off", "per", "first", "still", "just", "make", "makes", "get", "gets",
}

X_STATUS_RE = re.compile(r"https?://(?:x\.com|twitter\.com)/[A-Za-z0-9_]{1,25}/status/\d+")
PUBLISHER_SUFFIX_RE = re.compile(
    r"\s+[-–—|]\s+(reuters|bloomberg|cnbc|bbc news|bbc|financial times|wsj|the wall street journal|"
    r"techcrunch|the verge|associated press|ap news|cnn|the guardian|japan times|the japan times|"
    r"korea herald|nikkei asia|yahoo finance|forbes|axios|politico|dw|wired|ars technica)\s*$",
    re.I,
)


@dataclass
class SignalItem:
    source: str
    industry: str
    region: str
    region_bucket: str
    lang: str
    title: str
    title_zh: str
    url: str
    published_at: str
    raw_score: int
    commercial_score: int
    matched_signals: List[str]
    opc_angle: str
    merged_count: int = 1
    related_sources: List[str] = field(default_factory=list)
    referenced_x_urls: List[str] = field(default_factory=list)


# Multilingual commercial / pain-point / builder-issue / regulatory-shift rules (EN / ZH / JA / KO)
PAIN_AND_BIZ_RULES: List[Tuple[str, int, str]] = [
    # Direct willingness-to-pay / pain queries
    (r"\b(how do i|how do you|looking for|need a tool|anyone know|anyone using|frustrated|hate paying|willing to pay|wish there|recommend a|stop using|sick of|what software|what tool)\b", 30, "直白付费痛点（高转化）"),
    (r"\b(chargeback\w*|payments? problem|dispute\w*|most annoying|proof of delivery|fraud|scam)\b", 30, "支付/拒付直接损失痛点"),
    (r"(なりすまし|詐欺|倒産|廃業|非決定論|코드 리뷰|省钱|没有.*客户端|跨生态解决方案)", 22, "高价值实操痛点 / 降本防损"),
    (r"(求推荐|有没有.*工具|有什么好用的|怎么解决|太难用|受不了|痛点|付费|愿不愿意|求助|避坑)", 28, "中文社区直白需求 / 求工具"),
    # Security & outages
    (r"\b(prompt injection|breach\w*|compromis\w*|vulnerabilit(?:y|ies)|zero[- ]day|outage|ransomware|cyber|leak\w*)\b", 26, "安全应急 / 风险防护工具"),
    (r"(漏洞|泄露|宕机|封号|限流|攻击|安全风险|崩了|故障)", 24, "安全 / 稳定性应急需求"),
    (r"(セキュリティ|脆弱性|障害|流出|보안|취약점|장애|유출)", 24, "日韩安全 / 运维防护需求"),
    # Policy, regulation, tariffs, compliance
    (r"\b(compliance|regulation|regulatory|tariff\w*|tax|gdpr|nis2|dora|eu ai act|ban|law\b|policy|audit|act\b|legislation|fine\w*|sanction\w*|takes aim at|antitrust)\b", 25, "政策/合规突变工具或情报"),
    (r"(合规|监管|关税|禁令|新规|政策|罚款|反垄断|税|法案|备案|审查)", 24, "政策/合规变化催生服务"),
    (r"(規制|法改正|関税|制裁|義務化|法令|규제|관세|법안|제재|개인정보|개정)", 24, "日韩监管与关税合规需求"),
    # Switching, alternatives, pricing pressure
    (r"\b(alternative\w*|replace|replacing|migrat\w*|cheaper|pricing|price hike|subscription|vendor lock|burn\w*)\b", 24, "竞品替代 / 降本平替微 SaaS"),
    (r"(替代|平替|迁移|太贵|涨价|降本|订阅制|买断|开源替代|弃坑)", 24, "竞品平替 / 降本工具"),
    (r"(代替|移行|値上げ|料金|コスト削減|乗り換え|대체|마이그레이션|요금|인상|가격|비용 절감)", 24, "日韩降本与平替机会"),
    # Open-source deployment / runtime / integration bottlenecks (GitHub Issues & builder blogs)
    (r"\b(silently|fails? to|failing|cannot|can't|unable to|broken|crash(?:es|ing)?|memory leak|oom\b|timeout|deadlock|self[- ]host\w*|docker|kubernetes|oauth|sso\b|webhook\w*|cors\b|permission denied|rate limit|fallback|regression)\b", 20, "开源部署/集成痛点（可做封装或插件）"),
    # Automation, AI workflow, indie tools
    (r"\b(automat\w*|workflow\w*|agent\w*|mcp|api|cli|scraper|sync|template|dashboard|tracker|monitor|alert|extension|archive|spreadsheet|manual|invoice|invoicing|scheduling|shipping|llm|local model|ollama|rag\b)\b", 18, "工作流自动化 / 轻量微工具"),
    (r"(自动化|工作流|效率|插件|模板|脚本|独立开发|一人公司|副业|出海|部署|开源|爬虫|监控|Agent|SaaS|MCP|API)", 18, "工作流自动化 / 独立产品"),
    (r"(自動化|効率化|個人開発|生産性|ツール|ワークフロー|導入|自動|Claude|Cursor|MCP|LLM|자동화|워크플로우|생산성|1인|도구|에이전트|오픈소스)", 18, "日韩效率工具 / AI 自动化"),
    # Macro / supply chain / high-value B2B ecosystems
    (r"\b(b2b|saas|microsaas|shopify|stripe|ecommerce|crm|freelance|agency|startup\w*|funding|series [abc]|raises|ipo|billion|million|shortage|surge|supply chain|ev|battery|semiconductor|chip\w*|glp-1|guideline|eyewear)\b", 14, "高价值 B2B / 资本关注赛道"),
    (r"(融资|上市|IPO|出海|跨境|电商|B2B|芯片|算力|新能源|供应链|亿元|亿美元|AI)", 14, "高关注商业 / 资本动向"),
    (r"(資金調達|上場|半導体|サプライチェーン|不足|輸出|投資|스타트업|투자|반도체|수출|공급망|시장)", 14, "日韩产业与资本动向"),
]

REGION_RULES: List[Tuple[str, str, str]] = [
    (r"\b(eu|europe|european union|brussels|eurozone|nis2|dora)\b", "欧盟 / 欧洲", "欧洲 / 英国"),
    (r"\b(uk|britain|british|london|england|scotland|bank of england)\b", "英国", "欧洲 / 英国"),
    (r"\b(germany|german|berlin|munich|frankfurt)\b", "德国", "欧洲 / 英国"),
    (r"\b(france|french|paris)\b", "法国", "欧洲 / 英国"),
    (r"\b(spain|madrid|italy|rome|netherlands|dutch|amsterdam|sweden|stockholm|switzerland|zurich|poland|ireland|dublin|norway|finland|denmark|belgium|austria|portugal)\b", "欧洲地区", "欧洲 / 英国"),
    (r"\b(ukraine|kyiv|russia|russian|moscow)\b", "东欧 / 俄乌", "欧洲 / 英国"),
    (r"\b(japan|japanese|tokyo|osaka|yen|boj|nikkei|sony|toyota|nintendo)\b", "日本", "日本"),
    (r"\b(korea|korean|seoul|samsung|hyundai|sk hynix|lg |naver|kakao|krw)\b|₩|\bw\d+(?:\.\d+)?tr\b", "韩国", "韩国"),
    (r"\b(china|chinese|beijing|shanghai|shenzhen|hong kong|taiwan|deepseek|alibaba|tencent|bytedance|huawei|xiaomi|qwen)\b", "中国（影响全球）", "中国 / 华语区"),
    (r"\b(iran|israel|netanyahu|gaza|saudi|uae|dubai|middle east)\b", "中东 / 跨国", "其他地区 / 跨国"),
    (r"\b(india|indian|delhi|mumbai|mexico|brazil|canada|australia|singapore|vietnam|indonesia|asean)\b", "其他单一国家", "其他地区 / 跨国"),
    (r"\b(new york|nyc|california|texas|florida|minnesota|washington|us |u\.s\.|united states|federal|fda|cdc|nasa|fed |wall street|trump|congress|senate|house vote)\b", "美国", "美国 / 北美"),
]

# Source Registry (27 live sources across 6 signal pillars)
SOURCE_CONFIG: List[Dict[str, Any]] = [
    # --- China / Chinese (4) ---
    {"name": "36氪", "kind": "rss", "url": "https://36kr.com/feed", "industry": "全球商业与金融", "default_region": "中国", "default_bucket": "中国 / 华语区", "lang": "zh", "limit": 5},
    {"name": "少数派", "kind": "rss", "url": "https://sspai.com/feed", "industry": "科技与开发者 / SaaS", "default_region": "中国 / 华语区", "default_bucket": "中国 / 华语区", "lang": "zh", "limit": 4},
    {"name": "V2EX 奇思妙想", "kind": "v2ex", "url": "https://www.v2ex.com/api/topics/show.json?node_name=ideas", "industry": "社区直白痛点（Reddit / V2EX / HN）", "default_region": "中国 / 华语社区", "default_bucket": "中国 / 华语区", "lang": "zh", "limit": 5},
    {"name": "V2EX 热门", "kind": "v2ex", "url": "https://www.v2ex.com/api/topics/hot.json", "industry": "社区直白痛点（Reddit / V2EX / HN）", "default_region": "中国 / 华语社区", "default_bucket": "中国 / 华语区", "lang": "zh", "limit": 4},
    # --- Europe / UK (4) ---
    {"name": "Tech.eu", "kind": "rss", "url": "https://tech.eu/feed/", "industry": "科技与开发者 / SaaS", "default_region": "欧洲 · 创投圈", "default_bucket": "欧洲 / 英国", "lang": "en", "limit": 5},
    {"name": "DW 商业", "kind": "rss", "url": "https://rss.dw.com/xml/rss-en-bus", "industry": "全球商业与金融", "default_region": "德国 / 欧盟", "default_bucket": "欧洲 / 英国", "lang": "en", "limit": 4},
    {"name": "BBC Europe", "kind": "rss", "url": "https://feeds.bbci.co.uk/news/world/europe/rss.xml", "industry": "宏观政策与监管", "default_region": "欧洲 / 英国", "default_bucket": "欧洲 / 英国", "lang": "en", "limit": 4},
    {"name": "BBC Business", "kind": "rss", "url": "https://feeds.bbci.co.uk/news/business/rss.xml", "industry": "全球商业与金融", "default_region": "英国 / 欧洲", "default_bucket": "欧洲 / 英国", "lang": "en", "limit": 4},
    # --- Japan (3: replaced stale NHK Aug-2026 feed with Japan Times + added Zenn) ---
    {"name": "Japan Times", "kind": "rss", "url": "https://www.japantimes.co.jp/feed/", "industry": "全球商业与金融", "default_region": "日本", "default_bucket": "日本", "lang": "en", "limit": 5},
    {"name": "Hatena IT", "kind": "rss", "url": "https://b.hatena.ne.jp/hotentry/it.rss", "industry": "科技与开发者 / SaaS", "default_region": "日本 · 开发圈", "default_bucket": "日本", "lang": "ja", "limit": 5},
    {"name": "Zenn (JP)", "kind": "rss", "url": "https://zenn.dev/feed", "industry": "科技与开发者 / SaaS", "default_region": "日本 · 开发圈", "default_bucket": "日本", "lang": "ja", "limit": 5},
    # --- South Korea (2) ---
    {"name": "GeekNews (KR)", "kind": "rss", "url": "https://news.hada.io/rss/news", "industry": "科技与开发者 / SaaS", "default_region": "韩国 · 开发圈", "default_bucket": "韩国", "lang": "ko", "limit": 5},
    {"name": "Korea Herald", "kind": "rss", "url": "https://www.koreaherald.com/rss/kh_Business", "industry": "全球商业与金融", "default_region": "韩国", "default_bucket": "韩国", "lang": "en", "limit": 4},
    # --- North America / Global Tech & Macro (3) ---
    {"name": "Hacker News", "kind": "hn", "url": "https://hacker-news.firebaseio.com/v0/topstories.json", "industry": "科技与开发者 / SaaS", "default_region": "全球 / 欧美", "default_bucket": "美国 / 北美", "lang": "en", "limit": 6},
    {"name": "Google News Business", "kind": "rss", "url": "https://news.google.com/rss/headlines/section/topic/BUSINESS?hl=en-US&gl=US&ceid=US:en", "industry": "全球商业与金融", "default_region": "美国", "default_bucket": "美国 / 北美", "lang": "en", "limit": 4},
    {"name": "Google News Health", "kind": "rss", "url": "https://news.google.com/rss/headlines/section/topic/HEALTH?hl=en-US&gl=US&ceid=US:en", "industry": "医疗健康与监管", "default_region": "美国", "default_bucket": "美国 / 北美", "lang": "en", "limit": 4},
    # --- Expert Native Atom & Secondary AI / X Digests (9 defaults; overridden by opc_watchlist.json) ---
    {"name": "Simon Willison", "kind": "rss", "url": "https://simonwillison.net/atom/everything/", "industry": "专家博客与 X 二手精选", "default_region": "英国 / 全球开发圈", "default_bucket": "欧洲 / 英国", "lang": "en", "limit": 3},
    {"name": "Latent Space", "kind": "rss", "url": "https://www.latent.space/feed", "industry": "专家博客与 X 二手精选", "default_region": "美国 / AI 与 X 精选", "default_bucket": "美国 / 北美", "lang": "en", "limit": 3},
    {"name": "Techmeme", "kind": "rss", "url": "https://www.techmeme.com/feed.xml", "industry": "专家博客与 X 二手精选", "default_region": "美国 / 全球科技", "default_bucket": "美国 / 北美", "lang": "en", "limit": 3},
    {"name": "Interconnects", "kind": "rss", "url": "https://www.interconnects.ai/feed", "industry": "专家博客与 X 二手精选", "default_region": "美国 / AI 研究圈", "default_bucket": "美国 / 北美", "lang": "en", "limit": 2},
    {"name": "Pragmatic Engineer", "kind": "rss", "url": "https://newsletter.pragmaticengineer.com/feed", "industry": "专家博客与 X 二手精选", "default_region": "欧洲 / 全球工程圈", "default_bucket": "欧洲 / 英国", "lang": "en", "limit": 2},
    {"name": "Lenny's Newsletter", "kind": "rss", "url": "https://www.lennysnewsletter.com/feed", "industry": "专家博客与 X 二手精选", "default_region": "美国 / 全球 SaaS 圈", "default_bucket": "美国 / 北美", "lang": "en", "limit": 2},
    {"name": "Stratechery", "kind": "rss", "url": "https://stratechery.com/feed/", "industry": "专家博客与 X 二手精选", "default_region": "全球 / 商业战略", "default_bucket": "其他地区 / 跨国", "lang": "en", "limit": 2},
    {"name": "Krebs on Security", "kind": "rss", "url": "https://krebsonsecurity.com/feed/", "industry": "专家博客与 X 二手精选", "default_region": "美国 / 全球安全圈", "default_bucket": "美国 / 北美", "lang": "en", "limit": 2},
    {"name": "阮一峰周刊", "kind": "rss", "url": "https://www.ruanyifeng.com/blog/atom.xml", "industry": "专家博客与 X 二手精选", "default_region": "中国 / 华语开发圈", "default_bucket": "中国 / 华语区", "lang": "zh", "limit": 2},
    # --- Open-Source Builder Issues via GitHub Search API (8 defaults; overridden by opc_watchlist.json) ---
    {"name": "GitHub · n8n", "kind": "github_issues", "repo": "n8n-io/n8n", "industry": "开源生态真实 Issues（GitHub）", "default_region": "欧洲 / 全球开源", "default_bucket": "欧洲 / 英国", "lang": "en", "limit": 3},
    {"name": "GitHub · dify", "kind": "github_issues", "repo": "langgenius/dify", "industry": "开源生态真实 Issues（GitHub）", "default_region": "亚太 / 全球开源", "default_bucket": "中国 / 华语区", "lang": "en", "limit": 3},
    {"name": "GitHub · ollama", "kind": "github_issues", "repo": "ollama/ollama", "industry": "开源生态真实 Issues（GitHub）", "default_region": "全球 / 开源生态", "default_bucket": "其他地区 / 跨国", "lang": "en", "limit": 3},
    {"name": "GitHub · claude-code", "kind": "github_issues", "repo": "anthropics/claude-code", "industry": "开源生态真实 Issues（GitHub）", "default_region": "美国 / 全球开发者", "default_bucket": "美国 / 北美", "lang": "en", "limit": 3},
    {"name": "GitHub · open-webui", "kind": "github_issues", "repo": "open-webui/open-webui", "industry": "开源生态真实 Issues（GitHub）", "default_region": "全球 / 开源生态", "default_bucket": "其他地区 / 跨国", "lang": "en", "limit": 3},
    {"name": "GitHub · twenty", "kind": "github_issues", "repo": "twentyhq/twenty", "industry": "开源生态真实 Issues（GitHub）", "default_region": "欧洲 / 全球 SMB", "default_bucket": "欧洲 / 英国", "lang": "en", "limit": 3},
    {"name": "GitHub · documenso", "kind": "github_issues", "repo": "documenso/documenso", "industry": "开源生态真实 Issues（GitHub）", "default_region": "欧洲 / 全球 B2B", "default_bucket": "欧洲 / 英国", "lang": "en", "limit": 3},
    {"name": "GitHub · invoiceninja", "kind": "github_issues", "repo": "invoiceninja/invoiceninja", "industry": "开源生态真实 Issues（GitHub）", "default_region": "欧美 / 全球 SMB 财务", "default_bucket": "欧洲 / 英国", "lang": "en", "limit": 3},
    # --- Reddit & Community Pain Points (4) ---
    {"name": "Reddit r/SaaS", "kind": "reddit_arctic", "subreddit": "SaaS", "industry": "社区直白痛点（Reddit / V2EX / HN）", "default_region": "欧美 / 全球", "default_bucket": "美国 / 北美", "lang": "en", "limit": 5},
    {"name": "Reddit r/smallbusiness", "kind": "reddit_arctic", "subreddit": "smallbusiness", "industry": "社区直白痛点（Reddit / V2EX / HN）", "default_region": "美国 / 欧美 SMB", "default_bucket": "美国 / 北美", "lang": "en", "limit": 5},
    {"name": "Reddit r/Entrepreneur", "kind": "reddit_arctic", "subreddit": "Entrepreneur", "industry": "社区直白痛点（Reddit / V2EX / HN）", "default_region": "欧美 / 全球", "default_bucket": "美国 / 北美", "lang": "en", "limit": 4},
    {"name": "Ask HN", "kind": "hn", "url": "https://hacker-news.firebaseio.com/v0/askstories.json", "industry": "社区直白痛点（Reddit / V2EX / HN）", "default_region": "全球 / 开发者", "default_bucket": "其他地区 / 跨国", "lang": "en", "limit": 4},
]


def load_sources(out_dir: Path, watchlist_path: Optional[Path] = None) -> List[Dict[str, Any]]:
    """Loads regional/community base feeds and merges enabled GitHub/expert rows from opc_watchlist.json."""
    candidates = [
        watchlist_path,
        out_dir / "opc_watchlist.json",
        out_dir / "config" / "opc_watchlist.json",
        Path(__file__).resolve().parent.parent / "config" / "opc_watchlist.json",
    ]
    wl_path = next((p for p in candidates if p is not None and p.exists()), None)
    if wl_path is None:
        return list(SOURCE_CONFIG)
    try:
        wl = json.loads(wl_path.read_text(encoding="utf-8"))
    except Exception:
        return list(SOURCE_CONFIG)
    base = [
        c for c in SOURCE_CONFIG
        if c.get("kind") != "github_issues" and c.get("industry") != "专家博客与 X 二手精选"
    ]
    for ef in wl.get("expert_feeds", []):
        if ef.get("enabled", True) and ef.get("url"):
            base.append(
                {
                    "name": ef["name"],
                    "kind": "rss",
                    "url": ef["url"],
                    "industry": "专家博客与 X 二手精选",
                    "default_region": ef.get("default_region", "全球 / 专家观点"),
                    "default_bucket": ef.get("default_bucket", "其他地区 / 跨国"),
                    "lang": ef.get("lang", "en"),
                    "limit": int(ef.get("limit", 2)),
                }
            )
    for gh in wl.get("github_issues", []):
        if gh.get("enabled", True) and gh.get("repo"):
            base.append(
                {
                    "name": gh["name"],
                    "kind": "github_issues",
                    "repo": gh["repo"],
                    "industry": "开源生态真实 Issues（GitHub）",
                    "default_region": gh.get("default_region", "全球 / 开源生态"),
                    "default_bucket": gh.get("default_bucket", "其他地区 / 跨国"),
                    "lang": "en",
                    "limit": int(gh.get("limit", 3)),
                }
            )
    return base


def http_get(url: str, extra_headers: Optional[Dict[str, str]] = None, retries: int = 1) -> Optional[str]:
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "application/rss+xml, application/atom+xml, application/xml, application/json, text/xml, */*",
    }
    if extra_headers:
        headers.update(extra_headers)
    req = urllib.request.Request(url, headers=headers)
    for attempt in range(retries + 1):
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
                return resp.read().decode("utf-8", errors="replace")
        except Exception:
            if attempt < retries:
                time.sleep(0.8 * (attempt + 1))
    return None


def strip_tag(tag: str) -> str:
    return tag.split("}", 1)[-1].lower()


def clean_text(text: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(text or "")).strip()


def canonicalize_url(url: str) -> str:
    try:
        p = urllib.parse.urlsplit((url or "").strip())
        host = p.netloc.lower()
        if host.startswith("www."):
            host = host[4:]
        path = re.sub(r"/+$", "", p.path) or "/"
        qs = [
            (k, v)
            for k, v in urllib.parse.parse_qsl(p.query, keep_blank_values=False)
            if k.lower() not in TRACKING_PARAMS
        ]
        qs.sort()
        return f"{host}{path}" + (f"?{urllib.parse.urlencode(qs)}" if qs else "")
    except Exception:
        return (url or "").strip().lower()


def title_tokens(title: str) -> Tuple[Set[str], Set[str]]:
    base = PUBLISHER_SUFFIX_RE.sub("", clean_text(title)).lower()
    latin = {
        w
        for w in re.findall(r"[a-z0-9][a-z0-9+#.-]{1,}", base)
        if len(w) >= 3 and w not in EN_STOPWORDS and not w.isdigit()
    }
    cjk_runs = re.findall(r"[\u4e00-\u9fff\u3040-\u30ff\uac00-\ud7af]+", base)
    cjk_bi: Set[str] = set()
    for run in cjk_runs:
        if len(run) == 1:
            cjk_bi.add(run)
        else:
            for i in range(len(run) - 1):
                cjk_bi.add(run[i : i + 2])
    return latin, cjk_bi


def is_same_event(t1: Tuple[Set[str], Set[str]], t2: Tuple[Set[str], Set[str]]) -> bool:
    l1, c1 = t1
    l2, c2 = t2
    if l1 and l2:
        inter = len(l1 & l2)
        union = len(l1 | l2)
        smaller = min(len(l1), len(l2))
        if inter >= 3 and (inter / union >= 0.45 or (smaller >= 4 and inter / smaller >= 0.72)):
            return True
    if c1 and c2:
        inter = len(c1 & c2)
        union = len(c1 | c2)
        smaller = min(len(c1), len(c2))
        if inter >= 5 and (inter / union >= 0.45 or (smaller >= 6 and inter / smaller >= 0.70)):
            return True
    return False


def fetch_rss_any(cfg: Dict[str, Any]) -> Tuple[str, bool, List[Dict[str, Any]]]:
    raw = http_get(cfg["url"])
    if not raw:
        return cfg["name"], False, []
    try:
        root = ET.fromstring(raw.lstrip("\ufeff \t\r\n"))
    except ET.ParseError:
        return cfg["name"], False, []

    entries = [el for el in root.iter() if strip_tag(el.tag) in ("item", "entry")]
    rows: List[Dict[str, Any]] = []
    for entry in entries:
        title = ""
        link = ""
        pub = ""
        body_blob = ""
        for child in entry:
            ctag = strip_tag(child.tag)
            if ctag == "title" and not title:
                title = clean_text(child.text or "".join(child.itertext()))
            elif ctag == "link" and not link:
                href = child.attrib.get("href", "").strip()
                txt = (child.text or "").strip()
                if child.attrib.get("rel", "alternate") == "alternate" and href:
                    link = href
                elif txt:
                    link = txt
                elif href:
                    link = href
            elif ctag in ("pubdate", "published", "updated", "date") and not pub:
                pub = clean_text(child.text or "")
            elif ctag in ("description", "summary", "encoded", "content") and len(body_blob) < 8000:
                body_blob += " " + (child.text or "".join(child.itertext()))
        if title and link and link.startswith("http"):
            x_urls = list(dict.fromkeys(X_STATUS_RE.findall(body_blob)))[:3]
            rows.append(
                {
                    "source": cfg["name"],
                    "industry": cfg["industry"],
                    "default_region": cfg["default_region"],
                    "default_bucket": cfg["default_bucket"],
                    "lang": cfg["lang"],
                    "title": title,
                    "url": link,
                    "published_at": pub[:16] if pub else "近期",
                    "raw_score": 0,
                    "referenced_x_urls": x_urls,
                }
            )
            if len(rows) >= cfg["limit"]:
                break
    return cfg["name"], len(rows) > 0, rows


def fetch_github_issues(cfg: Dict[str, Any]) -> Tuple[str, bool, List[Dict[str, Any]]]:
    """Fetches recent open non-PR GitHub issues, prioritizing real pain/comments."""
    repo = cfg["repo"]
    global _LAST_GH_SEARCH_TS
    q = urllib.parse.quote(f"repo:{repo} is:issue is:open -label:documentation -label:docs")
    url = f"https://api.github.com/search/issues?q={q}&sort=updated&order=desc&per_page=15"
    headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    if token:
        headers["Authorization"] = f"Bearer {token}"
    with _GH_SEARCH_LOCK:
        wait = (0.25 if token else 0.75) - (time.time() - _LAST_GH_SEARCH_TS)
        if wait > 0:
            time.sleep(wait)
        raw = http_get(url, extra_headers=headers, retries=0)
        _LAST_GH_SEARCH_TS = time.time()
    if not raw:
        fb_url = f"https://api.github.com/repos/{repo}/issues?state=open&sort=updated&direction=desc&per_page=20"
        raw = http_get(fb_url, extra_headers=headers, retries=0)
    if not raw:
        return cfg["name"], False, []
    try:
        parsed = json.loads(raw)
        data = parsed.get("items", []) if isinstance(parsed, dict) else parsed
        if not isinstance(data, list):
            return cfg["name"], False, []
    except json.JSONDecodeError:
        return cfg["name"], False, []

    candidates = []
    for it in data:
        if "pull_request" in it:
            continue
        user_login = (it.get("user") or {}).get("login", "")
        if user_login.endswith("[bot]"):
            continue
        title = clean_text(it.get("title", ""))
        link = (it.get("html_url") or "").strip()
        num = it.get("number", "")
        if not title or not link or len(title) < 12:
            continue
        if re.match(r"^(?:\[?docs\]?|doc)[:\(\s/-]|\btypo\b|broken link|readme", title, re.I):
            continue
        comments = int(it.get("comments", 0))
        reactions = int((it.get("reactions") or {}).get("total_count", 0))
        labels = [lb.get("name", "") for lb in (it.get("labels") or []) if isinstance(lb, dict)]
        sc, _, _ = score_for_opc(title)
        if any(re.search(r"(bug|feature|enhancement|docker|auth|perf|mac)", lb, re.I) for lb in labels):
            sc += 6
        updated = (it.get("updated_at") or "")[:16].replace("T", " ")
        meta_ts = f"#{num} · {comments}评 · {updated[5:]} UTC" if updated else f"#{num} · {comments}评"
        candidates.append(
            (
                sc + min(20, comments * 2 + reactions),
                comments + reactions,
                {
                    "source": cfg["name"],
                    "industry": cfg["industry"],
                    "default_region": cfg["default_region"],
                    "default_bucket": cfg["default_bucket"],
                    "lang": "en",
                    "title": title,
                    "url": link,
                    "published_at": meta_ts,
                    "raw_score": comments + reactions,
                    "referenced_x_urls": [],
                },
            )
        )
    candidates.sort(key=lambda x: (x[0], x[1]), reverse=True)
    rows = [c[2] for c in candidates[: cfg["limit"]]]
    return cfg["name"], len(rows) > 0, rows


def fetch_v2ex(cfg: Dict[str, Any]) -> Tuple[str, bool, List[Dict[str, Any]]]:
    raw = http_get(cfg["url"])
    if not raw:
        return cfg["name"], False, []
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return cfg["name"], False, []
    rows: List[Dict[str, Any]] = []
    for t in data[: cfg["limit"] * 2]:
        title = clean_text(t.get("title", ""))
        url = t.get("url", "").strip()
        if not title or not url:
            continue
        ts = datetime.fromtimestamp(t.get("created", 0), tz=timezone.utc).strftime("%m-%d %H:%M UTC")
        rows.append(
            {
                "source": cfg["name"],
                "industry": cfg["industry"],
                "default_region": cfg["default_region"],
                "default_bucket": cfg["default_bucket"],
                "lang": "zh",
                "title": title,
                "url": url,
                "published_at": ts,
                "raw_score": int(t.get("replies", 0)),
                "referenced_x_urls": [],
            }
        )
        if len(rows) >= cfg["limit"]:
            break
    return cfg["name"], len(rows) > 0, rows


def fetch_hn(cfg: Dict[str, Any]) -> Tuple[str, bool, List[Dict[str, Any]]]:
    raw = http_get(cfg["url"])
    if not raw:
        return cfg["name"], False, []
    try:
        ids = json.loads(raw)[: cfg["limit"]]
    except json.JSONDecodeError:
        return cfg["name"], False, []
    rows: List[Dict[str, Any]] = []
    for sid in ids:
        iraw = http_get(f"https://hacker-news.firebaseio.com/v0/item/{sid}.json")
        if not iraw:
            continue
        try:
            d = json.loads(iraw)
        except json.JSONDecodeError:
            continue
        title = clean_text(d.get("title", ""))
        if not title:
            continue
        url = d.get("url") or f"https://news.ycombinator.com/item?id={sid}"
        ts = datetime.fromtimestamp(d.get("time", 0), tz=timezone.utc).strftime("%m-%d %H:%M UTC")
        rows.append(
            {
                "source": cfg["name"],
                "industry": cfg["industry"],
                "default_region": cfg["default_region"],
                "default_bucket": cfg["default_bucket"],
                "lang": "en",
                "title": title,
                "url": url,
                "published_at": ts,
                "raw_score": int(d.get("score", 0)),
                "referenced_x_urls": [url] if X_STATUS_RE.match(url) else [],
            }
        )
    return cfg["name"], len(rows) > 0, rows


def fetch_reddit_arctic(cfg: Dict[str, Any]) -> Tuple[str, bool, List[Dict[str, Any]]]:
    """Fetches recent posts via Arctic Shift mirror (bypasses datacenter 403/429); picks pain-rich posts first."""
    sub = cfg["subreddit"]
    url = f"https://arctic-shift.photon-reddit.com/api/posts/search?subreddit={sub}&limit=25&sort=desc"
    raw = http_get(url)
    rows: List[Dict[str, Any]] = []
    if raw:
        try:
            posts = json.loads(raw).get("data", [])
            scored_candidates = []
            for p in posts:
                title = clean_text(p.get("title", ""))
                permalink = p.get("permalink", "")
                if not title or len(title) < 15 or p.get("removed_by_category"):
                    continue
                if re.search(r"^(monthly|weekly|daily|success saturday|thankful thursday|self[- ]promotion)", title, re.I):
                    continue
                sc, _, _ = score_for_opc(title)
                if "?" in title:
                    sc += 8
                ts = datetime.fromtimestamp(p.get("created_utc", 0), tz=timezone.utc).strftime("%m-%d %H:%M UTC")
                full_url = f"https://www.reddit.com{permalink}" if permalink else p.get("url", "")
                scored_candidates.append(
                    (
                        sc,
                        int(p.get("num_comments", 0)) + int(p.get("score", 0)),
                        {
                            "source": cfg["name"],
                            "industry": cfg["industry"],
                            "default_region": cfg["default_region"],
                            "default_bucket": cfg["default_bucket"],
                            "lang": "en",
                            "title": title,
                            "url": full_url,
                            "published_at": ts,
                            "raw_score": int(p.get("score", 0)),
                            "referenced_x_urls": [],
                        },
                    )
                )
            scored_candidates.sort(key=lambda x: (x[0], x[1]), reverse=True)
            rows = [x[2] for x in scored_candidates[: cfg["limit"]]]
        except Exception:
            rows = []

    if rows:
        return cfg["name"], True, rows

    q = urllib.parse.quote(f'site:reddit.com/r/{sub} ("looking for" OR "alternative" OR "tool" OR "automate") when:14d')
    fb_cfg = {**cfg, "url": f"https://news.google.com/rss/search?q={q}&hl=en-US&gl=US&ceid=US:en"}
    return fetch_rss_any(fb_cfg)


def dispatch_source(cfg: Dict[str, Any]) -> Tuple[str, bool, List[Dict[str, Any]]]:
    kind = cfg["kind"]
    if kind == "rss":
        return fetch_rss_any(cfg)
    if kind == "github_issues":
        return fetch_github_issues(cfg)
    if kind == "v2ex":
        return fetch_v2ex(cfg)
    if kind == "hn":
        return fetch_hn(cfg)
    if kind == "reddit_arctic":
        return fetch_reddit_arctic(cfg)
    return cfg["name"], False, []


def detect_region(title: str, default_region: str, default_bucket: str, lang: str) -> Tuple[str, str]:
    text = title.lower()
    if lang == "zh":
        if re.search(r"(美国|美联储|华尔街|特朗普|硅谷|英伟达|openai|anthropic|claude)", text):
            return "中国视角 · 美国", "美国 / 北美"
        if re.search(r"(欧洲|欧盟|德国|法国|英国)", text):
            return "中国视角 · 欧洲", "欧洲 / 英国"
        if re.search(r"(日本|东京|日元|韩国|首尔)", text):
            return "中国视角 · 日韩", "日本" if re.search(r"(日本|东京|日元)", text) else "韩国"
        return default_region, default_bucket
    if lang in ("ja", "ko"):
        return default_region, default_bucket
    # Keep GitHub repo rows pinned to their ecosystem bucket instead of noisy keyword hijacks
    if any(k in default_region for k in ("开源", "SMB", "B2B", "独立开发", "全球开发者")):
        return default_region, default_bucket
    for pattern, region, bucket in REGION_RULES:
        if re.search(pattern, text):
            return region, bucket
    return default_region, default_bucket


def score_for_opc(title: str) -> Tuple[int, List[str], str]:
    score = 12
    matched: List[str] = []
    angles: List[str] = []
    for pattern, weight, angle in PAIN_AND_BIZ_RULES:
        m = re.search(pattern, title, re.I)
        if m:
            score += weight
            matched.append(m.group(0))
            angles.append(angle)
    best_angle = angles[0] if angles else "泛热点追踪（适合作内容选题）"
    return min(score, 100), list(dict.fromkeys(matched)), best_angle


def enrich_and_score(
    raw_rows: List[Dict[str, Any]],
    enrich_map: Dict[str, Dict[str, str]],
) -> Tuple[List[SignalItem], int, List[Dict[str, Any]]]:
    """Scores rows and runs 2-stage dedup: canonical URL + cross-outlet event clustering."""
    scored_items: List[SignalItem] = []
    for row in raw_rows:
        title = clean_text(row.get("title", ""))
        if not title:
            continue
        c_score, matched, angle = score_for_opc(title)
        if row.get("source", "").startswith("GitHub ·") and int(row.get("raw_score", 0)) >= 10:
            c_score = min(100, c_score + 8)
        meta = enrich_map.get(title, {})
        lang = row.get("lang", "en")
        auto_reg, auto_bkt = detect_region(
            title,
            row.get("default_region") or row.get("region") or "全球",
            row.get("default_bucket") or row.get("region_bucket") or "其他地区 / 跨国",
            lang,
        )
        scored_items.append(
            SignalItem(
                source=row["source"],
                industry=meta.get("industry") or row["industry"],
                region=meta.get("region") or row.get("region") or auto_reg,
                region_bucket=meta.get("region_bucket") or row.get("region_bucket") or auto_bkt,
                lang=lang,
                title=title,
                title_zh=meta.get("title_zh") or row.get("title_zh") or "",
                url=row["url"],
                published_at=row.get("published_at", "近期"),
                raw_score=int(row.get("raw_score", 0)),
                commercial_score=c_score,
                matched_signals=matched,
                opc_angle=meta.get("opc_angle") or angle,
                merged_count=int(row.get("merged_count", 1)),
                related_sources=list(row.get("related_sources", [])),
                referenced_x_urls=list(row.get("referenced_x_urls", [])),
            )
        )

    # Sort highest-value records first so clusters keep the best anchor headline
    scored_items.sort(key=lambda x: (x.commercial_score, x.raw_score, len(x.referenced_x_urls)), reverse=True)

    kept: List[SignalItem] = []
    kept_tokens: List[Tuple[Set[str], Set[str]]] = []
    url_index: Dict[str, int] = {}
    prefix_index: Dict[str, int] = {}
    folded_count = 0

    for item in scored_items:
        curl = canonicalize_url(item.url)
        prefix = re.sub(r"[\W_]+", "", PUBLISHER_SUFFIX_RE.sub("", item.title).lower())[:48]
        toks = title_tokens(item.title)

        match_idx: Optional[int] = None
        if curl in url_index:
            match_idx = url_index[curl]
        elif prefix and prefix in prefix_index:
            match_idx = prefix_index[prefix]
        else:
            for idx, existing_toks in enumerate(kept_tokens):
                # Avoid collapsing two unrelated issues in the same GitHub repository
                if item.source == kept[idx].source and item.source.startswith("GitHub ·"):
                    continue
                if is_same_event(toks, existing_toks):
                    match_idx = idx
                    break

        if match_idx is not None:
            folded_count += 1
            anchor = kept[match_idx]
            anchor.merged_count += 1
            if item.source != anchor.source and item.source not in anchor.related_sources:
                anchor.related_sources.append(item.source)
            for xu in item.referenced_x_urls:
                if xu not in anchor.referenced_x_urls:
                    anchor.referenced_x_urls.append(xu)
            if not anchor.title_zh and item.title_zh:
                anchor.title_zh = item.title_zh
            continue

        new_idx = len(kept)
        kept.append(item)
        kept_tokens.append(toks)
        url_index[curl] = new_idx
        if prefix:
            prefix_index[prefix] = new_idx

    clusters = [
        {
            "primary_title": it.title,
            "primary_source": it.source,
            "merged_count": it.merged_count,
            "related_sources": it.related_sources,
        }
        for it in kept
        if it.merged_count > 1
    ]
    return kept, folded_count, clusters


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
    rows = []
    for it in items:
        nid = str(it.get("note_id", ""))
        zh = (enrich_map.get(f"cn:{nid}", {}) or {}).get("title_zh", "") or it.get("title_zh", "")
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
  .opp-body-split, .ksf-split, .rej-grid, .note-split {{ grid-template-columns: 1fr; gap: 20px; }}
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


def main() -> None:
    parser = argparse.ArgumentParser(description="OPC Global Multilingual Hotspot & Demand Radar v0.6")
    parser.add_argument("--from-cache", action="store_true", help="Re-score, re-cluster, and render from existing opc_signals_global.json")
    parser.add_argument("--watchlist", type=Path, default=None, help="Path to opc_watchlist.json")
    parser.add_argument("--public-mode", action="store_true", help="Omit long verbatim third-party Community Notes text when Chinese digest exists")
    parser.add_argument("--publish-dir", type=Path, default=None, help="Publish static GitHub Pages bundle (index.html, archive/, .nojekyll, robots.txt)")
    parser.add_argument("--edition-date", default=None, help="Override archive date YYYY-MM-DD")
    args = parser.parse_args()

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