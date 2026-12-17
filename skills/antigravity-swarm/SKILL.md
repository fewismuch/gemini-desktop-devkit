---
name: antigravity-swarm
description: Orchestrate autonomous, zero-popup parallel multi-worker swarms (5-20 files per volume) with Single-Volume Scope Caps, Wave 0.5 AST Signature Freezing, Author-vs-Tester Separation, and Full-Visibility ponytail-review Red-Team Audits.
allowed-tools: client default_api conversations
---
# antigravity-swarm

Orchestrate parallel multi-worker implementation (`5-20` source files) without signature drift or blind self-certification. Load `fast-file-ops` (routing & `verify_seams_and_gates.py`), `design-fast` (`freeze_signatures.py`), `antigravity-dev-engine` (coding & TDD rules), and `ponytail-review` (`build_3hop_review_pack.py`).

## When to Use

- Executing an approved `docs/design/` blueprint or multi-layer feature touching `5-20` files across `2+` shards.

## Steps

1. **Enforce Single-Volume Scope Cap (`<= 20` Source Files)**:
   - Never run a cross-volume big-bang swarm. For multi-volume suites (`00` shared foundation + `01..N` domain modules), complete and verify **`00` first (`Must fix == 0`)**, then execute **one domain volume per swarm**. Split any `> 12`-file volume into Wave A (DB/SDK/Core) -> Wave B (Routes/Pages/Hooks).

2. **Wave 0.5 Deterministic AST Signature Freeze & Disjoint Ownership**:
   - Assign 100% of touched files—including root wiring files (`routers/__init__.py`, shared-prefix routers, `ai_tools/__init__.py`, permission maps, master compliance policies, parent `frontend/src/pages/*.tsx`, Alembic head)—to **exactly one** worker shard.
   - Write shared SDK/`ModuleAPI` stub files to disk first, then run `python3 <devkit>/engine/dev_turbo.py freeze --repo <repo> --files <targets...> --out "$GEMINI_WORKSPACE_DIR/_wave05_signatures.md"` (fallback: `design-fast`'s `scripts/freeze_signatures.py`).

3. **Dispatch Feature Workers Separately from `@redteam-tests`**:
   - When using `invoke_subagent`, load `references/worker-prompt-template.md` via `get_skill_resources` and inject `_wave05_signatures.md` verbatim (`<= 10 KB` output cap, zero third-party `client:execute_mcp`).
   - Feature workers write ONLY production code (zero mock generators); `@redteam-tests` independently writes full-`app.main:app` + real-DB + external-fixture tests and runs existing domain regression suites.

4. **Deterministic Seam Gate + Full-Visibility `ponytail-review`**:
   - Run `python3 <devkit>/engine/dev_turbo.py verify --strict-lines --with-seams --compact <changed_files...> --repo <repo>` (fallback: repo-native test/lint + `verify_seams_and_gates.py`) until exit `0`.
   - Run `ponytail-review` with full 3-hop host visibility: either execute locally via `client:*`, OR run `dev_turbo.py review-pack --repo <repo> --out "$GEMINI_WORKSPACE_DIR/review_3hop.md"` locally and transfer the pack via `materialize_contrib` into a read-only `ponytail-review` subagent (never run a blind Cloud subagent without host context).
   - Fix all `Must fix` and `Should fix` items and re-run gates before marking the volume `implemented`.

## Gotchas

- Never use positive-checklist `@blueprint-auditor` tables; adversarial `ponytail-review` is mandatory.
