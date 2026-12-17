---
name: design-fast
description: High-speed Antigravity /plan-style architecture and feature design skill for polyglot desktop/web/worker repos. Use whenever the user asks to analyze requirements, audit module gaps, design a feature, optimize performance, or write/update a docs/design/ spec. Produces contract-first Executable Blueprints backed by AST-frozen signatures and deterministic preflight fact tables.
allowed-tools: client default_api
---
# design-fast

Author compact, contract-complete Executable Blueprints under `docs/design/` backed by deterministic disk facts. Follow `fast-file-ops` for zero-popup local tool routing.

## When to Use

- Designing a new feature, brownfield refactor/performance optimization, or post-audit remediation appendix under `docs/design/`.
- Preparing a sharded, signature-locked blueprint before single-session coding or `antigravity-swarm`.

## Two-Track Reading Policy & Fast-Track Tiering

- **Track A — Greenfield Feature**: Complete discovery in `<= 2` read rounds using `dev_turbo.py design-bundle` (runs `ctx` + `design_preflight.py` + `freeze_signatures.py` concurrently in 1 command).
- **Track B — Brownfield Refactor / Performance Optimization**: **No artificial 2-round cap.** You MUST read the full target function body (never infer bugs or bottlenecks from `grep` keywords like `setInterval`, `flushSync`, or raw `await` counts), inspect 1-hop upstream callers and downstream Services, and capture real baseline metrics (`/api/metrics`, `vite build`, or `EXPLAIN ANALYZE`) when feasible before proposing rewrites.
- **S-Tier Fast-Track (`<= 3` files, `<150L`, no RBAC/migration)**: Skip `$GEMINI_WORKSPACE_DIR/artifacts/planner/task.md` and Stage 1.5 red-team gate; inspect exact slices and design/implement directly.

## Core Invariants

- **Single-Volume Scope Cap (`<= 20` Source Files)**: Never design a cross-volume big-bang wave. For multi-volume suites (`00` shared foundation + `01..N` domain modules), mandate completing and auditing `00` (`Must fix == 0`) before any domain volume starts, and split any `> 15`-file single volume into Wave A (DB/SDK/Core) + Wave B (Routes/UI/Hooks).
- **Zero Guessed Facts**: Every file line count (`--strict-lines` `<= 1,000L`), route permission (`api_permission_map.py` `ENFORCE_RULES` + `SENSITIVE_READ_RULES`), imported Service, upstream caller, and affected test file MUST come from `design_preflight.py` and disk reads.
- **In-Place Iteration**: Append post-audit remediations directly to existing `docs/design/*.md` files instead of creating `*-v2.md` duplicates.
- **Authoritative Spine & Zero Orphans**: Converge onto the single active hub, compliance gate, and router prefix (extend existing route schemas instead of creating shadowed duplicate paths), and name the exact parent `frontend/src/pages/*.tsx` mount for every UI component.

## Steps

1. **Deterministic One-Shot Preflight & Signature Freeze (`RequiresNetworkAccess: false`)**:
   - Initialize `$GEMINI_WORKSPACE_DIR/artifacts/planner/task.md` (`IsArtifact: true`) for M/L-tier scopes (`4+` files).
   - **Fast Path (Preferred — 1 Command, Zero Script-Staging Roundtrips)**:
     `python3 <devkit>/engine/dev_turbo.py design-bundle <domains...> --files <targets...> --repo <repo>`
     Concurrently outputs repo context + exact line counts, `api_permission_map.py` rules, unowned downstream Services, upstream callers, affected tests, hotspot hints, AND verbatim Python/TS AST signatures & occupied routes. Pair with `dev_turbo.py trace "<symbol>" --callers-only` when refactoring shared helpers.
   - **Fallback (only when `<devkit>/engine/dev_turbo.py` is unavailable)**: Load bundled `scripts/design_preflight.py` and `scripts/freeze_signatures.py` via `get_skill_resources`, stage them to `$GEMINI_WORKSPACE_DIR/`, and run both on all candidate `owned_files`.
   - If the design integrates **desktop agents, commercial CAD/CAE/EDA/CLI software, or 3D/WebGL canvases**, load `references/host-agent-and-3d-rules.md` via `get_skill_resources` and enforce its dual-track isolation rules.

2. **Clarify Bounded Trade-Offs**:
   - Call `default_api:ask_question` once if 2-4 genuine architectural choices remain open; otherwise draft directly.

3. **Write the 9-Section Executable Blueprint (`<= 350L` standard / `<= 450L` two-wave)**:
   - Load `references/blueprint-9section-spec.md` via `get_skill_resources` and populate all 9 sections using verbatim preflight facts, AST signatures, `camelCase` frontend DTOs, RBAC/trust-boundary tables (including `SENSITIVE_READ_RULES` and session revocation on privilege downgrade), disjoint `owned_files` (including called Services, host callers passing new props, and affected test mocks), and mathematically reachable 1:1 full-app DoD tests.

4. **Mandatory Stage 1.5 Pre-Coding Red-Team Gate (L-Tier / High-Risk Refactors)**:
   - For multi-volume suites or high-risk refactors, run `ponytail-review` in `--spec` mode (`dev_turbo.py review-pack --spec <blueprint> --out "$GEMINI_WORKSPACE_DIR/review_3hop_spec.md"`) and resolve all `Must fix` items in-place **before** starting Stage 2 coding.

## Gotchas

- Never touch sibling ORM tables lacking matching Alembic `add_column` migrations, and never design module-level Python `dict` state caches (use DB/Redis with scheduled TTL cleanup).
- Never recommend PostgreSQL-only SQL (`GROUPING SETS`, parenthesized `LIMIT UNION ALL`) without verifying SQLite compatibility for `backend/tests/`.
- Never enable global `DataTable` virtualization on unbounded/multi-line tables without `measureElement` + `sticky` headers, and never trust JWT role/staff_type claims without verifying `AuthService.revoke_all_user_sessions` on user updates.
