# GEMINI.md

Follow **`AGENTS.md`** in the repository root as the single source of truth for project goals, commands, non-negotiable guardrails, and commit conventions.

Before non-trivial changes, load only the relevant spec from `playbook/`:

- `playbook/ARCHITECTURE.md` — Pipelines, 37 active sources, scoring, dedup, CLI/env vars
- `playbook/SCHEMAS.md` — Exact contracts for `config/opc_watchlist.json`, gitignored `data/*.json`, and `docs/archive/manifest.json`
- `playbook/EDITORIAL_AND_VIBE.md` — OPC curation bar, multilingual enrichment, Utilitarian zero-JS HTML design system
- `playbook/RUNBOOKS_AND_PITFALLS.md` — Publish workflows, takedown SOP, verified pitfalls, optimization backlog

Always run `python3 scripts/verify_repo.py` before committing or pushing.
