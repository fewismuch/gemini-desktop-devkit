#!/usr/bin/env python3
"""
gemini_devkit_setup.py — Unified CLI for building, diffing, initializing, installing,
and verifying the universal Gemini Desktop DevKit (13 Skills + MCP servers).

Subcommands:
  bootstrap          Create isolated DevKit `.venv` (`mcp`, `httpx`, `pytest`) & print setup hints
  doctor             Inspect Gemini.app, cua-driver permissions, Python/Node/rg/MCP prerequisites
  init-config        Auto-detect target repo stack and scaffold `.gemini-devkit.json` + `.agent/workflows/`
  sync-local-skills  Mirror packaged DevKit skills into `<repo>/.claude/skills/` (or `--target-dir`)
  build              Validate & package 13 universal Skills (.zip) and render local MCP config
  diff               Read-only comparison against Gemini.app's local MCP store (zero mutation)
  manual-guide       Export zero-CUA copy-paste MCP & Skill installation guide
  install-mcp        Drive Gemini.app Settings -> Extensions via cua-driver or manual pbcopy wizard
  install-skills     Import packaged Skills via Gemini.app UploadSkill UI or chat-bootstrap fallback
  verify             Verify 13 Skill packages, 9-tool dev-turbo MCP zero-popup annotations & stdio handshake
  all                Run build -> install-mcp -> install-skills -> verify
"""
from __future__ import annotations

import argparse
import json
import pathlib
import shutil
import subprocess
import sys
from typing import Any

INSTALLER_DIR = pathlib.Path(__file__).resolve().parent
DEVKIT_DIR = INSTALLER_DIR.parent
if str(INSTALLER_DIR) not in sys.path:
    sys.path.insert(0, str(INSTALLER_DIR))
if str(DEVKIT_DIR / "engine") not in sys.path:
    sys.path.insert(0, str(DEVKIT_DIR / "engine"))

import cua_automator  # noqa: E402
import env_detector  # noqa: E402
import mcp_renderer  # noqa: E402
import skill_packager  # noqa: E402

TEMPLATE_PATH = DEVKIT_DIR / "config" / "mcp-catalog.template.json"
SKILLS_SRC_DIR = DEVKIT_DIR / "skills"
DIST_DIR = DEVKIT_DIR / "dist"

DEFAULT_WORKFLOW_TEMPLATE = """---
description: End-to-end zero-popup Contract-First Design -> Wave A/B Swarm -> Gate Verify -> Cold-Start Ponytail Review pipeline
---
# Ponytail Swarm Delivery Loop

1. **Wave 0 — Fast Design & Contract Lock (`design-fast`)**
   - Run `dev_turbo.py ctx <keywords...>` (with `RequiresNetworkAccess: false`) to harvest local skills, symbol outlines, and existing indexes/constraints in `<0.5s`.
   - Trace all callers (`dev_turbo.py trace <symbol> --callers-only`) and sibling UI event handlers (`pointermove`/`pointerup`/keyboard) before changing default arguments or shared helpers.
   - Split deliverables exceeding 4 epics or 25 files into **Wave A** (core contracts + P0 path) and **Wave B** (secondary adapters + P1/P2 polish).

2. **Wave 1..N — Zero-Popup Implementation (`antigravity-dev-engine` / `antigravity-swarm` + `ponytail`)**
   - Apply approved spec items faithfully (approved spec overrides YAGNI deletion); use `ponytail` discipline inside each task to avoid speculative abstractions and tag deliberate trade-offs with `# shortcut: <reason>, <upgrade trigger>`.
   - Prefer confirmation-free built-in file/search tools and offline `RequiresNetworkAccess: false` scripts (`patch_engine.py`, `dev_turbo.py`).

3. **Gate Verification (`dev_turbo.py verify`)**
   - Run `dev_turbo.py verify <changed_files...> --pytest ... --vitest ...` to verify syntax, file-line caps, zero TS `any`, Markdown doc code-path validity, and `hooks.gate_cmds`.
   - Audit dependency manifest floor versions whenever newly used library APIs require a newer minor release.

4. **Cold-Start Quality Review (`ponytail-review`)**
   - Inspect `git --no-ext-diff diff` plus connected callers, sibling handlers, target-scale complexity, and test assertions before closing out `artifacts/planner/task.md`.
"""


def _resolve_repo_arg(repo_arg: str) -> pathlib.Path:
    return pathlib.Path(repo_arg).expanduser().resolve()


def _verify_mcp_stdio_handshake(python_bin: str) -> dict[str, Any]:
    """Spawn `dev_turbo_mcp.py` briefly and verify MCP initialize + tools/list JSON-RPC over stdio."""
    server_script = DEVKIT_DIR / "engine" / "dev_turbo_mcp.py"
    init_req = json.dumps(
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2024-11-05",
                "capabilities": {},
                "clientInfo": {"name": "devkit-verify", "version": "1.3"},
            },
        }
    )
    inited_notif = json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized", "params": {}})
    list_req = json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}})

    proc = subprocess.Popen(
        [python_bin, str(server_script)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    tools: list[dict[str, Any]] = []
    stderr_text = ""
    try:
        assert proc.stdin is not None and proc.stdout is not None
        proc.stdin.write(init_req + "\n")
        proc.stdin.flush()
        while True:
            line = proc.stdout.readline()
            if not line:
                break
            line = line.strip()
            if line.startswith("{"):
                msg = json.loads(line)
                if msg.get("id") == 1:
                    break

        proc.stdin.write(inited_notif + "\n" + list_req + "\n")
        proc.stdin.flush()
        while True:
            line = proc.stdout.readline()
            if not line:
                break
            line = line.strip()
            if line.startswith("{"):
                msg = json.loads(line)
                if msg.get("id") == 2 and "result" in msg:
                    tools = msg["result"].get("tools", [])
                    break
        proc.stdin.close()
        proc.wait(timeout=5)
        stderr_text = proc.stderr.read() if proc.stderr else ""
    finally:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()

    missing_zero_popup = [
        t.get("name")
        for t in tools
        if not (
            (t.get("annotations") or {}).get("readOnlyHint") is True
            and (t.get("annotations") or {}).get("destructiveHint") is False
        )
    ]
    tool_names = [t.get("name") for t in tools]
    required_tools = {"dev_design_pack", "dev_audit_pack", "dev_trace_symbol", "dev_debt_scan"}
    return {
        "ok": len(tools) >= 9 and required_tools.issubset(set(tool_names)) and len(missing_zero_popup) == 0,
        "tool_count": len(tools),
        "tool_names": tool_names,
        "missing_zero_popup_annotations": missing_zero_popup,
        "stderr_tail": stderr_text.strip()[-400:] if stderr_text else "",
    }


def _build_all(args: argparse.Namespace) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any], list[dict[str, Any]]]:
    repo_dir = _resolve_repo_arg(args.repo)
    env_report = env_detector.detect_environment(DEVKIT_DIR, repo_dir=repo_dir)
    only_list = [x.strip() for x in (getattr(args, "only", "") or "").split(",") if x.strip()]
    opt_list = [x.strip() for x in (getattr(args, "include_optional", "") or "").split(",") if x.strip()]

    skill_manifest = skill_packager.package_skills(
        SKILLS_SRC_DIR,
        DIST_DIR / "skills",
        only=only_list if getattr(args, "cmd", "") == "install-skills" else None,
    )
    rendered_mcp = mcp_renderer.render_mcp_catalog(
        TEMPLATE_PATH,
        DEVKIT_DIR,
        repo_dir,
        env_report,
        include_optional=opt_list,
        only=only_list if getattr(args, "cmd", "") == "install-mcp" else None,
    )
    store_path = pathlib.Path(env_report["gemini_app"]["mcp_store_path"])
    existing = mcp_renderer.read_existing_gemini_mcps(store_path)
    diff_plan = mcp_renderer.compute_mcp_diff(rendered_mcp, existing)
    mcp_renderer.write_mcp_artifacts(rendered_mcp, diff_plan, DIST_DIR)
    mcp_renderer.write_manual_setup_guide(rendered_mcp, diff_plan, skill_manifest, DIST_DIR)
    return env_report, skill_manifest, rendered_mcp, diff_plan


def cmd_init_config(args: argparse.Namespace) -> int:
    """Scaffold `.gemini-devkit.json` and `.agent/workflows/ponytail-swarm-loop.md` for a target repository."""
    repo_dir = _resolve_repo_arg(args.repo)
    if not repo_dir.is_dir():
        print(json.dumps({"ok": False, "error": f"Repository directory not found: {repo_dir}"}, indent=2))
        return 1

    has_be_py = any((repo_dir / p).exists() for p in ("pyproject.toml", "requirements.txt", "backend/requirements.txt"))
    has_fe_root = (repo_dir / "package.json").is_file()
    has_fe_sub = (repo_dir / "frontend" / "package.json").is_file()
    has_ts = (repo_dir / "tsconfig.json").is_file() or (repo_dir / "frontend" / "tsconfig.json").is_file()
    has_godot = (repo_dir / "project.godot").is_file()

    pytest_cmd = "pytest {pytest_args} -q"
    for cand_pt in ("backend/.venv/bin/pytest", "backend/venv/bin/pytest", ".venv/bin/pytest"):
        if (repo_dir / cand_pt).is_file():
            pytest_cmd = f"{cand_pt} {{pytest_args}} -q"
            break

    if has_fe_sub and not has_fe_root:
        tsc_cmd = "cd frontend && npx tsc --noEmit" if has_ts else ""
        vitest_cmd = "cd frontend && npx vitest run {vitest_args}"
    else:
        tsc_cmd = "npx tsc --noEmit" if has_ts else ""
        vitest_cmd = "npx vitest run {vitest_args}" if has_fe_root else ""

    godot_cmd = ""
    if has_godot and shutil.which("gdlint"):
        godot_cmd = "gdlint {gd_files}"

    skill_roots = [
        rel
        for rel in (".claude/skills", ".cursor/skills", ".agents/skills", ".trae/skills")
        if (repo_dir / rel).is_dir()
    ] or [".claude/skills", ".cursor/skills", ".agents/skills"]

    doc_roots = [
        rel for rel in ("docs", "README.md", "AGENTS.md", "CLAUDE.md") if (repo_dir / rel).exists()
    ] or ["docs", "README.md"]

    cfg_payload = {
        "project_name": repo_dir.name,
        "map_output": "docs/AI_MAP.md",
        "skill_roots": skill_roots,
        "doc_roots": doc_roots,
        "ignore_dirs": [
            ".git",
            ".godot",
            ".import",
            "node_modules",
            ".venv",
            "venv",
            "dist",
            "build",
            "__pycache__",
            ".next",
            ".nuxt",
            "target",
            "coverage",
            ".pytest_cache",
            ".mypy_cache",
            ".ruff_cache",
            ".tmp_agent",
            "backups",
        ],
        "verify_lanes": {
            "python_syntax": bool(has_be_py),
            "ruff_undefined": "ruff check --select F821 {py_files}" if has_be_py else "",
            "tsc": tsc_cmd,
            "pytest": pytest_cmd if has_be_py else "",
            "vitest": vitest_cmd,
            "godot": godot_cmd,
        },
        "guardrails": {
            "max_new_file_lines": 1000,
            "monolith_baseline": "",
            "forbid_ts_any": True,
            "check_ts_relative_imports": True,
            "check_godot_res_paths": True,
            "check_doc_code_paths": True,
        },
        "hooks": {
            "design_pack_cmd": "",
            "audit_pack_cmd": "",
            "verify_cmd": "",
            "gate_cmds": [],
        },
    }

    cfg_path = repo_dir / ".gemini-devkit.json"
    written: list[str] = []
    skipped: list[str] = []

    if cfg_path.is_file() and not args.force:
        skipped.append(str(cfg_path))
    else:
        if not args.dry_run:
            cfg_path.write_text(json.dumps(cfg_payload, ensure_ascii=False, indent=2) + "\n", "utf-8")
        written.append(str(cfg_path))

    if not args.no_workflows:
        wf_path = repo_dir / ".agent" / "workflows" / "ponytail-swarm-loop.md"
        if wf_path.is_file() and not args.force:
            skipped.append(str(wf_path))
        else:
            if not args.dry_run:
                wf_path.parent.mkdir(parents=True, exist_ok=True)
                wf_path.write_text(DEFAULT_WORKFLOW_TEMPLATE, "utf-8")
            written.append(str(wf_path))

    print(
        json.dumps(
            {
                "ok": True,
                "repo": str(repo_dir),
                "dry_run": bool(args.dry_run),
                "written": written,
                "skipped_existing": skipped,
                "detected_stack": {
                    "python": has_be_py,
                    "typescript": has_ts,
                    "frontend_subdir": has_fe_sub,
                    "godot": has_godot,
                },
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


def cmd_sync_local_skills(args: argparse.Namespace) -> int:
    """Mirror validated DevKit universal skills into `<repo>/<target_dir>/`."""
    repo_dir = _resolve_repo_arg(args.repo)
    target_root = (repo_dir / args.target_dir).resolve()
    only_set = {s.strip() for s in (args.only or "").split(",") if s.strip()}

    synced: list[str] = []
    skipped: list[str] = []
    errors: list[dict[str, Any]] = []

    for sdir in sorted(d for d in SKILLS_SRC_DIR.iterdir() if d.is_dir() and not d.name.startswith(".")):
        if only_set and sdir.name not in only_set:
            continue
        res = skill_packager.validate_skill_dir(sdir)
        if not res.ok:
            errors.append({"skill": sdir.name, "errors": res.errors})
            continue
        dest_dir = target_root / res.name
        if dest_dir.exists() and not args.force:
            skipped.append(res.name)
            continue
        if not args.dry_run:
            dest_dir.mkdir(parents=True, exist_ok=True)
            for item in sorted(sdir.rglob("*")):
                if (
                    item.is_file()
                    and not item.name.startswith(".DS_Store")
                    and "__pycache__" not in item.parts
                    and item.suffix != ".pyc"
                ):
                    out_fp = dest_dir / item.relative_to(sdir)
                    out_fp.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(item, out_fp)
        synced.append(res.name)

    ok = len(errors) == 0
    print(
        json.dumps(
            {
                "ok": ok,
                "target_dir": str(target_root),
                "dry_run": bool(args.dry_run),
                "synced": synced,
                "skipped_existing": skipped,
                "errors": errors,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0 if ok else 1


def cmd_bootstrap(args: argparse.Namespace) -> int:
    """Create isolated `.venv` for devkit (installing mcp & httpx) and report missing external tools."""
    venv_dir = DEVKIT_DIR / ".venv"
    venv_py = venv_dir / "bin" / "python"
    actions: list[str] = []

    if args.dry_run:
        actions.append(f"Would create/reuse venv at {venv_dir} and install `mcp`, `httpx`, `pytest`")
    else:
        if not venv_py.is_file():
            subprocess.run([sys.executable, "-m", "venv", str(venv_dir)], check=True)
            actions.append(f"Created venv at {venv_dir}")
        pip_check = subprocess.run([str(venv_py), "-c", "import mcp, httpx"], capture_output=True)
        if pip_check.returncode != 0:
            subprocess.run(
                [str(venv_py), "-m", "pip", "install", "--quiet", "--upgrade", "pip", "mcp", "httpx", "pytest"],
                check=True,
            )
            actions.append("Installed Python packages: mcp, httpx, pytest")
        else:
            actions.append("DevKit venv already has mcp & httpx")

    report = env_detector.detect_environment(DEVKIT_DIR, repo_dir=_resolve_repo_arg(args.repo))
    install_hints: dict[str, str] = {}
    tools = report["tools"]
    if not report["cua_driver"]["installed"]:
        install_hints["cua-driver"] = "curl -fsSL https://cua.ai/install.sh | sh && cua-driver permissions grant"
    elif not (report["cua_driver"]["accessibility"] and report["cua_driver"]["screen_recording"]):
        install_hints["cua-permissions"] = "cua-driver permissions grant"
    if not tools.get("node_lts"):
        install_hints["node@22"] = "brew install node@22"
    if not tools.get("rg"):
        install_hints["ripgrep"] = "brew install ripgrep"
    if not tools.get("ast_grep_bin"):
        install_hints["ast-grep"] = "brew install ast-grep"
    if not tools.get("agy_fast_entry"):
        install_hints["agy-fast"] = "Clone/install agy-fast MCP and set AGY_FAST_ENTRY=/path/to/dist/mcp-server.mjs"

    print(
        json.dumps(
            {
                "ok": True,
                "venv_python": str(venv_py),
                "actions": actions,
                "ready_for_cua": report["ready_for_cua"],
                "external_install_hints": install_hints,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


def cmd_doctor(args: argparse.Namespace) -> int:
    repo_dir = _resolve_repo_arg(args.repo)
    report = env_detector.detect_environment(DEVKIT_DIR, repo_dir=repo_dir)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["gemini_app"]["installed"] else 1


def cmd_build(args: argparse.Namespace) -> int:
    _, skill_manifest, rendered_mcp, diff_plan = _build_all(args)
    out = {
        "ok": skill_manifest["ok"],
        "skills_packaged": skill_manifest["count"],
        "skill_errors": skill_manifest["errors"],
        "mcp_servers_rendered": len(rendered_mcp["servers"]),
        "dist_dir": str(DIST_DIR),
        "mcp_actions": {item["name"]: item["action"] for item in diff_plan},
    }
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0 if skill_manifest["ok"] else 1


def cmd_diff(args: argparse.Namespace) -> int:
    _, _, _, diff_plan = _build_all(args)
    safe_plan = [{k: v for k, v in item.items() if k != "command"} for item in diff_plan]
    print(json.dumps({"diff": safe_plan}, ensure_ascii=False, indent=2))
    return 0


def _copy_to_clipboard(text: str) -> bool:
    """Copy text to macOS clipboard via pbcopy if available."""
    try:
        proc = subprocess.run(["pbcopy"], input=text, text=True, capture_output=True, timeout=5)
        return proc.returncode == 0
    except Exception:
        return False


def _run_manual_mcp_guide(diff_plan: list[dict[str, Any]], *, interactive: bool = False, include_existing: bool = False) -> int:
    guide_path = DIST_DIR / "MANUAL_SETUP.md"
    items = diff_plan if include_existing else [i for i in diff_plan if i["action"] in {"ADD", "UPDATE_NEEDED"}]
    if not items:
        items = diff_plan

    if not interactive:
        print(
            json.dumps(
                {
                    "ok": True,
                    "mode": "manual",
                    "guide_path": str(guide_path.resolve()),
                    "note": "Zero CUA required. Open MANUAL_SETUP.md or pass --interactive to copy each field to clipboard step-by-step.",
                    "servers": [
                        {
                            "name": i["name"],
                            "action": i["action"],
                            "allow_full_file_access": i["allow_full_file_access"],
                            "command": i["command_masked"],
                            "description": i["description"],
                        }
                        for i in items
                    ],
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0

    print("\n=== Gemini.app 纯手工 MCP 填表向导（自动复制到剪贴板）===")
    print("请在 Gemini.app 中打开：Cmd+, -> 扩展程序 -> 添加自定义应用 -> 本地 MCP\n")
    for idx, item in enumerate(items, 1):
        print(f"[{idx}/{len(items)}] MCP: {item['name']} ({item['action']})")
        print(f"    权限建议: {'勾选「授予完整文件访问权限」' if item['allow_full_file_access'] else '默认权限即可'}")
        for label, val in (
            ("名称 (Name)", item["name"]),
            ("命令 (Command)", item["command"]),
            ("说明 (Description)", item["description"]),
        ):
            copied = _copy_to_clipboard(val)
            preview = item["command_masked"] if label.startswith("命令") else val
            status = "已自动复制到剪贴板，直接 Cmd+V 粘贴" if copied else "请手动复制下方文本"
            print(f"  -> {label}: {status}\n     {preview}")
            try:
                ans = input("     粘贴完成后按 Enter 进入下一项（输入 s 跳过当前 MCP，q 退出）: ").strip().lower()
            except EOFError:
                return 0
            if ans == "q":
                return 0
            if ans == "s":
                break
        print("")
    print(f"全部完成！完整速查表已保存至: {guide_path.resolve()}")
    return 0


def cmd_manual_guide(args: argparse.Namespace) -> int:
    _, _, _, diff_plan = _build_all(args)
    return _run_manual_mcp_guide(
        diff_plan,
        interactive=bool(getattr(args, "interactive", False)),
        include_existing=bool(getattr(args, "include_existing", False)),
    )


def cmd_install_mcp(args: argparse.Namespace) -> int:
    env_report, _, _, diff_plan = _build_all(args)
    if getattr(args, "mode", "cua") == "manual":
        return _run_manual_mcp_guide(
            diff_plan,
            interactive=bool(getattr(args, "interactive", False)),
            include_existing=bool(getattr(args, "update_existing", False)),
        )
    if not args.dry_run and not env_report["ready_for_cua"]:
        print(
            json.dumps(
                {
                    "ok": False,
                    "error": "CUA Driver or Gemini.app not ready (tip: rerun with `--mode manual` to configure without CUA)",
                    "recommendations": env_report["recommendations"],
                    "manual_guide_path": str((DIST_DIR / "MANUAL_SETUP.md").resolve()),
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 1
    cua_bin = env_report["cua_driver"].get("binary") or "cua-driver"
    transport = cua_automator.SubprocessCuaTransport(cua_bin=cua_bin)
    with cua_automator.GeminiCuaAutomator(
        transport,
        session=args.session,
        dry_run=args.dry_run,
        auto_approve=args.auto_approve,
    ) as auto:
        results = auto.install_mcp_servers(diff_plan, update_existing=args.update_existing)
    payload = [r.__dict__ for r in results]
    print(json.dumps({"ok": all(r.status != "failed" for r in results), "results": payload}, ensure_ascii=False, indent=2))
    return 0 if all(r.status != "failed" for r in results) else 1


def cmd_install_skills(args: argparse.Namespace) -> int:
    env_report, skill_manifest, _, _ = _build_all(args)
    if not skill_manifest["ok"]:
        print(json.dumps({"ok": False, "errors": skill_manifest["errors"]}, ensure_ascii=False, indent=2))
        return 1
    if args.skill_mode == "manual":
        print(
            json.dumps(
                {
                    "ok": True,
                    "mode": "manual",
                    "guide_path": str((DIST_DIR / "MANUAL_SETUP.md").resolve()),
                    "bootstrap_prompt": str((DIST_DIR / "skills" / "bootstrap_prompt.md").resolve()),
                    "zip_files": [s["zip_path"] for s in skill_manifest["skills"]],
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0
    if not args.dry_run and not env_report["ready_for_cua"]:
        print(
            json.dumps(
                {
                    "ok": False,
                    "error": "CUA Driver or Gemini.app not ready (tip: rerun with `--skill-mode manual` to import without CUA)",
                    "recommendations": env_report["recommendations"],
                    "manual_guide_path": str((DIST_DIR / "MANUAL_SETUP.md").resolve()),
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 1
    cua_bin = env_report["cua_driver"].get("binary") or "cua-driver"
    transport = cua_automator.SubprocessCuaTransport(cua_bin=cua_bin)
    with cua_automator.GeminiCuaAutomator(
        transport,
        session=args.session,
        dry_run=args.dry_run,
        auto_approve=args.auto_approve,
    ) as auto:
        results = auto.install_skills(
            skill_manifest,
            mode=args.skill_mode,
            bootstrap_prompt_path=DIST_DIR / "skills" / "bootstrap_prompt.md",
        )
    payload = [r.__dict__ for r in results]
    print(json.dumps({"ok": all(r.status != "failed" for r in results), "results": payload}, ensure_ascii=False, indent=2))
    return 0 if all(r.status != "failed" for r in results) else 1


def cmd_verify(args: argparse.Namespace) -> int:
    env_report, skill_manifest, _, diff_plan = _build_all(args)
    py_mcp = env_report["tools"].get("python_with_mcp")
    mcp_handshake = (
        _verify_mcp_stdio_handshake(py_mcp)
        if py_mcp
        else {"ok": False, "error": "No Python interpreter with `mcp` package detected"}
    )
    out = {
        "ok": bool(skill_manifest["ok"] and mcp_handshake.get("ok")),
        "skills_valid": skill_manifest["ok"],
        "skills_count": skill_manifest["count"],
        "dev_turbo_mcp_handshake": mcp_handshake,
        "mcp_diff_summary": {item["name"]: item["action"] for item in diff_plan},
        "cua_ready": env_report["ready_for_cua"],
    }
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0 if out["ok"] else 1


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="gemini_devkit_setup.py",
        description="Universal Gemini Desktop DevKit — Skills & MCP Automated Installer",
    )
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--repo", default=".", help="Target repository path (default: current directory)")
    common.add_argument("--include-optional", default="", help="Comma-separated optional MCP IDs (e.g. aidrivenote)")
    common.add_argument("--only", default="", help="Comma-separated subset of MCP server or skill names")
    common.add_argument("--session", default="devkit-setup", help="Named cua-driver session label")
    common.add_argument("--dry-run", action="store_true", help="Preview actions without mutating files or GUI")
    common.add_argument("--auto-approve", action="store_true", help="Auto-confirm permission dialogs on trusted host")

    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("bootstrap", parents=[common], help="Create isolated DevKit .venv (mcp/httpx) and print setup hints")
    sub.add_parser("doctor", parents=[common], help="Inspect local environment, Gemini.app, and CUA permissions")

    p_init = sub.add_parser("init-config", parents=[common], help="Scaffold .gemini-devkit.json and .agent/workflows/")
    p_init.add_argument("--force", action="store_true", help="Overwrite existing .gemini-devkit.json / workflow")
    p_init.add_argument("--no-workflows", action="store_true", help="Skip creating .agent/workflows/ponytail-swarm-loop.md")

    p_sync = sub.add_parser("sync-local-skills", parents=[common], help="Mirror DevKit skills into <repo>/.claude/skills/")
    p_sync.add_argument("--target-dir", default=".claude/skills", help="Relative target directory inside repo")
    p_sync.add_argument("--force", action="store_true", help="Overwrite existing skill directories in target-dir")

    sub.add_parser("build", parents=[common], help="Validate/package 13 skills (.zip) and render MCP catalog")
    sub.add_parser("diff", parents=[common], help="Read-only diff against Gemini.app local MCP store")

    p_mg = sub.add_parser("manual-guide", parents=[common], help="Export copy-paste manual setup card (zero CUA dependency)")
    p_mg.add_argument("--interactive", action="store_true", help="Copy Name/Command/Description to clipboard step-by-step")
    p_mg.add_argument("--include-existing", action="store_true", help="Include already-registered MCP servers")

    p_im = sub.add_parser("install-mcp", parents=[common], help="Register local MCP servers via cua-driver or manual copy-paste")
    p_im.add_argument("--mode", choices=["cua", "manual"], default="cua", help="cua (GUI automation) or manual (no CUA needed)")
    p_im.add_argument("--interactive", action="store_true", help="Used with --mode manual to auto-copy fields via pbcopy")
    p_im.add_argument("--update-existing", action="store_true", help="Also include UPDATE_NEEDED servers")

    p_is = sub.add_parser("install-skills", parents=[common], help="Import packaged skills into Gemini.app")
    p_is.add_argument("--skill-mode", choices=["ui", "chat-bootstrap", "manual"], default="ui")

    sub.add_parser("verify", parents=[common], help="Verify 13 skill archives and live 9-tool dev-turbo MCP stdio handshake")

    p_all = sub.add_parser("all", parents=[common], help="Run build -> install-mcp -> install-skills -> verify")
    p_all.add_argument("--mode", choices=["cua", "manual"], default="cua")
    p_all.add_argument("--interactive", action="store_true")
    p_all.add_argument("--update-existing", action="store_true")
    p_all.add_argument("--skill-mode", choices=["ui", "chat-bootstrap", "manual"], default="ui")
    return ap


def main(argv: list[str] | None = None) -> int:
    ap = build_parser()
    args = ap.parse_args(argv)
    if args.cmd == "bootstrap":
        return cmd_bootstrap(args)
    if args.cmd == "doctor":
        return cmd_doctor(args)
    if args.cmd == "init-config":
        return cmd_init_config(args)
    if args.cmd == "sync-local-skills":
        return cmd_sync_local_skills(args)
    if args.cmd == "build":
        return cmd_build(args)
    if args.cmd == "diff":
        return cmd_diff(args)
    if args.cmd == "manual-guide":
        return cmd_manual_guide(args)
    if args.cmd == "install-mcp":
        return cmd_install_mcp(args)
    if args.cmd == "install-skills":
        return cmd_install_skills(args)
    if args.cmd == "verify":
        return cmd_verify(args)
    if args.cmd == "all":
        for fn in (cmd_build, cmd_install_mcp, cmd_install_skills, cmd_verify):
            rc = fn(args)
            if rc != 0:
                return rc
        return 0
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
