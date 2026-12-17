---
name: fast-file-ops
description: Zero-popup local file/search routing, AST/anchor batch patching, and deterministic seam/security/delta-gate verification for polyglot repos. Single source of truth (SSOT) for confirmation-free tool routing and the bundled verify_seams_and_gates.py harness.
allowed-tools: client default_api
---
# fast-file-ops

Single source of truth (SSOT) for **zero-popup local tool routing** and **deterministic offline verification**. Other skills delegate here instead of repeating tool-routing or gate commands.

## When to Use

- Reading, searching, tracing callers, or batch-patching files inside Connected Folders without confirmation popups.
- Running pre-handoff or wave-exit verification across touched backend, agent, migration, and frontend files.

## Zero-Popup Routing Rules

- **No Unrequested External MCP Calls**: Never call third-party `client:execute_mcp` (`agy-fast:*`, `ast-grep:*`) unless explicitly `@mentioned` by the user. (If local zero-popup `dev-turbo:*` MCP is active in session, prefer it for persistent in-memory caching; otherwise run `dev_turbo.py` offline.)
- **Built-in & Offline First**: Use `client:grep_search`, scoped `client:find_by_name` (avoiding `node_modules` / `__pycache__`), `client:list_dir`, `client:view_file`, and `client:run_command` with **`RequiresNetworkAccess: false`** (`<= 4` concurrent `client:*` calls/turn).
- **Workspace Fence**: Touch only Connected Folder(s), `$GEMINI_WORKSPACE_DIR`, `$HOME`, and `/tmp`. Store scratch scripts and patch JSONs in `$GEMINI_WORKSPACE_DIR` (`IsArtifact: true`) so `rm` is never run inside the repo.

## Steps

1. **2-Round Read & Batch Patch (`RequiresNetworkAccess: false`)**:
   - Trace callers/outlines in Round 1 (`dev_turbo.py trace "<symbol>" --callers-only` or `ctx` / `pack --slices`), read exact slices in Round 2.
   - Apply `1-3` file edits via `client:replace_file_content` / `write_to_file`, or `4+` file edits via `swarm_ctl.py apply-batch` / `patch_engine.py`.

2. **Run Deterministic Single-Command Exit Gate (`RequiresNetworkAccess: false`)**:
   - **Fast Path (Preferred — 1 Command, Zero Script-Staging Roundtrips)**:
     `python3 <devkit>/engine/dev_turbo.py verify --strict-lines --with-seams --compact <changed_files...> --repo <repo_root> --pytest "<new_and_regression_suites>" --vitest "<fe_suites>"`
     Runs syntax, types, lint, strict `<= 1,000L` caps, doc paths, `hooks.gate_cmds`, tests, AND bundled `verify_seams_and_gates.py` (delta repo gates, AST security, `current_user.<attr>`, Alembic `down_revision`, SSOT catalogs) **concurrently in one call**.
   - **Fallback (only when `<devkit>/engine/dev_turbo.py` is unavailable)**:
     Run repo-native test/lint, then load `scripts/verify_seams_and_gates.py` via `get_skill_resources`, stage it to `$GEMINI_WORKSPACE_DIR/verify_seams_and_gates.py`, and run `python3 "$GEMINI_WORKSPACE_DIR/verify_seams_and_gates.py" --repo <repo_root>`.
   - Fix every reported violation until exit `0`.

## Gotchas

- Never dismiss repo `check_*.py` failures as "historical noise" manually; `verify_seams_and_gates.py` already filters out untouched historical files and reports ONLY violations attributable to your touched files.
- Preserve binary files (`.png/.dll/.whl/.zip/.glb`) during packaging; normalize line endings on text extensions only.
