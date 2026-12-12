#!/usr/bin/env python3
"""Pre-push quality, static-HTML, governance, and secret-hygiene verifier.

Pure Python 3 standard library; safe to run with zero network calls or mutations.
Exit code 0 indicates all checks passed; non-zero lists every violation.
"""

from __future__ import annotations

import argparse
import json
import py_compile
import re
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "scripts"
DOCS_DIR = REPO_ROOT / "docs"
CONFIG_WATCHLIST = REPO_ROOT / "config" / "opc_watchlist.json"
MANIFEST_PATH = DOCS_DIR / "archive" / "manifest.json"

ALLOWED_MANIFEST_KEYS = {
    "date",
    "file",
    "captured_at",
    "headline",
    "total_signals",
    "ok_sources",
    "total_sources",
    "non_us_pct",
    "x_cn_unique",
}

REQUIRED_ROOT_FILES = [
    "AGENTS.md",
    "README.md",
    "LICENSE",
    "DISCLAIMER.md",
    ".gitignore",
    "config/opc_watchlist.json",
    "scripts/opc_radar/__init__.py",
    "scripts/opc_radar_demo.py",
    "scripts/x_community_notes_radar.py",
    "docs/.nojekyll",
    "docs/robots.txt",
    "docs/index.html",
    "docs/archive/index.html",
    "docs/archive/manifest.json",
]

REQUIRED_GITIGNORE_PROBES = [
    ".secrets/token_file",
    "opc_signals_global.json",
    "opc_source_status.json",
    "opc_insights_global.json",
    "opc_signal_enrich_global.json",
    "x_community_notes_digest.json",
    "x_community_notes_digest.md",
    "data/snapshot.json",
    "notes-00000.zip",
    "notes-00000.tsv",
    "sample.parquet",
    "secret.token",
    ".env.local",
]

SECRET_PATTERNS = [
    ("GitHub fine-grained PAT", re.compile(r"github_pat_[A-Za-z0-9_]{10,}")),
    ("GitHub classic token", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}")),
    ("Embedded URL credentials", re.compile(r"https?://[^/\s:@]+:[^/\s:@]+@github\.com")),
    ("Private key header", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----")),
    ("Hardcoded sandbox working_dir", re.compile(r"/working_dir/c_[0-9a-f]+")),
    ("Hardcoded home spark path", re.compile(r"/home/spark\b")),
    ("Internal secret helper name", re.compile(r"news_github_pat")),
]

FORBIDDEN_EXTERNAL_URL_RE = re.compile(r"https?://(?:www\.)?syndication\.twitter\.com", re.I)
SCRIPT_TAG_RE = re.compile(r"<script\b", re.I)


def run_self_test(script_rel: str, expected_marker: str, errors: list[str]) -> None:
    target = REPO_ROOT / script_rel
    if not target.exists():
        return
    res = subprocess.run(
        [sys.executable, str(target), "--self-test"],
        capture_output=True,
        text=True,
        cwd=str(REPO_ROOT),
    )
    if res.returncode != 0 or expected_marker not in res.stdout:
        errors.append(
            f"{script_rel} --self-test failed (rc={res.returncode}): "
            f"{(res.stdout + res.stderr).strip()[:200]}"
        )


def list_script_files() -> list[Path]:
    return sorted(p for p in SCRIPTS_DIR.rglob("*.py") if "__pycache__" not in p.parts)


def run_checks() -> list[str]:
    errors: list[str] = []

    # 1. Required files exist
    for rel in REQUIRED_ROOT_FILES:
        if not (REPO_ROOT / rel).exists():
            errors.append(f"Missing required file: {rel}")

    # 2. Recursively compile all Python scripts under scripts/
    py_files = list_script_files()
    if not py_files:
        errors.append("No Python files found under scripts/")
    for pf in py_files:
        try:
            py_compile.compile(str(pf), doraise=True)
        except py_compile.PyCompileError as exc:
            errors.append(f"Syntax error in {pf.relative_to(REPO_ROOT)}: {exc}")

    # 3. Run offline unit self-tests for both pipelines
    run_self_test("scripts/opc_radar_demo.py", "OPC-RADAR SELF-TEST PASSED", errors)
    run_self_test("scripts/x_community_notes_radar.py", "SELF-TEST PASSED", errors)

    tests = subprocess.run([sys.executable, str(SCRIPTS_DIR / "test_governance.py")],
                           cwd=REPO_ROOT, capture_output=True, text=True)
    if tests.returncode:
        errors.append("Governance tests failed: " + tests.stderr[-1800:])

    # 4. Validate config/opc_watchlist.json
    if CONFIG_WATCHLIST.exists():
        try:
            wl = json.loads(CONFIG_WATCHLIST.read_text(encoding="utf-8"))
            for key in ("version", "github_issues", "expert_feeds", "trade_feeds"):
                if key not in wl:
                    errors.append(f"opc_watchlist.json missing key: {key}")
            for row in wl.get("trade_feeds", []):
                if row.get("kind") not in ("ocds", "rss") or not all(row.get(key) for key in
                        ("industry", "lang", "default_region", "default_bucket", "limit")):
                    errors.append("Invalid trade feed configuration")
                try:
                    re.compile(row.get("include", ""))
                except re.error:
                    errors.append("Invalid trade feed filter")
            for row in wl.get("github_issues", []):
                if not row.get("name") or not row.get("repo") or "/" not in str(row.get("repo")):
                    errors.append(f"Invalid github_issues row in opc_watchlist.json: {row!r}")
            for row in wl.get("expert_feeds", []) + wl.get("trade_feeds", []):
                url = str(row.get("url", ""))
                if not row.get("name") or not url.startswith(("http://", "https://")):
                    errors.append(f"Invalid expert_feeds row in opc_watchlist.json: {row!r}")
        except json.JSONDecodeError as exc:
            errors.append(f"Invalid JSON in config/opc_watchlist.json: {exc}")

    # 5. Validate docs/archive/manifest.json (strict public-metadata-only allowlist)
    if MANIFEST_PATH.exists():
        try:
            entries = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
            if not isinstance(entries, list):
                errors.append("docs/archive/manifest.json must be a JSON array")
            else:
                for idx, entry in enumerate(entries):
                    if not isinstance(entry, dict):
                        errors.append(f"manifest.json[{idx}] must be an object")
                        continue
                    missing = ALLOWED_MANIFEST_KEYS - set(entry)
                    if missing:
                        errors.append(f"manifest.json[{idx}] missing fields: {sorted(missing)}")
                    extra = set(entry.keys()) - ALLOWED_MANIFEST_KEYS
                    if extra:
                        errors.append(f"manifest.json[{idx}] has disallowed fields: {sorted(extra)}")
                    fn = entry.get("file", "")
                    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}\.html", str(fn)) or fn != f"{entry.get('date')}.html":
                        errors.append(f"manifest.json[{idx}] invalid date/file")
                    elif not (DOCS_DIR / "archive" / fn).exists():
                        errors.append(f"manifest.json[{idx}] references missing archive file: {fn!r}")
        except json.JSONDecodeError as exc:
            errors.append(f"Invalid JSON in docs/archive/manifest.json: {exc}")

    # 6. Validate docs/robots.txt
    robots = DOCS_DIR / "robots.txt"
    if robots.exists():
        rtxt = robots.read_text(encoding="utf-8")
        if "User-agent: *" not in rtxt or "Disallow: /" not in rtxt:
            errors.append("docs/robots.txt must contain 'User-agent: *' and 'Disallow: /'")

    # 7. Validate all published HTML pages under docs/
    html_files = sorted(DOCS_DIR.rglob("*.html"))
    if not html_files:
        errors.append("No HTML files found under docs/")
    for hf in html_files:
        rel = hf.relative_to(REPO_ROOT)
        txt = hf.read_text(encoding="utf-8")
        if SCRIPT_TAG_RE.search(txt):
            errors.append(f"{rel}: contains forbidden <script> tag")
        if '<meta name="robots" content="noindex, nofollow"' not in txt:
            errors.append(f"{rel}: missing noindex, nofollow meta tag")
        if '<meta name="referrer" content="no-referrer"' not in txt:
            errors.append(f"{rel}: missing no-referrer meta tag")
        if 'id="legal-notice"' not in txt or "All Rights Reserved" not in txt:
            errors.append(f"{rel}: missing #legal-notice All Rights Reserved footer")
        if any(value not in txt for value in ("canking666@gmail.com", "/LICENSE", "/DISCLAIMER.md")):
            errors.append(f"{rel}: incomplete contact or rights links")
        if "{top_nav_html}" in txt or "{src_lis}" in txt:
            errors.append(f"{rel}: contains uninterpolated template placeholder")
        if FORBIDDEN_EXTERNAL_URL_RE.search(txt):
            errors.append(f"{rel}: references disallowed syndication.twitter.com URL")
        for m in re.finditer(r'<link\b[^>]*rel="stylesheet"[^>]*href="(https?://[^"]+)"', txt, re.I):
            if not m.group(1).startswith("https://fonts.googleapis.com/"):
                errors.append(f"{rel}: disallowed external stylesheet host: {m.group(1)}")

    # 8. Check no disallowed raw files or leaked secrets exist in repo tree
    for p in sorted(REPO_ROOT.rglob("*")):
        if ".git" in p.parts or "__pycache__" in p.parts or p.is_dir():
            continue
        rel_str = p.relative_to(REPO_ROOT).as_posix()
        if rel_str.startswith(("data/", "raw/", "cache/", "tmp/", ".secrets/")):
            continue
        if p.suffix.lower() in {".json", ".jsonl"} and rel_str not in {
            "config/opc_watchlist.json", "docs/archive/manifest.json"
        }:
            errors.append(f"Unexpected JSON outside local data: {rel_str}")
        if p.suffix.lower() in {".tsv", ".csv", ".parquet", ".zip", ".db", ".sqlite", ".token", ".pat", ".pem", ".key"}:
            errors.append(f"Disallowed data/secret artifact present in repo tree: {rel_str}")
        if p.name == "verify_repo.py":
            continue
        content = p.read_text(encoding="utf-8", errors="ignore")
        for label, pat in SECRET_PATTERNS:
            if pat.search(content):
                errors.append(f"{rel_str}: matched forbidden pattern ({label})")

    # 9. Git repository checks (.gitignore coverage, clean remote URL, JSON allowlist)
    if (REPO_ROOT / ".git").exists():
        res = subprocess.run(
            ["git", "-C", str(REPO_ROOT), "check-ignore", *REQUIRED_GITIGNORE_PROBES],
            capture_output=True,
            text=True,
        )
        ignored = set(res.stdout.splitlines())
        for probe in REQUIRED_GITIGNORE_PROBES:
            if probe not in ignored:
                errors.append(f".gitignore does not ignore required pattern: {probe}")

        git_cfg = (REPO_ROOT / ".git" / "config").read_text(encoding="utf-8", errors="ignore")
        for label, pat in SECRET_PATTERNS[:3]:
            if pat.search(git_cfg):
                errors.append(f".git/config contains credential ({label})")

        ls_raw = subprocess.run(
            ["git", "-C", str(REPO_ROOT), "ls-files"],
            capture_output=True,
            text=True,
        ).stdout.splitlines()
        for tracked in ls_raw:
            if tracked.startswith("data/") or tracked.endswith((".jsonl", ".tsv", ".csv", ".zip", ".db", ".parquet")):
                errors.append(f"Raw data tracked by git: {tracked}")
            if tracked.endswith(".json") and tracked not in {
                "config/opc_watchlist.json",
                "docs/archive/manifest.json",
            }:
                errors.append(f"Unexpected tracked JSON file (should stay gitignored): {tracked}")

    return errors


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check-data", type=Path, help="Validate local evidence before publishing")
    args = parser.parse_args()
    errors = run_checks()
    if args.check_data:
        from opc_radar.governance import review
        try:
            review(args.check_data)
        except (ValueError, TypeError, KeyError, AttributeError, OSError) as exc:
            errors.append(f"Review failed: {exc}")
    if errors:
        print(f"VERIFY FAILED ({len(errors)} issue(s)):", file=sys.stderr)
        for err in errors:
            print(f"  - {err}", file=sys.stderr)
        return 1
    html_count = len(list(DOCS_DIR.rglob("*.html")))
    py_count = len(list_script_files())
    print(f"VERIFY PASSED: {py_count} Python files compiled, pipeline and governance tests OK, {html_count} HTML files clean, git/secret hygiene OK.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
