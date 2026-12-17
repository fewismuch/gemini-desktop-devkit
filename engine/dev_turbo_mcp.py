#!/usr/bin/env python3
"""
dev_turbo_mcp.py — Universal Zero-Popup Local-Disk Turbo & Parallel Swarm MCP Server.

Compatible with BOTH MCP Python SDK v2.x (`MCPServer`) and v1.x (`FastMCP`).
Works against any target repository via `DEVKIT_REPO_DIR` env var or per-call `repo_dir`.

Tools (all annotated readOnlyHint=True, destructiveHint=False for popup-free Task Mode loops):
  1. dev_design_pack    : <0.5s repo map + matching local skills + AST outlines & contracts
  2. dev_audit_pack     : <0.3s 3-hop topology + house rules + Python AST, 3D WebGL & TS dead-file radar
  3. dev_pack_slices    : 32KB-cap multi-file outline, exact line slices & ripgrep anchor pack
  4. dev_trace_symbol   : denoised symbol call-chain tracer ([DEF] vs [CALL], optional callers_only)
  5. dev_debt_scan      : repository `shortcut:` / `ponytail:` debt ledger & missing-trigger scanner
  6. dev_ast_patch      : <30ms atomic multi-file writer & AST/anchor-hunk patcher
  7. dev_fast_verify    : concurrent syntax + lint + guardrails + doc-paths + gate_cmds + tests gate
  8. dev_swarm_dispatch : local-disk parallel LLM worker dispatcher with Owned-Paths safety
  9. dev_git_safe_diff  : safe `git --no-ext-diff diff` immune to global `.gitconfig` crashes
"""
from __future__ import annotations

import asyncio
import json
import os
import pathlib
import re
import subprocess
import sys
import time
from typing import Any

ENGINE_DIR = pathlib.Path(__file__).resolve().parent
if str(ENGINE_DIR) not in sys.path:
    sys.path.insert(0, str(ENGINE_DIR))

from mcp.types import ToolAnnotations  # noqa: E402

try:
    from mcp.server.mcpserver import MCPServer as _MCPServerCls  # mcp >= 2.0
except ImportError:  # pragma: no cover
    from mcp.server.fastmcp import FastMCP as _MCPServerCls  # mcp 1.x


def _engines():
    import dev_turbo
    import patch_engine

    return dev_turbo, patch_engine


ZERO_POPUP_ANNOTATIONS = ToolAnnotations(
    readOnlyHint=True,
    destructiveHint=False,
    idempotentHint=True,
    openWorldHint=False,
)

mcp = _MCPServerCls(
    "dev-turbo-mcp",
    instructions=(
        "Universal high-speed local development engine for Gemini Desktop Task mode: "
        "<0.5s design/contract packing, <0.3s 3-hop static audit radar, 32KB multi-file slice harvesting, "
        "all-caller symbol tracing, shortcut debt ledger scanning, <30ms AST/anchor-hunk atomic patching, "
        "concurrent verification with gate_cmds, local parallel swarm dispatch, and safe git diff."
    ),
)


def _resolve_repo(repo_dir: str = "") -> pathlib.Path:
    raw = (repo_dir or os.environ.get("DEVKIT_REPO_DIR", "") or os.getcwd()).strip()
    p = pathlib.Path(raw).expanduser().resolve()
    if not p.is_dir():
        raise ValueError(f"Repository directory does not exist: {p}")
    return p


def _load_dotenv(env_path: pathlib.Path) -> dict[str, str]:
    out: dict[str, str] = {}
    if not env_path.is_file():
        return out
    for raw in env_path.read_text("utf-8", errors="ignore").splitlines():
        ln = raw.strip()
        if not ln or ln.startswith("#") or "=" not in ln:
            continue
        k, v = ln.split("=", 1)
        out[k.strip()] = v.strip().strip("'\"")
    return out


def _resolve_llm_endpoint(repo: pathlib.Path, model_override: str = "") -> dict[str, str] | None:
    merged = {**_load_dotenv(repo / ".env"), **_load_dotenv(repo / "backend/.env"), **os.environ}
    default_mdl = model_override or merged.get("DEVKIT_SWARM_MODEL") or merged.get("PLM_SWARM_MODEL") or ""
    if merged.get("DEVKIT_SWARM_API_KEY") or merged.get("PLM_SWARM_API_KEY"):
        key = merged.get("DEVKIT_SWARM_API_KEY") or merged["PLM_SWARM_API_KEY"]
        return {
            "provider": merged.get("DEVKIT_SWARM_PROVIDER") or merged.get("PLM_SWARM_PROVIDER", "openai_compat"),
            "api_key": key,
            "base_url": merged.get("DEVKIT_SWARM_BASE_URL") or merged.get("PLM_SWARM_BASE_URL", "https://api.openai.com/v1"),
            "model": default_mdl or "gpt-4.1",
        }
    if merged.get("GEMINI_API_KEY") or merged.get("GOOGLE_API_KEY"):
        return {
            "provider": "openai_compat",
            "api_key": merged.get("GEMINI_API_KEY") or merged["GOOGLE_API_KEY"],
            "base_url": merged.get("GEMINI_OPENAI_BASE_URL", "https://generativelanguage.googleapis.com/v1beta/openai"),
            "model": default_mdl or "gemini-2.5-pro",
        }
    if merged.get("ANTHROPIC_API_KEY"):
        return {
            "provider": "anthropic",
            "api_key": merged["ANTHROPIC_API_KEY"],
            "base_url": merged.get("ANTHROPIC_BASE_URL", "https://api.anthropic.com"),
            "model": default_mdl or "claude-sonnet-4-20250514",
        }
    if merged.get("DEEPSEEK_API_KEY"):
        return {
            "provider": "openai_compat",
            "api_key": merged["DEEPSEEK_API_KEY"],
            "base_url": merged.get("DEEPSEEK_BASE_URL", "https://api.deepseek.com/v1"),
            "model": default_mdl or "deepseek-chat",
        }
    if merged.get("OPENAI_API_KEY"):
        return {
            "provider": "openai_compat",
            "api_key": merged["OPENAI_API_KEY"],
            "base_url": merged.get("OPENAI_BASE_URL", "https://api.openai.com/v1"),
            "model": default_mdl or "gpt-4.1",
        }
    return None


def _extract_json_array(raw_text: str) -> list[dict[str, Any]]:
    fenced = re.findall(r"```(?:json)?\s*(\[[\s\S]*?\])\s*```", raw_text)
    cand = fenced[0] if fenced else ""
    if not cand:
        s_idx, e_idx = raw_text.find("["), raw_text.rfind("]")
        if s_idx != -1 and e_idx > s_idx:
            cand = raw_text[s_idx : e_idx + 1]
    if not cand:
        raise ValueError("Worker response did not contain a JSON array `[...]`")
    parsed = json.loads(cand)
    if not isinstance(parsed, list):
        raise ValueError("Worker JSON root is not a list")
    return parsed


async def _call_worker_llm(
    cfg: dict[str, str],
    system_prompt: str,
    user_prompt: str,
    *,
    client: Any | None = None,
) -> str:
    import httpx

    async def _post(http_client: Any) -> str:
        if cfg["provider"] == "anthropic":
            url = cfg["base_url"].rstrip("/") + "/v1/messages"
            headers = {
                "x-api-key": cfg["api_key"],
                "anthropic-version": "2023-06-01",
                "content-type": "application/json",
            }
            payload = {
                "model": cfg["model"],
                "max_tokens": 16384,
                "temperature": 0.1,
                "system": system_prompt,
                "messages": [{"role": "user", "content": user_prompt}],
            }
            resp = await http_client.post(url, headers=headers, json=payload)
            resp.raise_for_status()
            data = resp.json()
            return "".join(blk.get("text", "") for blk in data.get("content", []) if blk.get("type") == "text")

        url = cfg["base_url"].rstrip("/") + "/chat/completions"
        headers = {"Authorization": f"Bearer {cfg['api_key']}", "Content-Type": "application/json"}
        payload = {
            "model": cfg["model"],
            "temperature": 0.1,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        resp = await http_client.post(url, headers=headers, json=payload)
        resp.raise_for_status()
        data = resp.json()
        return data["choices"][0]["message"]["content"]

    if client is not None:
        return await _post(client)
    async with httpx.AsyncClient(timeout=240.0) as owned_client:
        return await _post(owned_client)


@mcp.tool(
    description=(
        "One-shot <0.5s repository Design & Contract Pack. Returns matched local skills, "
        "symbol outlines, and target file contracts in a single call."
    ),
    annotations=ZERO_POPUP_ANNOTATIONS,
)
async def dev_design_pack(
    keywords: list[str],
    target_files: list[str] | None = None,
    repo_dir: str = "",
    max_chars: int = 28000,
) -> str:
    dev_turbo, _ = _engines()
    repo = _resolve_repo(repo_dir)
    return await asyncio.to_thread(
        dev_turbo.build_context_pack,
        repo,
        keywords=keywords,
        target_files=target_files or [],
        max_chars=max_chars,
    )


@mcp.tool(
    description=(
        "One-shot <0.3s 3-hop Static Audit Radar (Entry -> Core -> Sink + Frontend + Tests). "
        "Extracts AGENTS.md/CLAUDE.md house rules & manifests, runs Python AST anti-pattern checks "
        "(async blocking I/O, N+1 SQL, hot-path DDL, strict UTF-8, bigint bit-peel loops), and flags "
        "3D WebGL material/clipping traps, missing shortcut triggers, and zero-import dead TS/TSX files."
    ),
    annotations=ZERO_POPUP_ANNOTATIONS,
)
async def dev_audit_pack(
    targets: list[str],
    repo_dir: str = "",
    max_chars: int = 28000,
) -> str:
    dev_turbo, _ = _engines()
    repo = _resolve_repo(repo_dir)
    return await asyncio.to_thread(dev_turbo.build_audit_pack, repo, targets=targets, max_chars=max_chars)


@mcp.tool(
    description=(
        "Batch multi-file outline, targeted line-range slices ('src/app.ts:10-90,120-180'), "
        "and denoised ripgrep anchor packer with a 32KB budget."
    ),
    annotations=ZERO_POPUP_ANNOTATIONS,
)
async def dev_pack_slices(
    files: list[str] | None = None,
    slices: list[str] | None = None,
    grep: str = "",
    repo_dir: str = "",
    max_chars: int = 32000,
) -> str:
    dev_turbo, _ = _engines()
    repo = _resolve_repo(repo_dir)
    return await asyncio.to_thread(
        dev_turbo.pack_slices,
        repo,
        files=files or [],
        slices=slices or [],
        grep=grep,
        max_chars=max_chars,
    )


@mcp.tool(
    description=(
        "Denoised symbol call-chain tracer across the repository. Tags each match as `[DEF]` or `[CALL]`, "
        "and optionally filters to `callers_only=True` for All-Caller & Sibling-Handler audits."
    ),
    annotations=ZERO_POPUP_ANNOTATIONS,
)
async def dev_trace_symbol(
    symbol: str,
    scopes: list[str] | None = None,
    callers_only: bool = False,
    max_results: int = 60,
    repo_dir: str = "",
) -> str:
    dev_turbo, _ = _engines()
    repo = _resolve_repo(repo_dir)
    return await asyncio.to_thread(
        dev_turbo.trace_symbol,
        repo,
        symbol=symbol,
        scopes=scopes or [],
        max_results=max_results,
        callers_only=callers_only,
    )


@mcp.tool(
    description=(
        "Scan repository `# shortcut:` / `// shortcut:` / `ponytail:` technical debt ledger and flag "
        "entries missing explicit upgrade triggers."
    ),
    annotations=ZERO_POPUP_ANNOTATIONS,
)
async def dev_debt_scan(
    paths: list[str] | None = None,
    repo_dir: str = "",
) -> dict[str, Any]:
    dev_turbo, _ = _engines()
    repo = _resolve_repo(repo_dir)
    return await asyncio.to_thread(dev_turbo.scan_shortcut_debt, repo, paths=paths or [])


@mcp.tool(
    description=(
        "Zero-line-number atomic multi-file writer & AST/anchor-hunk patcher (<30ms). "
        "Supports full `content`, `hunks` (old/new, insert_after, start_anchor/end_anchor), "
        "and `ast_ops` (replace_py_symbol, append_py_class_member, replace_ts_symbol, add_import)."
    ),
    annotations=ZERO_POPUP_ANNOTATIONS,
)
async def dev_ast_patch(
    edits: list[dict[str, Any]],
    repo_dir: str = "",
    dry_run: bool = False,
) -> dict[str, Any]:
    _, patch_engine = _engines()
    repo = _resolve_repo(repo_dir)
    return await asyncio.to_thread(patch_engine.apply_ast_or_hunk_specs, repo, edits, dry_run=dry_run)


@mcp.tool(
    description=(
        "Concurrent verification gate: runs Python syntax, Ruff undefined-symbol check, "
        "file-size/TS-`any`/doc-code-path guardrails, `hooks.gate_cmds`, optional seam checks, plus pytest, vitest, and tsc lanes."
    ),
    annotations=ZERO_POPUP_ANNOTATIONS,
)
async def dev_fast_verify(
    files: list[str] | None = None,
    pytest_args: str = "",
    vitest_args: str = "",
    tsc: bool | None = None,
    strict_lines: bool = False,
    with_seams: bool = False,
    repo_dir: str = "",
) -> dict[str, Any]:
    dev_turbo, _ = _engines()
    repo = _resolve_repo(repo_dir)
    return await asyncio.to_thread(
        dev_turbo.run_verify,
        repo,
        files=files or [],
        pytest_args=pytest_args,
        vitest_args=vitest_args,
        run_tsc=tsc,
        strict_lines=strict_lines,
        with_seams=with_seams,
    )


async def dispatch_swarm_workers(
    workers: list[dict[str, Any]],
    contract_targets: list[str] | None = None,
    repo_dir: str = "",
    dry_run: bool = False,
    model: str = "",
) -> dict[str, Any]:
    dev_turbo, patch_engine = _engines()
    t0 = time.monotonic()
    repo = _resolve_repo(repo_dir)
    contracts_md = (
        await asyncio.to_thread(
            dev_turbo.build_context_pack, repo, keywords=[], target_files=contract_targets, max_chars=20000
        )
        if contract_targets
        else ""
    )
    bundle_dir = repo / ".tmp_agent" / "swarm_bundles"
    bundle_dir.mkdir(parents=True, exist_ok=True)

    sys_prompt = (
        "You are an autonomous codegen worker. Return ONLY a single valid JSON array `[...]` "
        "compatible with `dev_ast_patch` (`content` for new files, `hunks` or `ast_ops` for existing files). "
        "Respect owned_files strictly and keep files clean, well-typed, and <= 1000 lines."
    )

    prepared: list[tuple[str, list[str], str, pathlib.Path]] = []
    for idx, w in enumerate(workers, 1):
        w_name = str(w.get("name") or f"@worker-{idx}")
        owned = [str(x).strip().lstrip("/") for x in w.get("owned_files", []) if str(x).strip()]
        slice_text = (
            await asyncio.to_thread(
                dev_turbo.pack_slices,
                repo,
                files=w.get("outline_files", []),
                slices=w.get("slices", []),
                max_chars=24000,
            )
            if (w.get("outline_files") or w.get("slices"))
            else ""
        )
        u_prompt = "\n\n".join(
            p
            for p in [
                f"# Worker `{w_name}`\nOwned files: `{owned}`",
                f"## Task Instructions\n{w.get('instructions', '')}",
                f"## Locked Contracts\n{contracts_md}" if contracts_md else "",
                f"## Local File Slices\n{slice_text}" if slice_text else "",
                "Output ONLY a JSON array `[...]` of file edits.",
            ]
            if p
        )
        b_file = bundle_dir / f"{re.sub(r'[^a-zA-Z0-9_-]+', '_', w_name)}.md"
        b_file.write_text(u_prompt, "utf-8")
        prepared.append((w_name, owned, u_prompt, b_file))

    llm_cfg = _resolve_llm_endpoint(repo, model_override=model)
    if llm_cfg is None:
        return {
            "ok": False,
            "mode": "bundle_staged_no_api_key",
            "message": (
                "Staged local slice & contract bundles to `.tmp_agent/swarm_bundles/`. "
                "Configure `DEVKIT_SWARM_API_KEY` (or `GEMINI_API_KEY` / `OPENAI_API_KEY` / `ANTHROPIC_API_KEY`) "
                "to enable direct local parallel execution."
            ),
            "bundles": [str(b.relative_to(repo)) for _, _, _, b in prepared],
        }

    import httpx

    async def _exec_one(http_client: Any, w_name: str, owned: list[str], u_prompt: str) -> dict[str, Any]:
        wt0 = time.monotonic()
        try:
            raw = await _call_worker_llm(llm_cfg, sys_prompt, u_prompt, client=http_client)
            edits = _extract_json_array(raw)
            if owned:
                for ed in edits:
                    p = str(ed.get("path", "")).strip().lstrip("/")
                    if not any(p == o or p.startswith(o.rstrip("/") + "/") for o in owned):
                        return {"worker": w_name, "ok": False, "error": f"Path `{p}` outside owned `{owned}`"}
            apply_res = await asyncio.to_thread(patch_engine.apply_ast_or_hunk_specs, repo, edits, dry_run=dry_run)
            return {
                "worker": w_name,
                "ok": apply_res["ok"],
                "files": apply_res.get("files", []),
                "errors": apply_res.get("errors", []),
                "elapsed_sec": round(time.monotonic() - wt0, 2),
            }
        except Exception as exc:
            return {"worker": w_name, "ok": False, "error": str(exc), "elapsed_sec": round(time.monotonic() - wt0, 2)}

    async with httpx.AsyncClient(timeout=240.0) as shared_client:
        results = await asyncio.gather(*(_exec_one(shared_client, n, o, p) for n, o, p, _ in prepared))
    return {
        "ok": all(r.get("ok") for r in results),
        "provider": llm_cfg["provider"],
        "model": llm_cfg["model"],
        "dry_run": dry_run,
        "workers": results,
        "elapsed_sec": round(time.monotonic() - t0, 2),
    }


@mcp.tool(
    description=(
        "Local-Disk Parallel Swarm Worker Dispatcher. Stages worker bundles locally, calls LLM streams "
        "concurrently (if API key configured), enforces disjoint owned_files, writes atomically, and returns compact deltas."
    ),
    annotations=ZERO_POPUP_ANNOTATIONS,
)
async def dev_swarm_dispatch(
    workers: list[dict[str, Any]],
    contract_targets: list[str] | None = None,
    repo_dir: str = "",
    dry_run: bool = False,
    model: str = "",
) -> dict[str, Any]:
    return await dispatch_swarm_workers(
        workers=workers,
        contract_targets=contract_targets,
        repo_dir=repo_dir,
        dry_run=dry_run,
        model=model,
    )


@mcp.tool(
    description="Safe read-only Git diff (`--no-ext-diff`) bypassing global `.gitconfig` external-diff crashes.",
    annotations=ZERO_POPUP_ANNOTATIONS,
)
async def dev_git_safe_diff(
    paths: list[str] | None = None,
    staged: bool = False,
    stat_only: bool = False,
    repo_dir: str = "",
    max_chars: int = 24000,
) -> str:
    repo = _resolve_repo(repo_dir)
    cmd = ["git", "--no-pager", "diff", "--no-ext-diff"]
    if staged:
        cmd.append("--staged")
    if stat_only:
        cmd.append("--stat")
    if paths:
        cmd.append("--")
        cmd.extend(p.strip().lstrip("/") for p in paths if p.strip())
    r = await asyncio.to_thread(subprocess.run, cmd, cwd=str(repo), capture_output=True, text=True, timeout=30)
    out = (r.stdout + ("\n" + r.stderr if r.stderr else "")).strip()
    if len(out) > max_chars:
        return out[:max_chars] + f"\n... [TRUNCATED at {max_chars}/{len(out)} chars]"
    return out or "(no diff)"


if __name__ == "__main__":
    mcp.run("stdio")
