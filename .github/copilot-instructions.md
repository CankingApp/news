# GitHub Copilot Instructions

Follow `AGENTS.md` in the repository root as the single source of truth for architecture, guardrails, rights boundaries, and commands. Consult `playbook/` (`ARCHITECTURE.md`, `SCHEMAS.md`, `EDITORIAL_AND_VIBE.md`, `RUNBOOKS_AND_PITFALLS.md`) for deep contracts before editing code, watchlists, or HTML rendering.

Key checks before finalizing edits:
- Keep Python scripts pure stdlib (no third-party dependencies).
- Keep all generated files under `docs/` zero-JS, with `noindex, nofollow`, `referrer="no-referrer"`, and the `#legal-notice` footer.
- Never commit raw snapshots (`data/`, `*.tsv`, `*.zip`, bulk `*.json`) or credentials.
- Run `python3 scripts/verify_repo.py` and verify exit code `0`.
