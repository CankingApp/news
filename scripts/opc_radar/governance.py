"""Local evidence contract and replayable, per-edition decision journal."""
from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
from collections import Counter
from datetime import datetime, timedelta
from html.parser import HTMLParser
from urllib.parse import urlsplit

from .scoring import build_enrich_index, canonicalize_url, enrich_and_score, lookup_enrich

LEVELS = ("", "单侧线索", "双侧有信号", "差异有据", "交易条件有据", "结果有据")
STEPS = ("事实", "摩擦", "差异", "付费", "交付", "结果")
STANCES = ("仅作观察", "先核验再掏钱", "小额试单", "可立刻推进", "直接 Pass")
CLOSED = ("证伪", "过期", "官方解决", "放弃", "已成交", "已节省")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def save(path, value):
    with tempfile.NamedTemporaryFile("w", dir=path.parent, encoding="utf-8", delete=False) as f:
        json.dump(value, f, ensure_ascii=False, indent=2)
        f.write("\n")
    os.replace(f.name, path)


def fingerprint(snapshot, status, digest):
    data = json.dumps([snapshot, status, digest], sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(data.encode()).hexdigest()


def words(text):
    return isinstance(text, str) and bool(text.strip())


def fields(row, names):
    for name in names.split():
        require(isinstance(row, dict) and words(row.get(name)), f"缺少文本字段 {name}")


def sequence(row, key, minimum=1):
    values = row.get(key)
    require(isinstance(values, list) and len(values) >= minimum, f"{key} 至少需要 {minimum} 项")
    return values


def safe(url):
    require(words(url), "缺少原文链接")
    part = urlsplit(url)
    require(part.scheme in ("https", "http") and part.hostname and part.username is None
            and not re.search(r"[\s\\]", url), "引用链接必须为公开 HTTP(S) URL")
    return canonicalize_url(url)


class OpenLeads(HTMLParser):
    """Recover public follow-up headings on a new runner, never private outcomes."""

    def __init__(self):
        super().__init__()
        self.titles = {}
        self.current = None

    def handle_starttag(self, tag, attrs):
        anchor = dict(attrs).get("id", "")
        if tag in ("h3", "strong") and re.fullmatch(r"lead-[a-z0-9][a-z0-9-]{1,63}", anchor):
            self.current = anchor[5:]

    def handle_data(self, data):
        if self.current:
            self.titles[self.current] = data

    def handle_endtag(self, tag):
        if tag in ("h3", "strong"):
            self.current = None


def public_followups(folder, day, after):
    archive = folder.parent / "docs" / "archive"
    previous = max((p for p in archive.glob("????-??-??.html") if after < p.stem < day),
                   default=None)
    if previous is None:
        return None
    parser = OpenLeads()
    parser.feed(previous.read_text(encoding="utf-8"))
    return {key: dict(title=title, state="待复查", first_seen=previous.stem, last_seen=previous.stem,
                      review_on=day, action="查阅上期公开记录并核对原文", archive=previous.name)
            for key, title in parser.titles.items()}


def history(folder, day):
    path = folder / "decision_journal.json"
    journal = read(path) if path.exists() else {}
    latest, seen = {}, set()
    for date, entry in sorted(journal.items()):
        if date < day:
            latest.update(entry["decisions"])
            seen.update(entry["urls"])
    # If another runner produced a newer archive, it supersedes our outstanding list.
    after = max((date for date in journal if date < day), default="")
    public = public_followups(folder, day, after)
    if public is not None:
        latest = {k: latest.get(k, v) if latest.get(k, {}).get("state") not in CLOSED else v
                  for k, v in public.items()}
    return journal, latest, seen


def prepare(folder, snapshot, status, digest):
    """Give the editor leads, outstanding tasks and source yield. No private data enters HTML."""
    day = snapshot["captured_at"][:10]
    journal, latest, seen = history(folder, day)
    profile = folder / "merchant_profile.json"
    keywords = read(profile).get("keywords", []) if profile.exists() else []
    leads = []
    items, _, _ = enrich_and_score(snapshot["items"], {})
    for item in items:
        row = vars(item)
        matches = [k for k in keywords if words(k) and k.casefold() in row["title"].casefold()]
        leads.append(dict(url=row["url"], title=row["title"], source=row["source"],
                          intent=row["intent"], score=row["commercial_score"], new=canonicalize_url(row["url"]) not in seen,
                          matches=matches))
    leads.sort(key=lambda r: (bool(r["matches"]), r["new"]), reverse=True)
    yield_by_source = Counter()
    for date, entry in journal.items():
        if date < day:
            yield_by_source.update(entry["cited"])
    save(folder / "review_queue.json", dict(
        snapshot_id=fingerprint(snapshot, status, digest), captured_at=snapshot["captured_at"],
        open_reviews={k: v for k, v in latest.items() if v["state"] not in CLOSED},
        prior_citations=yield_by_source, leads=leads))


def validate_opportunity(opp, sources):
    fields(opp, "id title buyer budget alternative info_gap trade_mechanism effort stop_if change")
    require(re.fullmatch(r"[a-z0-9][a-z0-9-]{1,63}", opp["id"]), "需要稳定的英文短 ID")
    require(opp["effort"] in ("查资料", "访谈", "样单", "实测"), "缺少验证方式")
    refs = {}
    for sig in sequence(opp, "signals"):
        fields(sig, "url side")
        key = safe(sig["url"])
        require(key in sources and key not in refs, "引用缺失或重复")
        require(sig["side"] in ("china", "overseas"), "必须按实际事件标明市场")
        refs[key] = sig["side"]
        sig.update(sources[key])
    both = len(set(refs.values())) == 2
    require(opp.get("gap_type") == ("bidirectional" if both else "one_sided_pending"), "市场覆盖与引用不符")
    if both:
        require(len({sig["source"] for sig in opp["signals"]}) >= 2, "双侧需要独立来源")
    chain = sequence(opp, "evidence_chain")
    require([r.get("step") for r in chain] == list(STEPS), "证据环节不完整或顺序错误")
    verified = set()
    used = set()
    for row in chain:
        fields(row, "claim source_or_check status")
        require(row["status"] in ("verified", "unverified"), "未知证据状态")
        if row["status"] == "unverified":
            require(not row.get("urls"), "待验证环节只写核验动作")
            require(row["source_or_check"].strip() not in ("待查证", "待验证", "未知"), "需要具体核验动作")
            continue
        keys = {safe(url) for url in sequence(row, "urls")}
        require(keys <= refs.keys(), "已证实的判断缺少对应原文")
        if row["step"] == "差异":
            require(len({refs[k] for k in keys}) == 2, "跨市场差异需要双方证据")
        if row["step"] in ("付费", "结果"):
            require(any(sources[k]["intent"] not in ("promotion", "supply", "note") for k in keys),
                    "推广、供给或社区注释不能单独证明付款或结果")
        used.update(keys)
        verified.add(row["step"])
    require("事实" in verified and used == refs.keys(), "事实未证实或存在未使用的信号")
    require("结果" not in verified or {"交付", "付费"} <= verified, "结果缺少交付或付费依据")
    level = 2 if both else 1
    if {"差异", "摩擦"} <= verified:
        level = 3
        if {"付费", "交付"} <= verified:
            level = 5 if "结果" in verified else 4
    opp["level"] = level
    verdict = opp["merchant_verdict"]
    stance = verdict.get("stance")
    require(stance in STANCES, "未知商人立场")
    require(stance != "小额试单" or level >= 3, "未证明差异，不建议试单")
    require(stance != "可立刻推进" or level >= 4, "付费和交付未证实")
    for name in ("verify_before_spend", "dont_spend_on", "cashflow_risks"):
        values = sequence(verdict, name, 2 if name == "verify_before_spend" else 1)
        require(all(words(v) for v in values), "核验与止损不得留空")


def review(folder):
    snapshot = read(folder / "opc_signals_global.json")
    status = read(folder / "opc_source_status.json")
    enrich = read(folder / "opc_signal_enrich_global.json")
    report = read(folder / "opc_insights_global.json")
    path = folder / "x_community_notes_digest.json"
    digest = read(path) if path.exists() else None
    captured = snapshot["captured_at"]
    day = datetime.strptime(captured[:16], "%Y-%m-%d %H:%M").date()
    require(report.get("snapshot_id") == fingerprint(snapshot, status, digest), "洞察与主线或 X 快照不一致")
    require(snapshot["items"] and status and all(isinstance(n, int) and n >= 0 for n in status.values()),
            "空快照或来源状态无效")
    require(sum(status.values()) == len(snapshot["items"]) + snapshot["folded_duplicates"],
            "来源计数与快照不一致")
    items, _, _ = enrich_and_score(snapshot["items"], enrich)
    require(len(items) == len(snapshot["items"]), "快照含重复或空信号，请重新采集")
    sources = {}
    for item in items:
        require(status.get(item.source, 0) > 0, "来源与快照不符")
        require(item.lang == "zh" or re.search("[一-鿿]", item.title_zh), f"缺中文导读 {item.title}")
        for url in item.referenced_x_urls:
            safe(url)
        sources[safe(item.url)] = dict(title=item.title_zh or item.title, region=item.region, source=item.source, intent=item.intent)
    idx = build_enrich_index(enrich)
    for note in (digest or {}).get("items", [])[:10]:
        url = note["tweet_url"]
        zh = lookup_enrich(idx, url=url, note_id=str(note["note_id"])).get("title_zh", "")
        require(re.search("[一-鿿]", zh) and zh != note.get("note_summary"), "X 缺原创中文导读")
        sources[safe(url)] = dict(title=zh, region="延迟快照", source="Community Notes", intent="note")
    fields(report, "headline")
    brief = report["merchant_brief"]
    for name in ("do_watch", "dont_buy", "save", "protect"):
        require(all(words(s) for s in sequence(brief, name)), f"{name} 不能为空")
    cited = set()

    def cite(row):
        keys = {safe(url) for url in sequence(row, "urls")}
        require(keys <= sources.keys(), "简报或否决依据不在快照中")
        cited.update(keys)

    cite(brief)
    for row in sequence(report, "rejected", 0):
        fields(row, "topic reason region")
        cite(row)
    journal, latest, seen = history(folder, str(day))
    decisions = {}
    for opp in sequence(report, "opportunities", 0):
        validate_opportunity(opp, sources)
        key = opp["id"]
        require(key not in decisions, "重复机会 ID")
        cited.update(safe(s["url"]) for s in opp["signals"])
        verdict = opp["merchant_verdict"]
        state = {"小额试单": "试验", "可立刻推进": "推进", "直接 Pass": "放弃"}.get(verdict["stance"], "待核验")
        decisions[key] = dict(title=opp["title"], state=state, level=opp["level"], change=opp["change"],
                              action=verdict["verify_before_spend"][0], stop_if=opp["stop_if"],
                              first_seen=latest.get(key, {}).get("first_seen", str(day)), last_seen=str(day),
                              review_on=str(day + timedelta(days=1)))
    for row in sequence(report, "reviews", 0):
        fields(row, "id state change")
        key = row["id"]
        require(key in latest and key not in decisions and row["state"] in (*CLOSED, "待核验"), "复盘 ID 或状态不合法")
        if row["state"] != "待核验" or row.get("urls"):
            cite(row)
        if row["state"] in ("已成交", "已节省"):
            fields(row, "outcome_basis")
            require(any(sources[safe(u)]["intent"] not in ("promotion", "supply", "note")
                        for u in row["urls"]), "缺少实际结果凭据")
        decisions[key] = dict(latest[key], change=row["change"], state=row["state"],
                              outcome_basis=row.get("outcome_basis", ""), urls=row.get("urls", []),
                              review_on=str(day + timedelta(days=1)))
    due = {k for k, v in latest.items() if v["state"] not in CLOSED and v["review_on"] <= str(day)}
    require(due <= decisions.keys(), "未复盘到期机会 " + ", ".join(sorted(due - decisions.keys())))
    report["changes"] = [dict(id=k, title=d["title"], state=d["state"], change=d["change"],
                              previous=latest[k]["state"], urls=d.get("urls", []))
                         for k, d in decisions.items() if k in latest]
    report["carried_urls"] = {i.url for i in items if safe(i.url) in seen}
    report["new_count"] = len(items) - len(report["carried_urls"])
    journal[str(day)] = dict(decisions=decisions, urls=sorted(sources),
                             cited=Counter(sources[key]["source"] for key in sorted(cited)))
    return items, status, report, captured, snapshot["folded_duplicates"], digest, enrich, journal
