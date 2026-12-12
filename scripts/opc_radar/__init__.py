"""OPC Global Multilingual Hotspot & Demand Radar package (v1.0).

Pure Python 3 standard-library pipeline split into focused modules:
- ``config``: constants, ``SignalItem``, heuristic rules, base 20 feeds, and watchlist loader.
- ``scoring``: normalization, canonical URL lookup (with title fallback), scoring, and 2-stage dedup.
- ``fetchers``: concurrent RSS/Atom, GitHub Issues, V2EX, HN, and Reddit (Arctic Shift) fetchers.
- ``render``: static zero-JS editorial HTML report and 2 inline SVG charts.
- ``publish``: GitHub Pages bundle writer (``index.html``, ``archive/``, ``.nojekyll``, ``robots.txt``).
"""

from .config import (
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
    load_sources,
)
from .fetchers import (
    dispatch_source,
    fetch_github_issues,
    fetch_hn,
    fetch_reddit_arctic,
    fetch_rss_any,
    fetch_v2ex,
    http_get,
    install_ipv4_first,
)
from .publish import extract_edition_date, publish_static_site, render_archive_index
from .render import (
    build_svg_bar_chart,
    render_html_report,
    render_logic_chain_block,
    render_merchant_brief,
    render_x_notes_section,
)
from .scoring import (
    build_enrich_index,
    canonicalize_url,
    clean_text,
    detect_region,
    enrich_and_score,
    is_same_event,
    lookup_enrich,
    score_for_opc,
    strip_tag,
    title_tokens,
)

__version__ = "1.0.0"

__all__ = [
    "EN_STOPWORDS",
    "PAIN_AND_BIZ_RULES",
    "PUBLISHER_SUFFIX_RE",
    "REGION_RULES",
    "SOURCE_CONFIG",
    "TIMEOUT",
    "TRACKING_PARAMS",
    "USER_AGENT",
    "X_STATUS_RE",
    "SignalItem",
    "__version__",
    "build_enrich_index",
    "build_svg_bar_chart",
    "canonicalize_url",
    "clean_text",
    "detect_region",
    "dispatch_source",
    "enrich_and_score",
    "extract_edition_date",
    "fetch_github_issues",
    "fetch_hn",
    "fetch_reddit_arctic",
    "fetch_rss_any",
    "fetch_v2ex",
    "http_get",
    "install_ipv4_first",
    "is_same_event",
    "load_sources",
    "lookup_enrich",
    "publish_static_site",
    "render_archive_index",
    "render_html_report",
    "render_logic_chain_block",
    "render_merchant_brief",
    "render_x_notes_section",
    "score_for_opc",
    "strip_tag",
    "title_tokens",
]
