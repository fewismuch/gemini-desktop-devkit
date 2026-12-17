---
name: ponytail-review
description: 'Quality review of a change or design blueprint: is the logic right, is it safe, does it hold under real load, is risky code tested, is it fast enough, and is every line needed. Reads the connected 3-hop code, not only the diff or spec. Each finding is explained in plain English. Use for "review this", "code review", "review the last commit", "review my PR", "review this blueprint/design", "is this over-engineered", /ponytail-review.'
allowed-tools: client default_api
---
# ponytail-review

Review uncommitted changes, a commit, a PR, **or a `docs/design/` blueprint (Stage 1.5 Spec Review)** like the senior developer who will be paged at 3 a.m. when it breaks. Read-only one-shot report; change no code. Follow `fast-file-ops` for zero-popup offline execution.

## When to Use

- **Code Review Mode**: Reviewing uncommitted workspace changes, recent commits, PR diffs, or Stage 3 of `run-workflow` / `antigravity-swarm`.
- **Spec Review Mode (Stage 1.5)**: Auditing a drafted `docs/design/*.md` blueprint (or multi-volume suite) against real on-disk source code, permissions, callers, and tests **before** any implementation starts.

## Steps

1. **Build the Deterministic 3-Hop Review Pack (`RequiresNetworkAccess: false`)**:
   - Load `references/redteam-6classes-and-format.md` via `get_skill_resources`.
   - **Fast Path (Preferred — 1 Command, Zero Script-Staging Roundtrips)**:
     - **Code Review Mode**:
       `python3 <devkit>/engine/dev_turbo.py review-pack --repo <repo_root> --out "$GEMINI_WORKSPACE_DIR/review_3hop.md"`
     - **Spec Review Mode (Stage 1.5)**:
       `python3 <devkit>/engine/dev_turbo.py review-pack --repo <repo_root> --spec <docs/design/path_or_dir> --out "$GEMINI_WORKSPACE_DIR/review_3hop_spec.md"`
   - **Fallback (only when `<devkit>/engine/dev_turbo.py` is unavailable)**: Load `scripts/build_3hop_review_pack.py` (and `fast-file-ops`'s `scripts/verify_seams_and_gates.py` for Code Review Mode) via `get_skill_resources`, stage to `$GEMINI_WORKSPACE_DIR/`, and run offline.
   - Automatically packs diffs/blueprints, exact file line counts, `api_permission_map.py` (`SENSITIVE_READ_RULES` / `ENFORCE_RULES`) hits, sibling routers, upstream callers, affected test files, and AST signatures of unowned downstream host callees.

2. **Verify Deep 3-Hop Sinks & Target Load ($N_{\text{target}}$)**:
   - Read the generated review pack and inspect full function bodies of deeper host files (`api_permission_map.py`, write-path session revocation, unowned `*Service` files, `frontend/src/pages/*.tsx`, existing `vitest`/pytest mocks, `service_module_boundary_baseline.json`) via `client:view_file` / `client:grep_search`.
   - Hunt across all 7 failure classes (6 code classes + Spec-Mode false-target / DoD-feasibility checks) in `references/redteam-6classes-and-format.md` against $N_{\text{target}}$.

3. **Confirm Every Finding on Disk & Emit Report**:
   - Re-check exact `file:line` numbers on disk so zero stale or guessed findings appear, then output the ranked `Must fix / Should fix / Nice to have / Verdict / Lean / Not checked` report per `references/redteam-6classes-and-format.md`.

## Gotchas

- Never run a Cloud review subagent without first feeding it `review_3hop.md` (or `review_3hop_spec.md`) via `materialize_contrib`, or it will be blind to existing host files.
- In Spec Review Mode, never accept a blueprint's claimed line counts, SQL counts, or "polling/bottleneck" claims at face value—verify the actual function body on disk.
