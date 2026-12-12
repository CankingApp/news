"""Static defaults, heuristics rules, dataclass model, and watchlist loader (v1.0)."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

USER_AGENT = "OPC-News/1.0 (+https://github.com/CankingApp/news)"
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
    intent: str = "context"
    merged_count: int = 1
    related_sources: List[str] = field(default_factory=list)
    referenced_x_urls: List[str] = field(default_factory=list)


PAIN_AND_BIZ_RULES: List[Tuple[str, int, str]] = [
    # Direct willingness-to-pay / pain queries
    (r"\b(how do i|how do you|looking for|need a tool|anyone know|anyone using|frustrated|hate paying|willing to pay|wish there|recommend a|stop using|sick of|what software|what tool)\b", 30, "求助或讨论 · 意向待核"),
    (r"\b(chargeback\w*|payments? problem|dispute\w*|most annoying|proof of delivery|fraud|scam)\b", 30, "支付与争议线索"),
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
    # Cross-border trade, customs, freight, sourcing & supply-chain arbitrage
    (r"\b(customs|import duty|export ban|export control\w*|de minimis|freight|container rate\w*|shipping delay\w*|port strike|sourcing|moq\b|oem\b|odm\b|white[- ]?label|dropship\w*|cross[- ]?border|vat\b|reverse charge|e[- ]?invoic\w*|xrechnung|zugferd|hs code|warehouse|fulfillment|supplier\w*|manufacturer\w*|re-?shor\w*|nearshor\w*)\b", 24, "跨境外贸 / 关税清关 / 供应链信息差"),
    (r"(外贸|跨境电商|独立站|清关|报关|海运|空运|运费|货代|海外仓|代工|贴牌|白牌|工厂|打样|起订量|选品|询盘|退税|结汇|汇兑|退货率|拒付|电子发票|反倾销|原产地)", 24, "中国↔海外外贸与供应链机会"),
    (r"(越境EC|通関|輸入|輸出規制|送料|物流|仕入れ|OEM|製造元|関税率|インボイス|해외직구|통관|수입|수출규제|물류|공급업체|원산지|반품)", 22, "日韩跨境贸易与供应链信号"),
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
    if watchlist_path is not None and not watchlist_path.is_file():
        raise FileNotFoundError(watchlist_path)
    candidates = [
        watchlist_path,
        out_dir / "opc_watchlist.json",
        out_dir / "config" / "opc_watchlist.json",
        Path(__file__).resolve().parent.parent.parent / "config" / "opc_watchlist.json",
        Path(__file__).resolve().parent.parent / "config" / "opc_watchlist.json",
    ]
    wl_path = next((p for p in candidates if p is not None and p.exists()), None)
    if wl_path is None:
        return list(SOURCE_CONFIG)
    wl = json.loads(wl_path.read_text(encoding="utf-8"))
    base = [
        c for c in SOURCE_CONFIG
        if c.get("kind") != "github_issues" and c.get("industry") != "专家博客与 X 二手精选"
    ]
    for feed in wl.get("trade_feeds", []):
        if feed.get("enabled", True):
            base.append({"kind": "rss", **feed})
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
