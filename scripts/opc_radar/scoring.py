"""Text normalization, URL canonicalization, enrichment lookup, scoring, and deduplication."""

from __future__ import annotations

import html
import re
import urllib.parse
from typing import Any, Dict, List, Optional, Set, Tuple

from .config import (
    EN_STOPWORDS,
    PAIN_AND_BIZ_RULES,
    PUBLISHER_SUFFIX_RE,
    REGION_RULES,
    TRACKING_PARAMS,
    SignalItem,
)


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


# Ordered intent rules cap topic accumulation. A title can nominate a lead, never verify it.
INTENTS = (
    ("promotion", r"looking for (?:brutal |honest )?feedback|feedback on (?:my|our)|show hn:|(?:i|we) (?:built|made|launched)|求反馈|自荐|个人接单|远程接单|我也做了|我做了|作ってみた|만들었습니다", 8, "供给展示 · 仅作竞品观察"),
    ("supply", r"\bfree .{0,60}(?:template|agent|tool)|免费.{0,20}(模板|工具)|量产|投产|出厂价|代工厂|贴牌供应|产能扩张", 22, "供给线索 · 核价与交付"),
    ("buyer", r"request for (?:quotation|proposal)|\brfq\b|invitation to tender|(?:need|looking for|seeking) (?:a |an |new )*(?:supplier|manufacturer|vendor)|willing to pay|项目外包|采购公告|询价|招标|求购|寻找供应商|有偿求|見積もり依頼|仕入先募集|견적 요청|공급업체 모집", 68, "采购意向 · 核实预算与资格"),
    ("switch", r"(?:looking for|need|seeking) (?:a |an )?(replacement|alternative)|switching from|we pay|currently paying|换货代|找替代|求平替|乗り換え|교체하려", 60, "替换意向 · 核实原有支出"),
    ("loss", r"lost .{0,25}chargeback|charged twice|missed orders?|退货率上升|拒付失败|重复扣费|漏单|二重請求|이중 결제", 58, "损失线索 · 核实原因和频次"),
    ("risk", r"recalls?\b|product safety (report|alert)|召回|リコール|리콜", 40, "风险提示 · 核对批次与范围"),
)


def classify_intent(title: str) -> str:
    return next((name for name, pattern, *_ in INTENTS if re.search(pattern, title, re.I)), "context")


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
    intent = classify_intent(title)
    for name, pattern, base, label in INTENTS:
        if name == intent:
            score = base + (min(20, (score - 12) // 3) if base >= 50 else 0)
            matched.insert(0, re.search(pattern, title, re.I).group())
            return score, list(dict.fromkeys(matched)), label
    return min(score, 49), list(dict.fromkeys(matched)), best_angle


EnrichIndex = Tuple[Dict[str, Dict[str, Any]], Dict[str, Dict[str, Any]], Dict[str, Dict[str, Any]]]


def build_enrich_index(enrich_map: Optional[Dict[str, Dict[str, Any]]]) -> EnrichIndex:
    """Indexes enrich entries by raw key, canonical URL, and whitespace-normalized title.

    Supported key forms:
    - ``https://...`` or ``http://...`` (matched via ``canonicalize_url``; highest priority)
    - ``url:<url-or-canonical-key>`` (explicit URL key prefix; highest priority)
    - ``cn:<note_id>`` (X Community Notes item digest key)
    - Raw or cleaned item title string (legacy/fallback match)
    """
    raw_map: Dict[str, Dict[str, Any]] = {}
    url_map: Dict[str, Dict[str, Any]] = {}
    clean_title_map: Dict[str, Dict[str, Any]] = {}
    if not enrich_map:
        return raw_map, url_map, clean_title_map
    for key, val in enrich_map.items():
        if not isinstance(key, str) or not isinstance(val, dict):
            continue
        raw_map[key] = val
        if key.startswith(("http://", "https://")):
            curl = canonicalize_url(key)
            if curl:
                url_map[curl] = val
        elif key.startswith("url:"):
            raw_u = key[4:].strip()
            curl = canonicalize_url(raw_u) if "://" in raw_u else raw_u.lower().removeprefix("www.").rstrip("/")
            if curl:
                url_map[curl] = val
        elif not key.startswith("cn:"):
            ck = clean_text(key)
            if ck and ck not in clean_title_map:
                clean_title_map[ck] = val
    return raw_map, url_map, clean_title_map


def lookup_enrich(
    index: EnrichIndex,
    *,
    url: str = "",
    title: str = "",
    note_id: str = "",
) -> Dict[str, Any]:
    """Resolves enrichment metadata with deterministic precedence.

    - When ``note_id`` is provided (X Community Notes): ``cn:<note_id>`` overrides canonical tweet URL.
    - For regular signals: canonical URL overrides exact title, which overrides cleaned title.
    """
    raw_map, url_map, clean_title_map = index
    url_meta = url_map.get(canonicalize_url(url), {}) if url else {}
    if note_id:
        cn_meta = raw_map.get(f"cn:{note_id}", {})
        if url_meta and cn_meta:
            return {**url_meta, **cn_meta}
        return cn_meta or url_meta
    title_meta = raw_map.get(title) or (clean_title_map.get(clean_text(title)) if title else None) or {}
    if title_meta and url_meta:
        return {**title_meta, **url_meta}
    return url_meta or title_meta


def enrich_and_score(
    raw_rows: List[Dict[str, Any]],
    enrich_map: Dict[str, Dict[str, str]],
) -> Tuple[List[SignalItem], int, List[Dict[str, Any]]]:
    """Scores rows and runs 2-stage dedup: canonical URL + cross-outlet event clustering."""
    enrich_index = build_enrich_index(enrich_map)
    scored_items: List[SignalItem] = []
    for row in raw_rows:
        title = clean_text(row.get("title", ""))
        if not title:
            continue
        c_score, matched, angle = score_for_opc(title)
        intent = classify_intent(title)
        if intent == "context" and row["source"].startswith("GitHub ·") and int(row.get("raw_score", 0)) >= 10:
            c_score = min(49, c_score + 8)
        if row["source"] == "Contracts Finder":
            intent, c_score, angle = "buyer", 70, "公开货物招标 · 核对投标资格"
        elif row["source"] in ("HelloGitHub 月刊", "掘金 · 替代工具"):
            intent, c_score, angle = "supply", 22, "替代与竞争 · 不计买家意向"
        meta = lookup_enrich(enrich_index, url=row.get("url", ""), title=title)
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
                intent=intent,
                opc_angle=angle,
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
