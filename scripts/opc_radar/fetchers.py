"""Concurrent multilingual feed and API fetchers with IPv4-first socket handling."""

from __future__ import annotations

import json
from datetime import datetime, timezone
import os
import re
import socket
import threading
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from typing import Any, Dict, List, Optional, Tuple

from .config import TIMEOUT, USER_AGENT, X_STATUS_RE
from .scoring import clean_text, score_for_opc, strip_tag

_ORIG_GETADDRINFO = socket.getaddrinfo
_IPV4_INSTALLED = False
_GH_SEARCH_LOCK = threading.Lock()
_LAST_GH_SEARCH_TS = 0.0


def _ipv4_first_getaddrinfo(host, port, family=0, type=0, proto=0, flags=0):
    res = _ORIG_GETADDRINFO(host, port, family, type, proto, flags)
    v4 = [r for r in res if r[0] == socket.AF_INET]
    return v4 or res


def install_ipv4_first() -> None:
    """Prefers IPv4 sockets once per process to avoid IPv6 stalls on some RSS hosts (e.g. Substack)."""
    global _IPV4_INSTALLED
    if not _IPV4_INSTALLED:
        socket.getaddrinfo = _ipv4_first_getaddrinfo
        _IPV4_INSTALLED = True


install_ipv4_first()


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
        if cfg.get("include") and not re.search(cfg["include"], title, re.I):
            continue
        if title and link.startswith(("http://", "https://")):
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
                    "published_at": pub or "日期待查证",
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


def fetch_tenders(cfg: Dict[str, Any]) -> Tuple[str, bool, List[Dict[str, Any]]]:
    """Only active goods notices with a future deadline and an official document."""
    releases = json.loads(http_get(cfg["url"]) or "{}").get("releases", [])
    rows = []
    for release in releases:
        tender = release.get("tender", {})
        if tender.get("status") != "active" or tender.get("mainProcurementCategory") != "goods":
            continue
        end = tender.get("tenderPeriod", {}).get("endDate", "")
        try:
            if datetime.fromisoformat(end.replace("Z", "+00:00")) <= datetime.now(timezone.utc):
                continue
        except (ValueError, TypeError):
            continue
        url = next((d["url"] for d in tender.get("documents", [])
                    if d.get("url", "").startswith("https://www.contractsfinder.service.gov.uk/Notice/")), "")
        if not url or not tender.get("title"):
            continue
        rows.append(dict(source=cfg["name"], industry=cfg["industry"], lang=cfg["lang"],
                         default_region=cfg["default_region"], default_bucket=cfg["default_bucket"],
                         url=url, title=tender["title"], published_at=release["date"] + " · 截止 " + end))
        if len(rows) >= cfg["limit"]:
            break
    return cfg["name"], bool(rows), rows


def _dispatch_source(cfg: Dict[str, Any]) -> Tuple[str, bool, List[Dict[str, Any]]]:
    kind = cfg["kind"]
    if kind == "ocds":
        return fetch_tenders(cfg)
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


def dispatch_source(cfg: Dict[str, Any]) -> Tuple[str, bool, List[Dict[str, Any]]]:
    """Isolate malformed upstream records without hiding programmer errors."""
    try:
        return _dispatch_source(cfg)
    except (ValueError, TypeError, KeyError, AttributeError, OverflowError, OSError) as exc:
        print(f"Invalid source response: {cfg['name']} ({type(exc).__name__})")
        return cfg["name"], False, []
