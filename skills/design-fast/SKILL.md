---
name: design-fast
description: High-speed Antigravity /plan-style architecture and feature design skill for polyglot repos (Godot, Python, TypeScript, Go, Rust). Use whenever the user asks to analyze requirements, audit module gaps, design a feature, optimize performance, or write/update a docs/design/ spec. Produces contract-first Executable Blueprints backed by AST-frozen signatures and deterministic preflight fact tables.
allowed-tools: client default_api
---
# design-fast

Author compact, contract-complete Executable Blueprints under `docs/design/` backed by deterministic disk facts. Follow `fast-file-ops` for zero-popup local tool routing.

## When to Use

- Designing a new feature, brownfield refactor/performance optimization, or post-audit remediation appendix under `docs/design/`.
- Preparing a sharded, signature-locked blueprint before single-session coding or `antigravity-swarm`.

## Two-Track Reading Policy & Fast-Track Tiering

- **Track A — Greenfield Feature**: Complete discovery in `<= 2` read rounds using `dev_turbo.py design-bundle` (runs `ctx` + core full file bodies + recent commits + `design_preflight.py` + `freeze_signatures.py` concurrently in 1 command).
- **Track B — Brownfield Refactor / Bug Fix / Performance Optimization**: **No artificial 2-round cap.** Always read the full target function/script body (never infer bugs or bottlenecks from `grep` keywords alone) and inspect 1-hop upstream callers / signal listeners / scene bindings before proposing rewrites.
- **S-Tier Fast-Track (`<= 3` files, `<150L`, no schema/migration/breaking contract)**: Skip `$GEMINI_WORKSPACE_DIR/artifacts/planner/task.md` and Stage 1.5 red-team gate; inspect exact slices and design/implement directly.

## Think-Before-Edit (Complex Bugs & Refactors)

Before editing or finalizing a non-trivial design, state 3 brief bullets grounded in actual files:
1. **Root Cause / Seam**: Exact `file:line` and state/signal/data flow that explains why it happens.
2. **Blast Radius & 2 Edge Cases**: Callers, `.tscn`/`.tres` node or signal bindings, or lifecycle/re-entry states that could break.
3. **Chosen Trade-Off**: Why this minimal change beats the next alternative.

## Core Invariants

- **Single-Volume Scope Cap (`<= 20` Source Files)**: Never design a cross-volume big-bang wave. For multi-volume suites (`00` shared foundation + `01..N` domain modules), complete and audit `00` (`Must fix == 0`) before domain volumes start; split `> 15`-file volumes into Wave A (Core/Data) + Wave B (UI/Scenes/Routes).
- **Zero Guessed Facts**: Every file line count (`--strict-lines` `<= 1,000L`), exported signature/signal, `res://` path, upstream caller, and affected test file MUST come from `design-bundle` / `design_preflight.py` and disk reads.
- **In-Place Iteration**: Append post-audit remediations directly to existing `docs/design/*.md` files instead of creating `*-v2.md` duplicates.
- **Authoritative Spine & Zero Orphans**: Converge onto the single active entry point, autoload/service, or router instead of creating shadowed duplicates.

## Steps

1. **Deterministic One-Shot Preflight & Full-Body Bundle (`RequiresNetworkAccess: false`)**:
   - Initialize `$GEMINI_WORKSPACE_DIR/artifacts/planner/task.md` (`IsArtifact: true`) for M/L-tier scopes (`4+` files).
   - **Fast Path (Preferred — 1 Command)**:
     `python3 <devkit>/engine/dev_turbo.py design-bundle <domains...> --files <targets...> --repo <repo>`
     Concurrently outputs recent git history, repo context, **full bodies of up to 4 core target files** (including Godot `.gd`/`.tscn`/`.tres`), exact line counts, upstream callers, affected tests, and verbatim AST signatures. Pair with `dev_turbo.py trace "<symbol>" --callers-only` when refactoring shared functions or signals.
   - **Fallback (only when `dev_turbo.py` is unavailable)**: Load bundled `scripts/design_preflight.py` and `scripts/freeze_signatures.py` via `get_skill_resources`, stage them to `$GEMINI_WORKSPACE_DIR/`, and run both on candidate `owned_files`.
   - **Domain References (Load Only When Applicable)**:
     - Web full-stack / Python ORM / React TS repos → load `references/web-fullstack-rules.md`.
     - Desktop agents / CAD / 3D WebGL repos → load `references/host-agent-and-3d-rules.md`.

2. **Clarify Bounded Trade-Offs**:
   - Call `default_api:ask_question` once if 2–4 genuine architectural choices remain open; otherwise draft directly.

3. **Write the 9-Section Executable Blueprint (`<= 350L` standard / `<= 450L` two-wave)**:
   - Load `references/blueprint-9section-spec.md` via `get_skill_resources` and populate all 9 sections using verbatim preflight facts, frozen signatures/signals, disjoint `owned_files` (including callers, scene bindings, and tests), and verifiable DoD checks.

4. **Mandatory Stage 1.5 Pre-Coding Red-Team Gate (L-Tier / High-Risk Refactors)**:
   - For multi-volume suites or high-risk refactors, run `ponytail-review` in `--spec` mode (`dev_turbo.py review-pack --spec <blueprint> --out "$GEMINI_WORKSPACE_DIR/review_3hop_spec.md"`) and resolve all `Must fix` items in-place **before** coding.
