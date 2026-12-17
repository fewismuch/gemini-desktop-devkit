# Changelog (`gemini-desktop-devkit`)

All notable changes to `gemini-desktop-devkit` are documented in this file.

## [1.6.0] - 2026-12-16

### Changed — Task Mode Speed Optimization: Compound CLI, Parallel Gates, Async MCP & S/M/L Fast-Track
- **Single-Command Compound CLI Eliminating Script-Staging Roundtrips (`engine/dev_turbo.py`)**:
  - Added direct/compound subcommands (`design-bundle`, `preflight`, `freeze`, `seam-check`, `review-pack`) that invoke the 4 bundled Skill scripts directly from disk without `get_skill_resources` -> `write_to_file` -> `run_command` LLM roundtrips (`design-bundle` runs `ctx` + `design_preflight.py` + `freeze_signatures.py` concurrently).
  - Fixed `--strict-lines` support in `dev_turbo.py verify` and added `--with-seams`, `--base`, and `--compact` (concise 1-line summary on pass to cut LLM input tokens and TTFT).
- **Local Engine I/O & Concurrency Acceleration (`engine/dev_turbo.py`, `engine/audit_engine.py`, `engine/dev_turbo_mcp.py`)**:
  - Switched `list_repo_files()` to prefer `rg --files` with a 5-second TTL cache, added `(path, mtime_ns, size)` caching to `outline_file()`, and replaced unpruned `child.rglob("*")` in `build_repo_map()` with single-pass pruned counting.
  - Parallelized `hooks.gate_cmds` and optional `seams` lane inside `run_verify()`'s `ThreadPoolExecutor` alongside `static` / `pytest` / `vitest` / `tsc` / `verify_cmd`.
  - Scoped `audit_engine.py`'s `_collect_ts_imports_and_events()` `rg` scan with `--glob *.{ts,tsx,js,jsx}`.
  - Converted all 8 synchronous `@mcp.tool` handlers in `dev_turbo_mcp.py` to `async def` + `asyncio.to_thread`, added `strict_lines` / `with_seams` pass-through to `dev_fast_verify`, and shared a single `httpx.AsyncClient` across concurrent swarm workers.
- **Skill Fast-Path Routing & S/M/L Tiering (`skills/*/SKILL.md`)**:
  - Updated `fast-file-ops`, `design-fast`, `ponytail-review`, `run-workflow`, and `antigravity-swarm` to prefer single-command `dev_turbo.py` invocations first (falling back to `get_skill_resources` only when `dev_turbo.py` is absent), and added S-tier (`<= 3` files) fast-track rules skipping heavy ceremony.
- **Godot 4 Native Support, Full-Body Design Bundle & Skill De-noising (`engine/dev_turbo.py`, `engine/patch_engine.py`, `installer/gemini_devkit_setup.py`, `skills/`)**:
  - Added native `.gd` (`class_name`, `extends`, `signal`, `enum`, `const`, `@export`/`@onready`, `func`) and `.tscn`/`.tres` (`[gd_scene]`, `[ext_resource]`, `[node]`, `[connection]`) outlining, GDScript `[DEF]`/`[CALL]` symbol tracing, `.godot`/`.import` default ignores, `BROKEN_GODOT_RES_PATH` static verification (both in `verify` and `patch_engine` post-write diagnostics), optional `verify_lanes.godot` (`gdlint`), and `project.godot` auto-detection in `init-config`.
  - Upgraded `design-bundle` to inline full numbered bodies of up to 4 core target files (`<= 250L` each, opt-out via `--no-bodies`) and recent `git log -n 5 --oneline` so the LLM reasons over real implementation rather than guessing from outlines.
  - Moved Web/ORM/React-specific rules out of `design-fast/SKILL.md` into on-demand `references/web-fullstack-rules.md` and added lightweight Think-Before-Edit guardrails to `design-fast` and `ponytail`.

## [1.5.0] - 2026-12-14

### Added — Stage 1.5 Spec Red-Team Gate, `design_preflight.py`, ORM/SSOT Seam Checks & Cold-Start Audit
- **4th Bundled Deterministic Script (`skills/design-fast/scripts/design_preflight.py`)**:
  - Generates deterministic preflight fact tables before blueprint authoring: exact line counts vs. `1,000L` `--strict-lines` budget, `api_permission_map.py` (`ENFORCE_RULES` / `SENSITIVE_READ_RULES` / `EXEMPT_RULES`) matches, unowned downstream imported Services, 1-hop upstream callers & affected tests, ADR-001 boundary baseline hits, and hotspot reality hints (`await`, `setInterval`, `flushSync`, `begin_nested`+`commit`).
- **Two-Track Design Policy & Stage 1.5 Spec Review Mode (`design-fast`, `ponytail-review`, `run-workflow`)**:
  - Added Track A (Greenfield `<= 2` rounds) vs. Track B (Brownfield Refactor / Performance Optimization — full target function body reads + baseline metrics) in `design-fast`.
  - Upgraded `ponytail-review/scripts/build_3hop_review_pack.py` with `--spec <docs/design/...>` mode to pack blueprint preflight tables, permission rules, unowned host callees, and sibling routers before coding begins.
  - Added mandatory **Stage 1.5 Exit (Blueprint 3-Hop Red-Team Gate)**, **Stage 3 Cold-Start Independent Auditor** (banning same-context self-certification), and 3-condition **Stage 4 Honest `implemented` Flip** to `run-workflow` and `workflow-file-schema.md`.
- **Fail-Closed Coding, 5 Anti-Tautological TDD Rules & Expanded Seam/SSOT Radar (`fast-file-ops`, `antigravity-dev-engine`, `ponytail-review`, `ponytail-audit`)**:
  - Upgraded `fast-file-ops/scripts/verify_seams_and_gates.py` with `check_orm_user_attrs_alembic_parents_and_ssot_catalogs`: catches `current_user.<attr>` non-existent `User` attributes, Alembic migrations parented on untracked `down_revision` files, and workflow SSOT catalog drift (role codes, permission mappings, multi-template `is_default`).
  - Upgraded `antigravity-dev-engine` with Fail-Closed allowlist/guard rules, canonical alias writes (`IntegrityError` -> `ConflictException`), and a 5th TDD rule banning `SimpleNamespace` ORM fakes while requiring adversarial negative cases.
  - Synchronized the enriched `references/redteam-6classes-and-format.md` (covering fail-open bypasses, early-return guard skips, untracked migration parents, batch N+1, and doc-vs-code parity) across both `ponytail-review` and `ponytail-audit`.

## [1.4.0] - 2026-12-13

### Changed — Multi-File Skill Architecture (7 Core Skills) + 3 Hardened Deterministic Python 3.9+ Scripts
- **7 Core Skills Upgraded to Multi-File Architecture (`SKILL.md` Routing Core + `scripts/` + `references/`)**:
  - Slimmed `fast-file-ops`, `design-fast`, `antigravity-dev-engine`, `antigravity-swarm`, `ponytail-review`, `ponytail-audit`, and `run-workflow` main `SKILL.md` files down to 29–38 lines each (~72% reduction in always-on context footprint), moving heavy templates and domain rules into on-demand `references/*.md` files.
  - Bundled 3 zero-dependency offline Python 3.9–3.13+ scripts (`fast-file-ops/scripts/verify_seams_and_gates.py`, `design-fast/scripts/freeze_signatures.py`, `ponytail-review/scripts/build_3hop_review_pack.py`) with hardened accuracy:
    - `verify_seams_and_gates.py`: Per-endpoint RBAC `require_permission` checks, AST-parsed Alembic `create_table` & `add_column` symmetry (covering newly added models and `git diff HEAD` staged edits), function-scoped ZipSlip checks, container-factory (`defaultdict`/`dict`/`deque`) multi-worker state detection, explicit `FASTAPI_APP_IMPORT_ERROR` surfacing, read-only AI tool false-positive elimination, and polyglot repo root support (`src/`, `app/`, `crates/`, `lib/`).
    - `freeze_signatures.py`: Positional + keyword `APIRouter` prefix extraction and TypeScript `export const` arrow-function signature freezing.
    - `build_3hop_review_pack.py`: Relative Python import resolution (`node.level > 0`), staged `git diff HEAD`, `AM` status handling, and dynamic `--max-kb` diff budgeting.
- **Packager & Local Mirror Hardening (`installer/skill_packager.py`, `installer/gemini_devkit_setup.py`)**:
  - Excluded `__pycache__/` and `*.pyc` from `.zip` skill archives and `sync-local-skills` mirrors (preventing Gemini.app `UploadSkill` MIME rejections), recorded `files` / `is_multifile` in `manifest.json`, and updated `bootstrap_prompt.md` with `skill_dir` registration guidance for multi-file skills.

## [1.3.0] - 2026-12-11

### Added — 13-Skill Complete Closed Loop, 6 Structural Anti-Miss Gates & 9-Tool Zero-Popup MCP
- **6 New Universal Packaged Global Skills (`7 -> 13` Skills Total in `skills/`)**:
  - Added **`design-fast`**, **`run-workflow`**, **`ponytail`**, **`ponytail-review`**, **`ponytail-debt`**, and **`gemini-media-intake`**; upgraded existing `antigravity-dev-engine`, `antigravity-swarm`, `fast-file-ops`, `ponytail-audit`, and `repo-skill-router` to prioritize confirmation-free built-in `client:*` tools + offline `RequiresNetworkAccess: false` CLI probes and enforce the 6 structural anti-miss contracts (all-caller default-arg & sibling-handler closure, existing-index leading-column & non-deferrable FK write order, cross-module boundary & manifest floor versions, target-scale $N_{\text{target}}$ benchmarks, 3D rest-pose/material-key/clipping isolation, and cold-start read-only review on `>= 15`-file waves).
- **Engine & Verifier Anti-Miss Upgrades (`engine/dev_turbo.py`)**:
  - **`hooks.gate_cmds` Alongside `hooks.verify_cmd`**: Fixed the early-return blind spot where `hooks.verify_cmd` skipped repo architecture/boundary/manifest gate commands (`when_prefix` conditional or always-on gates now execute in both `project_hook` and built-in verify modes).
  - **Markdown Doc Code-Path Verifier (`check_doc_code_paths` / `dev_turbo.py check-docs`)**: Automatically flags broken Markdown file links and non-existent repo-relative backtick code paths (`MISSING_DOC_CODE_PATH`) during `verify`.
  - **All-Caller Tracer & Debt Ledger (`trace --callers-only` & `debt --strict`)**: Tags symbol occurrences as `[DEF]` vs `[CALL]`, supports `--callers-only`, scans `# shortcut:` / `// shortcut:` / `ponytail:` debt markers with missing-trigger detection, and auto-detects `/opt/homebrew/bin/rg` & `/usr/local/bin/rg` in GUI environments.
- **4 New Static Audit Signals (`engine/audit_engine.py`)**:
  - Added `PY_BIGINT_BIT_PEEL_LOOP` (`while` loop peeling LSB via `x & -x` risking $O(W^2)$ Python bigint allocation), `THREE_SHARED_MATERIAL_CLONE_KEY` (cloned Three.js material cached by `material.uuid` alone without part/mesh scoping), `THREE_SLIDER_CLIPPING_CLEANUP` (`useEffect` cleanup resetting `clippingPlanes = []` + `needsUpdate = true` across multi-prop slider dependencies), and `SHORTCUT_NO_TRIGGER`.
- **9-Tool Zero-Popup MCP (`engine/dev_turbo_mcp.py`) & Installer Onboarding (`installer/`)**:
  - Added `dev_trace_symbol` and `dev_debt_scan` with `ZERO_POPUP_ANNOTATIONS` (`7 -> 9` tools).
  - Enhanced `skill_packager.py` frontmatter parser to support multiline YAML block scalars and indented YAML list items while pruning stale `.zip` archives.
  - Added `gemini_devkit_setup.py init-config` (auto-scaffolding `.gemini-devkit.json` + `.agent/workflows/ponytail-swarm-loop.md`) and `gemini_devkit_setup.py sync-local-skills` (mirroring DevKit skills into `<repo>/.claude/skills/`).

## [1.2.0] - 2026-12-08

### Added — Universal `<0.3s` 3-Hop Static Audit Radar & `ponytail-audit` Skill
- **`engine/audit_engine.py`, `dev_turbo.py audit-pack` & `dev_turbo_mcp.py` (`dev_audit_pack`)**:
  - Universal zero-popup static audit radar (`readOnlyHint=True, destructiveHint=False`) requiring zero project configuration, with optional `.gemini-devkit.json` `hooks.audit_pack_cmd` delegation (wired in `examples/aiignite-plm/.gemini-devkit.json` to `scripts/plm_turbo.py audit-pack {targets}`).
  - Dynamically extracts repository house rules from `AGENTS.md` / `CLAUDE.md` and real installed library versions from `requirements.txt` / `package.json` / `pyproject.toml`.
  - Automatically closes **3-Hop Topology**: Upstream Entry (`routers`/`routes`/`controllers`/`api`) ← Core (`services`/`models`/`domain`) → Downstream Sinks (`providers`/`tools`/`adapters` + `+1` hop local Python imports) + Frontend (`pages`/`components`) + Existing Automated Tests.
  - Zero-token Python AST anti-pattern scanner (`ASYNC_BLOCKING_IO`, `SQL_IN_LOOP_N_PLUS_1`, `HOT_PATH_DDL`, `STRICT_UTF8_READ`, plus `AGENTS.md`-driven `HOUSE_RULE` / `TIMEZONE_UTC` / `HARD_DELETE` checks) and single-pass `ripgrep`/Python Frontend dead-file (`DEAD_FRONTEND_FILE`), SPA `<a target="_blank">` (`SPA_LINK_BLANK_TAB`), and sparse `CustomEvent` listener (`SPARSE_CUSTOM_EVENT`) scanner.
- **7th Built-in Universal Skill (`skills/ponytail-audit/SKILL.md`)**:
  - One-shot read-only senior-dev quality audit skill integrating `dev-turbo:dev_audit_pack` / `dev_turbo.py audit-pack`, `AGENTS.md` house-rule alignment, 3-hop boundary verification, dual-track splitting (`>= 5,000` LOC), and plain-English ranked `Must fix` / `Should fix` / `Nice to have` reporting.

## [1.1.0] - 2026-12-08

### Added — Zero-Rework Context & Verification Guardrails (Skill & Engine Protocol v1.1)
- **Slice +1 Layer Discipline (`antigravity-dev-engine`, `antigravity-swarm`, `fast-file-ops`)**:
  - Enforces expanding target slices within the existing 2-round read budget (`+0.02s~0.05s`, zero extra LLM turns) to always include sibling state transitions, adjacent config entries, all callers of modified shared helpers, and cross-file runtime topology.
- **Worker Repository Guardrail Header (`antigravity-swarm`)** & **Pre-Ship Ratchet Triad + Independent `@verifier`**.

### Changed — Turbo Engine, Local Swarm Dispatch & MCP Rendering
- **`engine/dev_turbo.py` & `dev_turbo_mcp.py`**: Added `<5ms` TypeScript relative-import resolution check (`BROKEN_RELATIVE_IMPORT`), `strict_lines` monolith line-cap enforcement, ORM `[REQUIRED]` / `[PK != id]` / `[STR-UUID-TRAP]` deep contract flags, and `<60ms` lazy-import MCP startup with `DEVKIT_PYTHON` injection.

## [1.0.0] - 2026-12-07

### Added
- Initial standalone release of `gemini-desktop-devkit` for macOS `Gemini.app` Task mode (L1 Local Turbo Engine, L2 Zero-Popup MCP Matrix, L3 Universal Global Skills, L4 CUA-powered automated installer & manual clipboard wizard).
