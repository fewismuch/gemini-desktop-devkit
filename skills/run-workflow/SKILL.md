---
name: run-workflow
description: Run, list, create, and manage reusable multi-stage AI workflows (similar to Antigravity /run-workflow and .agent/workflows/*.md) that chain Gemini Desktop skills (deep-research, ponytail, design-fast, antigravity-swarm, fast-file-ops, ponytail-review, ponytail-audit, ponytail-debt) with per-volume gating, Stage 1.5 blueprint red-team review, deterministic script exit-code checks, and live sidebar progress tracking.
allowed-tools: client default_api conversations
---
# run-workflow

Orchestrate repeatable multi-stage pipelines by dynamically loading SSOT stage skills via `lookup_skills` and tracking live checkboxes in `$GEMINI_WORKSPACE_DIR/artifacts/planner/task.md` (`IsArtifact: true`). Follow `fast-file-ops` for zero-popup execution.

## Commands

- `/run-workflow list`: List `<repo>/.agent/workflows/*.md` + built-in presets below.
- `/run-workflow save <name>`: Load `references/workflow-file-schema.md` via `get_skill_resources` and save to `<repo>/.agent/workflows/<name>.md`.
- `/run-workflow <name> [--research] [--audit] [--auto] <task>`: Execute pipeline (`--research` adds Stage 0 `deep-research`; `--audit` uses `ponytail-audit` in Stage 3; `--auto` runs `ponytail full` unattended).

## Scope Tiering (Fast-Track vs. Full Gate)

- **S-Tier (`1-3` files, `<150L`, no RBAC/migration)**: Skip `task.md`, Stage 1.5, and cold-start subagent -> 1-round `pack` + 1-round patch + 1-round `dev_turbo.py verify --strict-lines --with-seams --compact`.
- **M-Tier (`4-10` files)**: Run `dev_turbo.py design-bundle` + implementation + `verify --strict-lines --with-seams --compact`; dispatch cold-start subagent only if touching RBAC, migrations, or shared core APIs.
- **L-Tier (`>10` files or multi-volume suite)**: Enforce all 6 Mandatory Stage Exit Gates below.

## Mandatory Stage Exit Gates (Machine-Verified, L-Tier)

1. **Per-Volume Serial Loop (Ban Multi-Spec Big-Bang)**:
   - On multi-volume suites (`00` foundation + `01..N` domain specs) or `> 20`-file cross-domain scopes, run **Stage 1 -> Stage 1.5 -> Stage 2 -> Stage 3 -> Stage 4 on ONE volume at a time** (`00` must reach `Must fix == 0` before `01` starts).
2. **Stage 1 Exit (Preflight-Verified, Signature-Frozen Blueprint)**:
   - Load `design-fast` + `ponytail`; run `dev_turbo.py design-bundle` (concurrent `ctx` + `design_preflight.py` + `freeze_signatures.py`) before writing the blueprint without dropping committed spec clauses.
3. **Stage 1.5 Exit (Blueprint 3-Hop Red-Team Gate — BEFORE Coding)**:
   - Load `ponytail-review` in **Spec Review Mode**; run `dev_turbo.py review-pack --spec <docs/design/...> --out "$GEMINI_WORKSPACE_DIR/review_3hop_spec.md"` to audit the blueprint against real on-disk function bodies, `SENSITIVE_READ_RULES`, session revocation, ADR-001 boundaries, and DoD math.
   - **Hard Gate**: Stage 2 coding CANNOT start until `Must fix == 0` and all false targets / missing `owned_files` / unreachable DoDs are revised in-place in `docs/design/*.md`.
4. **Stage 2 Exit (Deterministic `exit_code == 0` Gate)**:
   - Load `antigravity-swarm` (or `antigravity-dev-engine` for `<= 4` files) + `fast-file-ops`; Stage 2 CANNOT exit until `dev_turbo.py verify --strict-lines --with-seams --compact` (or repo-native test/lint + `verify_seams_and_gates.py`) returns **`exit_code == 0`**.
5. **Stage 3 Exit (Cold-Start Independent Red-Team Gate)**:
   - Load `ponytail-review` (or `ponytail-audit`); generate the 3-hop code diff pack via `dev_turbo.py review-pack --out "$GEMINI_WORKSPACE_DIR/review_3hop.md"` so 100% of sibling routers and host callees are visible.
   - **Ban Same-Context Self-Certification**: Never rely solely on the implementing context to certify `implemented` readiness. Dispatch a cold-start independent auditor via `invoke_subagent` (feeding the design doc, touched file list, and 3-hop review pack) to adversarially falsify fail-open guards, SSOT catalogs, auxiliary endpoints, and doc-vs-code parity.
6. **Stage 4 Exit (Honest `implemented` Flip)**:
   - Fix all `Must fix` and `Should fix` items, re-verify `dev_turbo.py verify --strict-lines --with-seams --compact` == `0`, and flip the single volume's `docs/design/*.md` status to `implemented` (appending audit notes in-place) ONLY when ALL 3 hold:
     1. Cold-start independent audit reports `Must fix == 0` and `Should fix == 0`;
     2. Any CI gate claimed in the spec is verified present under `.github/workflows/`;
     3. New schema flags/seeds (e.g., `is_default`, role matrices, permissions) are wired end-to-end in seed data and upstream callers, not merely migrated.

## Built-in Presets

- **`ponytail-swarm-loop`**: `[Stage 0: deep-research]` -> `Stage 1: design-fast + ponytail` -> `Stage 1.5: ponytail-review (--spec)` -> `Stage 2: antigravity-swarm + antigravity-dev-engine + fast-file-ops` -> `Stage 3: ponytail-review (cold-start subagent)` -> `Stage 4: antigravity-dev-engine + fast-file-ops + ponytail-debt`.
- **`feature-e2e`**: `Stage 1: repo-skill-router + design-fast` -> `Stage 1.5: ponytail-review (--spec)` -> `Stage 2: antigravity-swarm + fast-file-ops` -> `Stage 3: ponytail-review (cold-start subagent) + ponytail-debt`.
- **`audit-and-refactor`**: `Stage 1: ponytail-audit + ponytail-debt` -> `Stage 1.5: design-fast (in-place appendix) + ponytail-review (--spec)` -> `Stage 2: antigravity-dev-engine + fast-file-ops` -> `Stage 3: ponytail-review (cold-start subagent)`.
