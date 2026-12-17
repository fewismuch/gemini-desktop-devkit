---
name: fast-file-ops
description: Zero-popup local file/search routing, AST/anchor batch patching, and deterministic seam/security/delta-gate verification for polyglot repos (Godot, Python, TypeScript, Go, Rust). Single source of truth (SSOT) for confirmation-free tool routing and the bundled verify_seams_and_gates.py harness.
allowed-tools: client default_api
---
# fast-file-ops

Single source of truth (SSOT) for **zero-popup local tool routing** and **deterministic offline verification**. Other skills delegate here instead of repeating tool-routing or gate commands.

## When to Use

- Reading, searching, tracing callers/signals, or batch-patching files inside Connected Folders without confirmation popups.
- Running pre-handoff or wave-exit verification across touched scripts, scenes, backend, or frontend files.

## Zero-Popup Routing Rules

- **No Unrequested External MCP Calls**: Never call third-party `client:execute_mcp` (`agy-fast:*`, `ast-grep:*`) unless explicitly `@mentioned` by the user. (If local zero-popup `dev-turbo:*` MCP is active in session, prefer it for persistent in-memory caching; otherwise run `dev_turbo.py` offline.)
- **Built-in & Offline First**: Use `client:grep_search`, scoped `client:find_by_name` (avoiding `.godot` / `node_modules` / `__pycache__`), `client:list_dir`, `client:view_file`, and `client:run_command` with **`RequiresNetworkAccess: false`** (`<= 4` concurrent `client:*` calls/turn).
- **Workspace Fence**: Touch only Connected Folder(s), `$GEMINI_WORKSPACE_DIR`, `$HOME`, and `/tmp`. Store scratch scripts and patch JSONs in `$GEMINI_WORKSPACE_DIR` (`IsArtifact: true`) so `rm` is never run inside the repo.

## Steps

1. **Read Full Context & Batch Patch (`RequiresNetworkAccess: false`)**:
   - Trace callers/signals and inspect outlines + full target bodies in Round 1 (`dev_turbo.py design-bundle` or `trace "<symbol>" --callers-only` / `pack --slices`).
   - Apply `1-3` file edits via `client:replace_file_content` / `write_to_file`, or `4+` file edits via `swarm_ctl.py apply-batch` / `patch_engine.py` (which returns immediate post-write diagnostics such as broken Godot `res://` paths).

2. **Run Deterministic Single-Command Exit Gate (`RequiresNetworkAccess: false`)**:
   - **Fast Path (Preferred — 1 Command)**:
     `python3 <devkit>/engine/dev_turbo.py verify --strict-lines --with-seams --compact <changed_files...> --repo <repo_root>`
     (Append `--pytest "..."` / `--vitest "..."` when Python/TS tests apply.)
     Concurrently runs syntax/lint, Godot `res://` path existence checks & optional `gdlint`, strict `<= 1,000L` caps, doc paths, `hooks.gate_cmds`, tests, and bundled `verify_seams_and_gates.py`.
   - **Fallback (only when `dev_turbo.py` is unavailable)**:
     Run repo-native lint/tests, then load `scripts/verify_seams_and_gates.py` via `get_skill_resources`, stage it to `$GEMINI_WORKSPACE_DIR/verify_seams_and_gates.py`, and run `python3 "$GEMINI_WORKSPACE_DIR/verify_seams_and_gates.py" --repo <repo_root>`.
   - Fix every reported violation until exit `0`.

## Gotchas

- Never dismiss repo gate failures as "historical noise" manually; `verify_seams_and_gates.py` filters out untouched historical files and reports ONLY violations attributable to your touched files.
- Preserve binary assets (`.png/.wav/.ogg/.glb/.dll/.whl/.zip`) during edits/packaging; normalize line endings on text files only.
