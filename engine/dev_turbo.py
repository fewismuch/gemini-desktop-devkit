#!/usr/bin/env python3
"""
dev_turbo.py — Universal zero-popup local codebase probe, contract packer & concurrent verifier.

Works on ANY repository (Python, TypeScript/JS, Go, Rust, Monorepo) without hardcoded domain assumptions.
Optionally reads `<repo>/.gemini-devkit.json` for custom verify lanes, gate_cmds, ignore dirs, and skill roots.

Subcommands:
  map           [--repo .] [--write]               Generate compact repository architecture map (<10KB)
  ctx           <keywords...> [--repo .]           Single-turn <0.5s domain context + AST outline + local skills
  design-bundle <keywords...> [--files ...]        One-shot concurrent ctx + design_preflight + freeze_signatures
  preflight     [--files ...] [--spec ...]         Run bundled design_preflight.py directly without staging
  freeze        --files <targets...> [--out ...]   Run bundled freeze_signatures.py directly without staging
  seam-check    [--files ...] [--base ...]         Run bundled verify_seams_and_gates.py directly without staging
  review-pack   --out <path> [--spec ...]          Run bundled build_3hop_review_pack.py directly without staging
  audit-pack    <targets...> [--repo .]            <0.3s 3-hop topology + house rules + Python/TS static audit radar
  pack          [--files ...] [--slices ...]       32KB-capped multi-file outline & exact line-range slicer
  trace         <symbol> [--callers-only]          Denoised symbol call-chain search ([DEF] vs [CALL])
  debt          [paths...] [--strict] [--json]     Scan `shortcut:` / `ponytail:` technical debt ledger & triggers
  check-docs    <files...> [--repo .]              Verify Markdown doc links & inline code file paths exist on disk
  skills        [keyword] [--read]                 Discover & inspect local SSOT skills (.claude/.cursor/.agents)
  verify        <files...> [--strict-lines]        Concurrent syntax, lint, guardrails, doc-paths, gates, seams & tests
"""
from __future__ import annotations

import argparse
import ast
import concurrent.futures
import json
import os
import pathlib
import py_compile
import re
import shlex
import shutil
import subprocess
import sys
import time
from typing import Any

DEVKIT_ROOT = pathlib.Path(__file__).resolve().parent.parent

SKILL_SCRIPTS = {
    "preflight": "skills/design-fast/scripts/design_preflight.py",
    "freeze": "skills/design-fast/scripts/freeze_signatures.py",
    "seams": "skills/fast-file-ops/scripts/verify_seams_and_gates.py",
    "review_pack": "skills/ponytail-review/scripts/build_3hop_review_pack.py",
}

DEFAULT_IGNORE_DIRS = {
    ".git", "node_modules", ".venv", "venv", "dist", "build", "__pycache__",
    ".next", ".nuxt", "target", "coverage", ".pytest_cache", ".mypy_cache",
    ".ruff_cache", ".tmp_agent", "backups", ".godot", ".import",
}

DEFAULT_SKILL_ROOTS = [".claude/skills", ".cursor/skills", ".agents/skills"]
CODE_EXTENSIONS = {
    ".py", ".ts", ".tsx", ".js", ".jsx", ".go", ".rs", ".java", ".vue", ".svelte",
    ".gd", ".tscn", ".tres", ".gdshader",
}
TS_REL_IMPORT_RE = re.compile(r"(?:from|import)\s*(?:\(\s*)?['\"](\.\.?(?:\/[^'\"]*)?)['\"]")
GODOT_RES_PATH_RE = re.compile(r"['\"]res://([^'\"\s]+)['\"]")
SHORTCUT_RE = re.compile(r"(?:#|//|/\*+)\s*(shortcut|ponytail)\s*:\s*(.+?)(?:\*/)?$", re.IGNORECASE)
TRIGGER_HINT_RE = re.compile(
    r"(?:,|;|—|--|\bwhen\b|\bif\b|\bonce\b|\bafter\b|\bexceeds?\b|\bupgrade\b|\breplace\b|\bremove\b|当|超过|达到|待|一旦|若)",
    re.IGNORECASE,
)
MD_LINK_RE = re.compile(r"\[[^\]]+\]\(([^)\s]+)\)")
MD_INLINE_PATH_RE = re.compile(
    r"`([A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)+\.[A-Za-z0-9_]+(?::L?\d+(?:-L?\d+)?)?)`"
)
PLANNED_LINE_HINT_RE = re.compile(
    r"(?:\[NEW\]|\(new\)|新建|新增|待建|拟新增|拟建|已删除|删除|removed|deleted|planned|proposed|示例|example)",
    re.IGNORECASE,
)

# Process-local caches (benefit persistent MCP server & multi-step calls in one process)
_OUTLINE_CACHE: dict[tuple[str, int, int], str] = {}
_FILE_LIST_CACHE: dict[tuple[str, frozenset[str], int], tuple[float, list[pathlib.Path]]] = {}
_OUTLINE_CACHE_MAX = 1024
_FILE_LIST_TTL_SEC = 5.0


def _skill_script_path(key: str) -> pathlib.Path:
    rel = SKILL_SCRIPTS[key]
    p = DEVKIT_ROOT / rel
    if not p.is_file():
        raise FileNotFoundError(f"Bundled skill script not found: {p}")
    return p


def _find_rg_bin() -> str | None:
    found = shutil.which("rg")
    if found:
        return found
    for cand in ("/opt/homebrew/bin/rg", "/usr/local/bin/rg"):
        if os.path.isfile(cand) and os.access(cand, os.X_OK):
            return cand
    return None


def _check_ts_relative_imports(repo: pathlib.Path, rel: str, txt: str) -> list[str]:
    base_dir = (repo / rel).parent
    errs: list[str] = []
    exts = ("", ".ts", ".tsx", ".js", ".jsx", ".mjs", ".json", "/index.ts", "/index.tsx", "/index.js")
    for idx, ln in enumerate(txt.splitlines(), 1):
        s = ln.strip()
        if s.startswith(("//", "*")):
            continue
        for m in TS_REL_IMPORT_RE.finditer(ln):
            raw_imp = m.group(1).split("?")[0]
            cand_base = (base_dir / raw_imp).resolve()
            stripped = re.sub(r"\.(js|jsx|mjs)$", "", str(cand_base))
            found = any(pathlib.Path(str(cand_base) + ext).is_file() for ext in exts) or any(
                pathlib.Path(stripped + ext).is_file() for ext in (".ts", ".tsx")
            )
            if not found:
                errs.append(f"{rel}:{idx}: BROKEN_RELATIVE_IMPORT `{raw_imp}` does not resolve on disk")
    return errs[:10]


def _check_godot_res_paths(repo: pathlib.Path, rel: str, txt: str) -> list[str]:
    errs: list[str] = []
    for idx, ln in enumerate(txt.splitlines(), 1):
        s = ln.strip()
        if s.startswith("#"):
            continue
        for m in GODOT_RES_PATH_RE.finditer(ln):
            res_rel = m.group(1).split("?", 1)[0].strip()
            if not res_rel or any(ch in res_rel for ch in ("%", "{", "}", "*")):
                continue
            if not (repo / res_rel).exists():
                errs.append(f"{rel}:{idx}: BROKEN_GODOT_RES_PATH `res://{res_rel}` does not exist on disk")
    return errs[:10]


def check_doc_code_paths(repo: pathlib.Path, doc_files: list[str]) -> list[str]:
    """Verify Markdown links and repo-scoped inline backtick code paths exist on disk."""
    errs: list[str] = []
    top_entries = {p.name for p in repo.iterdir()} if repo.is_dir() else set()

    for raw_doc in doc_files:
        rel_doc = raw_doc.strip().lstrip("/")
        if not rel_doc.endswith(".md"):
            continue
        doc_fp = (repo / rel_doc).resolve()
        if not doc_fp.is_file():
            continue
        txt = doc_fp.read_text("utf-8", errors="ignore")
        in_fence = False
        for idx, ln in enumerate(txt.splitlines(), 1):
            stripped = ln.strip()
            if stripped.startswith("```"):
                in_fence = not in_fence
                continue
            if in_fence or PLANNED_LINE_HINT_RE.search(ln):
                continue

            # 1. Markdown links `[label](path#L10)` or `file:///abs/path#L10`
            for m_link in MD_LINK_RE.finditer(ln):
                target = m_link.group(1).strip()
                if target.startswith(("http://", "https://", "mailto:", "#", "data:")):
                    continue
                clean = target.split("#", 1)[0].split("?", 1)[0]
                if not clean:
                    continue
                if clean.startswith("file://"):
                    abs_p = pathlib.Path(clean.removeprefix("file://"))
                    try:
                        abs_p.relative_to(repo)
                    except ValueError:
                        continue
                    if not abs_p.exists():
                        errs.append(f"{rel_doc}:{idx}: MISSING_DOC_CODE_PATH `{clean}` does not exist on disk")
                else:
                    cand_rel = (doc_fp.parent / clean).resolve()
                    cand_root = (repo / clean.lstrip("/")).resolve()
                    if not cand_rel.exists() and not cand_root.exists():
                        errs.append(f"{rel_doc}:{idx}: MISSING_DOC_CODE_PATH `{clean}` does not exist on disk")

            # 2. Inline backtick repo-relative paths `` `backend/app/foo.py` ``
            for m_code in MD_INLINE_PATH_RE.finditer(ln):
                raw_ref = m_code.group(1)
                clean_ref = re.sub(r":L?\d+(?:-L?\d+)?$", "", raw_ref)
                first_seg = clean_ref.split("/", 1)[0]
                if first_seg in (".", "..") or first_seg not in top_entries:
                    continue
                if not (repo / clean_ref).exists():
                    errs.append(f"{rel_doc}:{idx}: MISSING_DOC_CODE_PATH `{clean_ref}` does not exist on disk")
    return errs[:30]


def load_devkit_config(repo: pathlib.Path) -> dict[str, Any]:
    cfg_path = repo / ".gemini-devkit.json"
    base: dict[str, Any] = {
        "project_name": repo.name,
        "map_output": "docs/AI_MAP.md",
        "skill_roots": list(DEFAULT_SKILL_ROOTS),
        "doc_roots": ["docs", "README.md", "AGENTS.md", "CLAUDE.md"],
        "ignore_dirs": sorted(DEFAULT_IGNORE_DIRS),
        "verify_lanes": {
            "python_syntax": True,
            "ruff_undefined": "ruff check --select F821 {py_files}",
            "tsc": "",
            "godot": "",
            "pytest": "pytest {pytest_args} -q",
            "vitest": "npx vitest run {vitest_args}",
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
    if cfg_path.is_file():
        try:
            user_cfg = json.loads(cfg_path.read_text("utf-8"))
            for k, v in user_cfg.items():
                if isinstance(v, dict) and isinstance(base.get(k), dict):
                    base[k] = {**base[k], **v}
                else:
                    base[k] = v
        except Exception:
            pass
    return base


def _ignore_set(cfg: dict[str, Any]) -> set[str]:
    return set(cfg.get("ignore_dirs") or DEFAULT_IGNORE_DIRS)


def list_repo_files(repo: pathlib.Path, cfg: dict[str, Any], limit: int = 8000) -> list[pathlib.Path]:
    ignored = _ignore_set(cfg)
    cache_key = (str(repo.resolve()), frozenset(ignored), limit)
    now = time.monotonic()
    cached = _FILE_LIST_CACHE.get(cache_key)
    if cached and (now - cached[0]) <= _FILE_LIST_TTL_SEC:
        return list(cached[1])

    results: list[pathlib.Path] = []
    rg_bin = _find_rg_bin()
    if rg_bin:
        cmd = [rg_bin, "--files", "--hidden", "--glob", "!.git/**", "--glob", "!.DS_Store"]
        for ig in sorted(ignored):
            cmd.extend(["--glob", f"!{ig}/**"])
        try:
            r = subprocess.run(cmd, check=False, cwd=str(repo), capture_output=True, text=True, timeout=15)
            if r.returncode in (0, 1) and r.stdout:
                for ln in r.stdout.splitlines():
                    rel = ln.strip()
                    if not rel:
                        continue
                    results.append(repo / rel)
                    if len(results) >= limit:
                        break
                if results:
                    results.sort()
                    _FILE_LIST_CACHE[cache_key] = (now, results)
                    return list(results)
        except Exception:
            results = []

    for root, dirs, files in os.walk(repo):
        dirs[:] = sorted(d for d in dirs if d not in ignored and not d.startswith(".git"))
        for fname in sorted(files):
            if fname.startswith(".DS_Store"):
                continue
            results.append(pathlib.Path(root) / fname)
            if len(results) >= limit:
                _FILE_LIST_CACHE[cache_key] = (now, results)
                return list(results)
    _FILE_LIST_CACHE[cache_key] = (now, results)
    return list(results)


def discover_local_skills(repo: pathlib.Path, cfg: dict[str, Any]) -> list[dict[str, str]]:
    skills: list[dict[str, str]] = []
    seen: set[str] = set()
    for root_rel in cfg.get("skill_roots") or DEFAULT_SKILL_ROOTS:
        root_dir = repo / root_rel
        if not root_dir.is_dir():
            continue
        for skill_md in sorted(root_dir.glob("*/SKILL.md")):
            name = skill_md.parent.name
            rel = str(skill_md.relative_to(repo))
            if rel in seen:
                continue
            seen.add(rel)
            desc = ""
            try:
                head = skill_md.read_text("utf-8", errors="ignore")[:1200]
                m_name = re.search(r"^name:\s*(.+)$", head, re.MULTILINE)
                m_desc = re.search(r"^description:\s*(.+)$", head, re.MULTILINE)
                if m_name:
                    name = m_name.group(1).strip().strip("'\"")
                if m_desc:
                    desc = m_desc.group(1).strip().strip("'\"")
            except Exception:
                pass
            skills.append({"name": name, "path": rel, "description": desc[:180]})
    return skills


def outline_file(path: pathlib.Path, repo: pathlib.Path) -> str:
    rel = str(path.relative_to(repo))
    cache_key: tuple[str, int, int] | None = None
    try:
        st = path.stat()
        cache_key = (str(path.resolve()), st.st_mtime_ns, st.st_size)
        cached = _OUTLINE_CACHE.get(cache_key)
        if cached is not None:
            return cached
        text = path.read_text("utf-8", errors="ignore")
    except Exception as exc:
        return f"### {rel} (unreadable: {exc})"
    lines = text.splitlines()
    header = f"### {rel} ({len(lines)} lines)"
    suffix = path.suffix.lower()
    items: list[str] = []

    if suffix == ".py":
        try:
            tree = ast.parse(text)
            for node in tree.body:
                if isinstance(node, ast.ClassDef):
                    bases = [ast.unparse(b) for b in node.bases] if node.bases else []
                    base_str = f"({', '.join(bases)})" if bases else ""
                    items.append(f"- L{node.lineno}-L{node.end_lineno} `class {node.name}{base_str}`")
                    for sub in node.body[:28]:
                        if isinstance(sub, ast.AnnAssign) and isinstance(sub.target, ast.Name):
                            cname = sub.target.id
                            ann_s = ast.unparse(sub.annotation) if sub.annotation else "Any"
                            val_s = ast.unparse(sub.value) if sub.value else ""
                            pk_s = f" [PK!=id:{cname}]" if ("primary_key=True" in val_s and cname != "id") else ""
                            trap_s = (
                                " [STR-UUID-TRAP]"
                                if (
                                    cname.endswith(("_id", "_uid"))
                                    and ("str" in ann_s or "String" in val_s)
                                    and "UUID" not in ann_s
                                    and "UUID" not in val_s
                                )
                                else ""
                            )
                            if pk_s or trap_s:
                                items.append(f"  - L{sub.lineno} `{cname}: {ann_s}`{pk_s}{trap_s}")
                        elif isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef)):
                            args = ", ".join(a.arg for a in sub.args.args[:6])
                            items.append(f"  - L{sub.lineno}-L{sub.end_lineno} `{sub.name}({args})`")
                elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    args = ", ".join(a.arg for a in node.args.args[:6])
                    prefix = "async def" if isinstance(node, ast.AsyncFunctionDef) else "def"
                    items.append(f"- L{node.lineno}-L{node.end_lineno} `{prefix} {node.name}({args})`")
        except SyntaxError as exc:
            items.append(f"- [SyntaxError L{exc.lineno}] {exc.msg}")
    elif suffix in {".ts", ".tsx", ".js", ".jsx"}:
        pat = re.compile(
            r"^\s*(export\s+(?:default\s+)?)?(async\s+)?(function|class|interface|type|const|enum)\s+([A-Za-z0-9_]+)"
        )
        for i, ln in enumerate(lines, 1):
            m = pat.match(ln)
            if m:
                items.append(f"- L{i} `{ln.strip()[:110]}`")
    elif suffix == ".go":
        pat = re.compile(r"^(func|type)\s+(.+?)\s*[\{\(]")
        for i, ln in enumerate(lines, 1):
            if pat.match(ln):
                items.append(f"- L{i} `{ln.strip()[:110]}`")
    elif suffix == ".rs":
        pat = re.compile(r"^\s*(?:pub\s+)?(?:async\s+)?(fn|struct|enum|trait|impl)\s+([A-Za-z0-9_<>, ]+)")
        for i, ln in enumerate(lines, 1):
            if pat.match(ln):
                items.append(f"- L{i} `{ln.strip()[:110]}`")
    elif suffix == ".gd":
        gd_pat = re.compile(
            r"^(?:class_name|extends|signal|enum|const|static\s+func|func|class|@export(?:_\w+)?\s+var|@onready\s+var)\b"
        )
        for i, ln in enumerate(lines, 1):
            s = ln.strip()
            if gd_pat.match(s):
                items.append(f"- L{i} `{s[:110]}`")
    elif suffix in {".tscn", ".tres"}:
        for i, ln in enumerate(lines, 1):
            s = ln.strip()
            if s.startswith(("[gd_scene", "[gd_resource", "[ext_resource", "[node ", "[connection ", "script = ExtResource")):
                items.append(f"- L{i} `{s[:120]}`")
    elif suffix == ".md":
        for i, ln in enumerate(lines, 1):
            if ln.startswith("#"):
                items.append(f"- L{i} {ln.strip()[:100]}")

    rendered = header + "\n- (no top-level symbols extracted)" if not items else header + "\n" + "\n".join(items[:60])
    if cache_key is not None:
        if len(_OUTLINE_CACHE) >= _OUTLINE_CACHE_MAX:
            _OUTLINE_CACHE.clear()
        _OUTLINE_CACHE[cache_key] = rendered
    return rendered


def build_repo_map(repo: pathlib.Path, cfg: dict[str, Any]) -> str:
    ignored = _ignore_set(cfg)
    top_dirs: list[tuple[str, list[str], int]] = []
    manifest_files: list[str] = []

    # Single-pass pruned file count across the repo (avoids unpruned rglob into node_modules/.venv)
    dir_counts: dict[str, int] = {}
    for fp in list_repo_files(repo, cfg, limit=50000):
        try:
            parts = fp.relative_to(repo).parts
        except ValueError:
            continue
        if len(parts) >= 2:
            dir_counts[parts[0]] = dir_counts.get(parts[0], 0) + 1

    for child in sorted(repo.iterdir()):
        if child.name in ignored or child.name.startswith("."):
            continue
        if child.is_file():
            if child.name in {
                "package.json",
                "pyproject.toml",
                "Cargo.toml",
                "go.mod",
                "project.godot",
                "Makefile",
                "AGENTS.md",
                "CLAUDE.md",
                "README.md",
                ".gemini-devkit.json",
            }:
                manifest_files.append(child.name)
            continue
        subs = sorted(
            d.name for d in child.iterdir() if d.is_dir() and d.name not in ignored and not d.name.startswith(".")
        )[:12]
        code_cnt = dir_counts.get(child.name, 0)
        top_dirs.append((child.name, subs, code_cnt))

    skills = discover_local_skills(repo, cfg)
    out = [
        f"# Architecture Map — {cfg.get('project_name', repo.name)}",
        "",
        f"> Generated by `dev_turbo.py map` | Root: `{repo.name}` | Local skills: `{len(skills)}`",
        "",
        "## Root Manifests",
        "- " + (", ".join(f"`{m}`" for m in manifest_files) if manifest_files else "(none)"),
        "",
        "## Directory Overview",
        "| Directory | Subdirectories (sample) | File Count |",
        "| :--- | :--- | ---: |",
    ]
    for name, subs, cnt in top_dirs[:40]:
        sub_str = ", ".join(f"`{s}`" for s in subs) if subs else "-"
        out.append(f"| `{name}/` | {sub_str} | {cnt} |")

    if skills:
        out += ["", "## Local SSOT Skills (Sample)", "| Skill | Path | Summary |", "| :--- | :--- | :--- |"]
        for sk in skills[:25]:
            out.append(f"| `{sk['name']}` | `{sk['path']}` | {sk['description'][:90]} |")

    return "\n".join(out) + "\n"


def resolve_files(repo: pathlib.Path, cfg: dict[str, Any], keywords: list[str], limit: int = 16) -> list[pathlib.Path]:
    all_files = list_repo_files(repo, cfg)
    kws = [k.lower() for k in keywords if k.strip()]
    scored: list[tuple[int, pathlib.Path]] = []
    for f in all_files:
        rel = str(f.relative_to(repo))
        low = rel.lower()
        score = 0
        for kw in kws:
            if f.stem.lower() == kw:
                score += 10
            elif kw in f.name.lower():
                score += 6
            elif kw in low:
                score += 3
        if score > 0:
            if f.suffix.lower() in CODE_EXTENSIONS:
                score += 2
            scored.append((score, f))
    scored.sort(key=lambda x: (-x[0], len(str(x[1]))))
    return [f for _, f in scored[:limit]]


def build_context_pack(
    repo: pathlib.Path,
    keywords: list[str],
    target_files: list[str] | None = None,
    max_chars: int = 28000,
) -> str:
    cfg = load_devkit_config(repo)
    hook_cmd = str((cfg.get("hooks") or {}).get("design_pack_cmd") or "").strip()
    if hook_cmd:
        kw_str = " ".join(shlex.quote(k) for k in keywords if k.strip())
        files_str = " ".join(shlex.quote(f) for f in (target_files or []) if f.strip())
        files_flag = f"--files {files_str}" if files_str else ""
        rendered = hook_cmd.format(
            repo=shlex.quote(str(repo)),
            keywords=kw_str,
            files=files_str,
            files_flag=files_flag,
        ).strip()
        try:
            r = subprocess.run(rendered, shell=True, cwd=str(repo), capture_output=True, text=True, timeout=30)
            if r.returncode == 0 and r.stdout.strip():
                out_txt = r.stdout.strip()
                if len(out_txt) > max_chars:
                    return out_txt[:max_chars] + f"\n\n... [TRUNCATED at {max_chars}/{len(out_txt)} chars]"
                return out_txt
        except Exception:
            pass

    parts: list[str] = [
        f"# Context Pack: {', '.join(keywords) or repo.name}",
        f"> Repo: `{repo.name}` | Config: `{'.gemini-devkit.json' if (repo / '.gemini-devkit.json').is_file() else 'auto'}`",
    ]

    skills = discover_local_skills(repo, cfg)
    low_kws = [k.lower() for k in keywords if k.strip()]
    matched_skills = [
        s
        for s in skills
        if not low_kws
        or any(k in s["name"].lower() or k in s["description"].lower() for k in low_kws)
    ]
    if matched_skills:
        parts.append("## Matching Local Skills")
        for s in matched_skills[:10]:
            parts.append(f"- `{s['name']}` (`{s['path']}`): {s['description']}")

    selected: list[pathlib.Path] = []
    seen: set[pathlib.Path] = set()
    for rel in target_files or []:
        p = (repo / rel.strip().lstrip("/")).resolve()
        if p.is_file() and p not in seen:
            selected.append(p)
            seen.add(p)
    for f in resolve_files(repo, cfg, keywords, limit=14):
        if f not in seen:
            selected.append(f)
            seen.add(f)

    parts.append("## Symbol Outlines & Contracts")
    for f in selected:
        parts.append(outline_file(f, repo))

    joined = "\n\n".join(parts)
    if len(joined) > max_chars:
        return joined[:max_chars] + f"\n\n... [TRUNCATED at {max_chars}/{len(joined)} chars]"
    return joined


def run_bundled_script(
    script_key: str,
    args: list[str],
    *,
    cwd: pathlib.Path,
    timeout: int = 90,
) -> subprocess.CompletedProcess[str]:
    script_path = _skill_script_path(script_key)
    cmd = [sys.executable, str(script_path), *args]
    return subprocess.run(cmd, cwd=str(cwd), capture_output=True, text=True, timeout=timeout, check=False)


def build_design_bundle(
    repo: pathlib.Path,
    keywords: list[str],
    target_files: list[str] | None = None,
    spec: str = "",
    max_chars: int = 36000,
    include_bodies: bool = True,
    max_body_lines: int = 250,
) -> str:
    """One-shot concurrent bundle: ctx + design_preflight + freeze_signatures + core full bodies + recent git log."""
    t0 = time.monotonic()
    cfg = load_devkit_config(repo)
    explicit = [f.strip().lstrip("/") for f in (target_files or []) if f.strip()]
    resolved = [str(p.relative_to(repo)) for p in resolve_files(repo, cfg, keywords, limit=12)] if keywords else []
    candidate_files = list(dict.fromkeys([*explicit, *resolved]))

    def _run_ctx() -> str:
        return build_context_pack(repo, keywords=keywords, target_files=explicit, max_chars=max(10000, max_chars // 3))

    def _run_preflight() -> str:
        if not candidate_files and not spec:
            return ""
        cli_args = ["--repo", str(repo)]
        if candidate_files:
            cli_args.extend(["--files", *candidate_files])
        if spec:
            cli_args.extend(["--spec", spec])
        r = run_bundled_script("preflight", cli_args, cwd=repo, timeout=45)
        return (r.stdout or r.stderr or "").strip()

    def _run_freeze() -> str:
        freeze_targets = [f for f in candidate_files if (repo / f).is_file() and f.endswith((".py", ".ts", ".tsx"))]
        if not freeze_targets:
            return ""
        r = run_bundled_script("freeze", ["--repo", str(repo), "--files", *freeze_targets[:20]], cwd=repo, timeout=45)
        return (r.stdout or r.stderr or "").strip()

    def _run_git_log() -> str:
        if not (repo / ".git").exists():
            return ""
        try:
            r = subprocess.run(
                ["git", "log", "-n", "5", "--oneline"],
                cwd=str(repo),
                capture_output=True,
                text=True,
                timeout=5,
                check=False,
            )
            if r.returncode == 0 and r.stdout.strip():
                return "## Recent Commits\n```\n" + r.stdout.strip() + "\n```"
        except Exception:
            pass
        return ""

    def _collect_bodies() -> str:
        if not include_bodies or not candidate_files:
            return ""
        body_parts: list[str] = []
        body_targets = [f for f in candidate_files if (repo / f).is_file()][:4]
        for rel in body_targets:
            fp = repo / rel
            try:
                lines = fp.read_text("utf-8", errors="ignore").splitlines()
            except Exception:
                continue
            if not lines:
                continue
            shown = lines[:max_body_lines]
            numbered = "\n".join(f"{i}: {ln}" for i, ln in enumerate(shown, 1))
            suffix_note = f" (truncated at L{max_body_lines}/{len(lines)})" if len(lines) > max_body_lines else f" ({len(lines)} lines)"
            body_parts.append(f"### {rel}{suffix_note}\n```\n{numbered}\n```")
        if not body_parts:
            return ""
        return "## Core Target File Bodies\n" + "\n\n".join(body_parts)

    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:
        fut_ctx = ex.submit(_run_ctx)
        fut_pre = ex.submit(_run_preflight)
        fut_frz = ex.submit(_run_freeze)
        fut_git = ex.submit(_run_git_log)
        ctx_out = fut_ctx.result()
        pre_out = fut_pre.result()
        frz_out = fut_frz.result()
        git_out = fut_git.result()
    bodies_out = _collect_bodies()

    elapsed_ms = round((time.monotonic() - t0) * 1000, 1)
    sections = [
        f"# DEV-TURBO DESIGN BUNDLE (`{repo.name}`, {len(candidate_files)} targets, {elapsed_ms} ms)",
        git_out,
        ctx_out,
        bodies_out,
        pre_out,
        frz_out,
    ]

    joined = "\n\n".join(s for s in sections if s)
    if len(joined) > max_chars:
        return joined[:max_chars] + f"\n\n... [TRUNCATED at {max_chars}/{len(joined)} chars]"
    return joined


def build_audit_pack(
    repo: pathlib.Path,
    targets: list[str],
    max_chars: int = 28000,
) -> str:
    try:
        from engine import audit_engine as _audit_engine
    except ImportError:
        import audit_engine as _audit_engine  # type: ignore[no-redef]

    cfg = load_devkit_config(repo)
    return _audit_engine.build_universal_audit_pack(
        repo,
        cfg,
        None,
        targets,
        max_chars=max_chars,
    )


def pack_slices(
    repo: pathlib.Path,
    files: list[str] | None = None,
    slices: list[str] | None = None,
    grep: str = "",
    max_chars: int = 32000,
) -> str:
    out: list[str] = []
    for rel in files or []:
        p = (repo / rel.strip().lstrip("/")).resolve()
        if p.is_file():
            out.append(outline_file(p, repo))
        else:
            out.append(f"### {rel} (not found)")

    for spec in slices or []:
        if ":" not in spec:
            p = (repo / spec.strip().lstrip("/")).resolve()
            if p.is_file():
                lines = p.read_text("utf-8", errors="ignore").splitlines()
                head = "\n".join(f"{i}: {ln}" for i, ln in enumerate(lines[:120], 1))
                out.append(f"### {spec} (L1-L{min(120, len(lines))}/{len(lines)})\n```\n{head}\n```")
            continue
        rel, rng_str = spec.rsplit(":", 1)
        p = (repo / rel.strip().lstrip("/")).resolve()
        if not p.is_file():
            out.append(f"### {rel} (not found)")
            continue
        lines = p.read_text("utf-8", errors="ignore").splitlines()
        for part in rng_str.split(","):
            part = part.strip()
            if "-" in part:
                s_s, e_s = part.split("-", 1)
                s_i, e_i = max(1, int(s_s)), min(len(lines), int(e_s))
            else:
                s_i = e_i = max(1, min(len(lines), int(part)))
            body = "\n".join(f"{i}: {lines[i - 1]}" for i in range(s_i, e_i + 1))
            out.append(f"### {rel}:{s_i}-{e_i} (total {len(lines)})\n```\n{body}\n```")

    if grep:
        out.append("## Ripgrep Matches\n" + trace_symbol(repo, grep, scopes=files or [], max_results=40))

    text = "\n\n".join(out) if out else "(empty pack)"
    if len(text) > max_chars:
        return text[:max_chars] + f"\n\n... [TRUNCATED at {max_chars}/{len(text)} chars]"
    return text


def _is_symbol_definition(line_body: str, symbol: str) -> bool:
    esc = re.escape(symbol)
    s = line_body.strip()
    patterns = (
        rf"^(?:async\s+)?def\s+{esc}\b",
        rf"^class(?:_name)?\s+{esc}\b",
        rf"^(?:export\s+(?:default\s+)?)?(?:async\s+)?(?:function|class|interface|type|const|let|var|enum)\s+{esc}\b",
        rf"^(?:static\s+)?(?:func(?:\s*\([^)]*\))?|type|signal)\s+{esc}\b",
        rf"^(?:@export(?:_\w+)?\s+|@onready\s+)?var\s+{esc}\b",
        rf"^(?:pub(?:\([^)]*\))?\s+)?(?:async\s+)?(?:fn|struct|enum|trait|type|const)\s+{esc}\b",
    )
    return any(re.search(pat, s) for pat in patterns)


def trace_symbol(
    repo: pathlib.Path,
    symbol: str,
    scopes: list[str] | None = None,
    max_results: int = 60,
    callers_only: bool = False,
) -> str:
    cfg = load_devkit_config(repo)
    rg_bin = _find_rg_bin()
    raw_hits: list[tuple[str, str, str]] = []

    if rg_bin:
        cmd = [rg_bin, "-n", "--no-heading", "--max-count", "20", "--fixed-strings", symbol]
        for ig in _ignore_set(cfg):
            cmd.extend(["--glob", f"!{ig}/**"])
        if scopes:
            cmd.extend(scopes)
        else:
            cmd.append(".")
        res = subprocess.run(cmd, cwd=str(repo), capture_output=True, text=True, timeout=20)
        for ln in res.stdout.splitlines():
            if not ln.strip():
                continue
            parts = ln.split(":", 2)
            if len(parts) == 3:
                rel_p = parts[0].removeprefix("./")
                raw_hits.append((rel_p, parts[1], parts[2].strip()[:140]))
    else:
        for f in list_repo_files(repo, cfg):
            rel_p = str(f.relative_to(repo))
            if scopes and not any(rel_p.startswith(sc.rstrip("/")) for sc in scopes):
                continue
            try:
                if f.stat().st_size > 2_000_000:
                    continue
                for idx, ln in enumerate(f.read_text("utf-8", errors="ignore").splitlines(), 1):
                    if symbol in ln:
                        raw_hits.append((rel_p, str(idx), ln.strip()[:140]))
                        if len(raw_hits) >= max_results * 3:
                            break
            except Exception:
                continue

    formatted: list[str] = []
    for rel_p, lno, body in raw_hits:
        is_def = _is_symbol_definition(body, symbol)
        if callers_only and is_def:
            continue
        tag = "DEF" if is_def else "CALL"
        formatted.append(f"{rel_p}:{lno}: [{tag}] {body}")
        if len(formatted) >= max_results:
            break
    return "\n".join(formatted) if formatted else "(no matches)"


def scan_shortcut_debt(repo: pathlib.Path, paths: list[str] | None = None) -> dict[str, Any]:
    """Scan repository for `# shortcut:` / `// shortcut:` / `ponytail:` technical debt markers."""
    cfg = load_devkit_config(repo)
    scoped = [p.strip().lstrip("/") for p in (paths or []) if p.strip()]
    rg_bin = _find_rg_bin()
    candidates: list[tuple[str, int, str]] = []

    if rg_bin:
        cmd = [rg_bin, "-n", "--no-heading", "-i", r"(?:#|//|/\*+)\s*(?:shortcut|ponytail)\s*:"]
        for ig in _ignore_set(cfg):
            cmd.extend(["--glob", f"!{ig}/**"])
        if scoped:
            cmd.extend(scoped)
        else:
            cmd.append(".")
        res = subprocess.run(cmd, cwd=str(repo), capture_output=True, text=True, timeout=20)
        for ln in res.stdout.splitlines():
            parts = ln.split(":", 2)
            if len(parts) == 3 and parts[1].isdigit():
                candidates.append((parts[0].removeprefix("./"), int(parts[1]), parts[2]))
    else:
        for f in list_repo_files(repo, cfg):
            rel_p = str(f.relative_to(repo))
            if scoped and not any(rel_p == sc or rel_p.startswith(sc.rstrip("/") + "/") for sc in scoped):
                continue
            if f.suffix.lower() not in (CODE_EXTENSIONS | {".sh", ".yaml", ".yml", ".toml"}):
                continue
            try:
                for idx, ln in enumerate(f.read_text("utf-8", errors="ignore").splitlines(), 1):
                    if "shortcut" in ln.lower() or "ponytail" in ln.lower():
                        candidates.append((rel_p, idx, ln))
            except Exception:
                continue

    items: list[dict[str, Any]] = []
    for rel_p, lno, ln in candidates:
        m = SHORTCUT_RE.search(ln)
        if not m:
            continue
        tag = m.group(1).lower()
        payload = m.group(2).strip()
        has_trigger = bool(TRIGGER_HINT_RE.search(payload))
        if "," in payload:
            reason, upgrade_when = [x.strip() for x in payload.split(",", 1)]
        elif ";" in payload:
            reason, upgrade_when = [x.strip() for x in payload.split(";", 1)]
        else:
            reason, upgrade_when = payload, (payload if has_trigger else "")
        items.append({
            "path": rel_p,
            "line": lno,
            "tag": tag,
            "reason": reason,
            "upgrade_when": upgrade_when,
            "has_trigger": has_trigger,
            "raw": payload,
        })

    missing_cnt = sum(1 for it in items if not it["has_trigger"])
    return {
        "ok": missing_cnt == 0,
        "count": len(items),
        "missing_trigger_count": missing_cnt,
        "items": items,
    }


def _select_applicable_gates(
    repo: pathlib.Path,
    gate_specs: list[Any],
    target_files: list[str],
) -> list[tuple[str, str]]:
    if not gate_specs:
        return []
    files_str = " ".join(shlex.quote(f) for f in target_files)
    selected: list[tuple[str, str]] = []
    for idx, spec in enumerate(gate_specs, 1):
        if isinstance(spec, str):
            cmd_tpl = spec.strip()
            name = f"gate_{idx}"
            prefixes: list[str] = []
            always = True
        elif isinstance(spec, dict):
            cmd_tpl = str(spec.get("cmd") or "").strip()
            name = str(spec.get("name") or f"gate_{idx}")
            prefixes = [str(p).lstrip("/") for p in (spec.get("when_prefix") or []) if str(p).strip()]
            always = bool(spec.get("always", not prefixes))
        else:
            continue
        if not cmd_tpl:
            continue
        if prefixes and target_files and not any(
            any(tf.startswith(pref) for pref in prefixes) for tf in target_files
        ):
            continue
        if prefixes and not target_files and not always:
            continue
        rendered = cmd_tpl.format(repo=shlex.quote(str(repo)), files=files_str).strip()
        selected.append((name, rendered))
    return selected


def _exec_single_gate(repo: pathlib.Path, name: str, rendered: str) -> tuple[dict[str, Any], str | None]:
    st = time.monotonic()
    r = subprocess.run(rendered, shell=True, cwd=str(repo), capture_output=True, text=True, timeout=90)
    out = (r.stdout + ("\n" + r.stderr if r.stderr else "")).strip()
    ok = r.returncode == 0
    rec = {
        "name": name,
        "ok": ok,
        "command": rendered,
        "returncode": r.returncode,
        "elapsed_sec": round(time.monotonic() - st, 2),
        "output": out[-1200:],
    }
    issue = None if ok else f"gate[{name}]: " + (out[-600:] or f"exited with code {r.returncode}")
    return rec, issue


def _run_gate_cmds(
    repo: pathlib.Path,
    gate_specs: list[Any],
    target_files: list[str],
) -> tuple[list[dict[str, Any]], list[str]]:
    selected = _select_applicable_gates(repo, gate_specs, target_files)
    if not selected:
        return [], []
    if len(selected) == 1:
        rec, issue = _exec_single_gate(repo, selected[0][0], selected[0][1])
        return [rec], ([issue] if issue else [])

    results: list[dict[str, Any]] = []
    issues: list[str] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=min(6, len(selected))) as ex:
        futs = [ex.submit(_exec_single_gate, repo, name, cmd) for name, cmd in selected]
        for fut in futs:
            rec, issue = fut.result()
            results.append(rec)
            if issue:
                issues.append(issue)
    return results, issues


def _run_seam_lane(repo: pathlib.Path, target_files: list[str], base_ref: str = "") -> dict[str, Any]:
    st = time.monotonic()
    cli_args = ["--repo", str(repo), "--json"]
    if target_files:
        cli_args.extend(["--files", *target_files])
    if base_ref:
        cli_args.extend(["--base", base_ref])
    r = run_bundled_script("seams", cli_args, cwd=repo, timeout=90)
    elapsed = round(time.monotonic() - st, 2)
    raw_out = (r.stdout or "").strip()
    try:
        parsed = json.loads(raw_out)
        violations = list(parsed.get("violations") or [])
        return {
            "ok": bool(parsed.get("passed", r.returncode == 0)),
            "elapsed_sec": elapsed,
            "violation_count": len(violations),
            "issues": violations,
        }
    except Exception:
        err_txt = (r.stderr or raw_out or f"verify_seams_and_gates exited with code {r.returncode}").strip()
        return {
            "ok": r.returncode == 0,
            "elapsed_sec": elapsed,
            "violation_count": 0 if r.returncode == 0 else 1,
            "issues": [] if r.returncode == 0 else [f"seams: {err_txt[-600:]}"],
        }


def run_verify(
    repo: pathlib.Path,
    files: list[str] | None = None,
    pytest_args: str = "",
    vitest_args: str = "",
    run_tsc: bool | None = None,
    strict_lines: bool = False,
    with_seams: bool = False,
    base_ref: str = "",
) -> dict[str, Any]:
    t0 = time.monotonic()
    cfg = load_devkit_config(repo)
    target_files = [f.strip().lstrip("/") for f in (files or []) if f.strip()]
    guard_cfg = cfg.get("guardrails", {})
    hooks_cfg = cfg.get("hooks") or {}
    gate_specs = list(hooks_cfg.get("gate_cmds") or [])
    applicable_gates = _select_applicable_gates(repo, gate_specs, target_files)
    doc_issues = (
        check_doc_code_paths(repo, target_files)
        if bool(guard_cfg.get("check_doc_code_paths", True))
        else []
    )
    pool_size = min(8, max(4, os.cpu_count() or 4))

    # Optional project-specific deep verification hook (e.g., monorepo warm-daemon verifier)
    hook_verify = str(hooks_cfg.get("verify_cmd") or "").strip()
    if hook_verify:
        files_str = " ".join(shlex.quote(f) for f in target_files)
        pt_flag = f"--pytest {shlex.quote(pytest_args.strip())}" if pytest_args.strip() else ""
        vt_flag = f"--vitest {shlex.quote(vitest_args.strip())}" if vitest_args.strip() else ""
        rendered = hook_verify.format(
            repo=shlex.quote(str(repo)),
            files=files_str,
            pytest_args=pytest_args.strip(),
            pytest_flag=pt_flag,
            vitest_args=vitest_args.strip(),
            vitest_flag=vt_flag,
        ).strip()

        with concurrent.futures.ThreadPoolExecutor(max_workers=pool_size) as ex:
            fut_hook = ex.submit(
                subprocess.run,
                rendered,
                shell=True,
                cwd=str(repo),
                capture_output=True,
                text=True,
                timeout=120,
            )
            gate_futs = [ex.submit(_exec_single_gate, repo, g_name, g_cmd) for g_name, g_cmd in applicable_gates]
            fut_seams = ex.submit(_run_seam_lane, repo, target_files, base_ref) if with_seams else None

            r = fut_hook.result()
            gate_results: list[dict[str, Any]] = []
            gate_issues: list[str] = []
            for gf in gate_futs:
                rec, issue = gf.result()
                gate_results.append(rec)
                if issue:
                    gate_issues.append(issue)
            seam_res = fut_seams.result() if fut_seams is not None else None

        out = (r.stdout + ("\n" + r.stderr if r.stderr else "")).strip()
        hook_issues: list[str] = []
        if r.returncode != 0:
            hook_issues.append(out[-800:] or f"Hook exited with code {r.returncode}")
        hook_issues.extend(doc_issues)
        hook_issues.extend(gate_issues)
        if seam_res:
            hook_issues.extend(seam_res.get("issues", []))

        res_payload: dict[str, Any] = {
            "ok": r.returncode == 0
            and not doc_issues
            and not gate_issues
            and (seam_res is None or bool(seam_res.get("ok"))),
            "mode": "project_hook",
            "command": rendered,
            "elapsed_sec": round(time.monotonic() - t0, 2),
            "output": out[-3000:],
            "issues": hook_issues,
        }
        if gate_results:
            res_payload["gates"] = gate_results
        if seam_res is not None:
            res_payload["seams"] = seam_res
        return res_payload

    lanes_cfg = cfg.get("verify_lanes", {})
    max_lines = int(guard_cfg.get("max_new_file_lines", 1000))
    forbid_any = bool(guard_cfg.get("forbid_ts_any", True))
    check_rel_imp = bool(guard_cfg.get("check_ts_relative_imports", True))
    check_godot_res = bool(guard_cfg.get("check_godot_res_paths", True))
    has_godot_project = (repo / "project.godot").is_file()
    baseline_caps: dict[str, int] = {}
    base_rel = str(guard_cfg.get("monolith_baseline") or "").strip()
    if not strict_lines and base_rel and (repo / base_rel).is_file():
        try:
            b_data = json.loads((repo / base_rel).read_text("utf-8"))
            baseline_caps = {
                str(k): int(v)
                for k, v in (b_data.get("files", b_data) or {}).items()
                if isinstance(v, (int, float))
            }
        except Exception:
            baseline_caps = {}

    py_files = [f for f in target_files if f.endswith(".py") and (repo / f).is_file()]
    ts_files = [f for f in target_files if f.endswith((".ts", ".tsx")) and (repo / f).is_file()]
    gd_files = [f for f in target_files if f.endswith(".gd") and (repo / f).is_file()]

    issues: list[str] = []
    lane_results: dict[str, dict[str, Any]] = {}

    def _lane_static() -> dict[str, Any]:
        local_issues: list[str] = list(doc_issues)
        for rel in target_files:
            p = repo / rel
            if not p.is_file():
                continue
            txt = p.read_text("utf-8", errors="ignore")
            n_lines = len(txt.splitlines())
            eff_cap = max_lines if strict_lines else baseline_caps.get(rel, max_lines)
            if n_lines > eff_cap:
                local_issues.append(f"{rel}: {n_lines} lines exceeds guardrail cap {eff_cap}")
            if rel.endswith(".py") and lanes_cfg.get("python_syntax", True):
                try:
                    py_compile.compile(str(p), doraise=True)
                except py_compile.PyCompileError as exc:
                    local_issues.append(f"{rel}: Python syntax error: {exc.msg}")
            if rel.endswith((".ts", ".tsx")):
                if forbid_any:
                    for i, ln in enumerate(txt.splitlines(), 1):
                        if re.search(r"(:\s*any\b|\bas\s+any\b)", ln):
                            local_issues.append(f"{rel}:{i}: forbidden TypeScript 'any'")
                if check_rel_imp:
                    local_issues.extend(_check_ts_relative_imports(repo, rel, txt))
            if check_godot_res and rel.endswith((".gd", ".tscn", ".tres")) and (has_godot_project or rel.endswith(".gd")):
                local_issues.extend(_check_godot_res_paths(repo, rel, txt))
        if py_files and lanes_cfg.get("ruff_undefined") and shutil.which("ruff"):
            cmd_str = str(lanes_cfg["ruff_undefined"]).format(py_files=" ".join(shlex.quote(f) for f in py_files))
            r = subprocess.run(cmd_str, shell=True, cwd=str(repo), capture_output=True, text=True, timeout=30)
            if r.returncode != 0:
                local_issues.append("ruff: " + (r.stdout + r.stderr).strip()[:600])
        return {"ok": len(local_issues) == 0, "issues": local_issues}

    def _lane_cmd(name: str, cmd_str: str) -> dict[str, Any]:
        st = time.monotonic()
        r = subprocess.run(cmd_str, shell=True, cwd=str(repo), capture_output=True, text=True, timeout=120)
        out = (r.stdout + ("\n" + r.stderr if r.stderr else "")).strip()
        return {
            "ok": r.returncode == 0,
            "returncode": r.returncode,
            "elapsed_sec": round(time.monotonic() - st, 2),
            "output": out[-1600:],
        }

    futures: dict[str, concurrent.futures.Future[dict[str, Any]]] = {}
    gate_futs: list[concurrent.futures.Future[tuple[dict[str, Any], str | None]]] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=pool_size) as ex:
        futures["static"] = ex.submit(_lane_static)
        if pytest_args.strip():
            pt_tpl = str(lanes_cfg.get("pytest") or "pytest {pytest_args} -q")
            futures["pytest"] = ex.submit(_lane_cmd, "pytest", pt_tpl.format(pytest_args=pytest_args.strip()))
        if vitest_args.strip():
            vt_tpl = str(lanes_cfg.get("vitest") or "npx vitest run {vitest_args}")
            futures["vitest"] = ex.submit(_lane_cmd, "vitest", vt_tpl.format(vitest_args=vitest_args.strip()))
        tsc_cmd = str(lanes_cfg.get("tsc") or "").strip()
        should_tsc = run_tsc if run_tsc is not None else bool(ts_files and tsc_cmd)
        if should_tsc and tsc_cmd:
            futures["tsc"] = ex.submit(_lane_cmd, "tsc", tsc_cmd)
        gd_cmd = str(lanes_cfg.get("godot") or "").strip()
        if gd_files and gd_cmd:
            gd_files_str = " ".join(shlex.quote(f) for f in gd_files)
            futures["godot"] = ex.submit(_lane_cmd, "godot", gd_cmd.format(gd_files=gd_files_str))
        if with_seams:
            futures["seams"] = ex.submit(_run_seam_lane, repo, target_files, base_ref)
        for g_name, g_cmd in applicable_gates:
            gate_futs.append(ex.submit(_exec_single_gate, repo, g_name, g_cmd))

        for name, fut in futures.items():
            res = fut.result()
            lane_results[name] = res
            if name in ("static", "seams"):
                issues.extend(res.get("issues", []))

        gate_results: list[dict[str, Any]] = []
        gate_issues: list[str] = []
        for gf in gate_futs:
            rec, issue = gf.result()
            gate_results.append(rec)
            if issue:
                gate_issues.append(issue)

    if gate_results:
        lane_results["gates"] = {"ok": len(gate_issues) == 0, "gates": gate_results}
        issues.extend(gate_issues)

    return {
        "ok": all(v.get("ok", False) for v in lane_results.values()),
        "elapsed_sec": round(time.monotonic() - t0, 2),
        "lanes": lane_results,
        "issues": issues,
    }


def format_verify_compact(res: dict[str, Any]) -> str:
    elapsed = res.get("elapsed_sec", 0)
    if res.get("mode") == "project_hook":
        parts = ["hook"]
        if res.get("gates"):
            parts.append(f"gates({len(res['gates'])})")
        if res.get("seams") is not None:
            parts.append("seams")
    else:
        lanes = res.get("lanes") or {}
        parts = [
            f"{k}={'ok' if v.get('ok') else 'FAIL'}"
            for k, v in lanes.items()
        ]
    status = "OK" if res.get("ok") else "FAIL"
    head = f"{status} ({elapsed}s): {', '.join(parts)}"
    if res.get("ok"):
        return head

    lines = [head]
    for issue in (res.get("issues") or [])[:30]:
        lines.append(f"- {issue}")
    for name, lane in (res.get("lanes") or {}).items():
        if not lane.get("ok") and lane.get("output"):
            lines.append(f"[{name}]\n{lane['output'][-1000:]}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="dev_turbo.py", description="Universal fast local codebase probe & verifier")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_map = sub.add_parser("map", help="Generate compact architecture map")
    p_map.add_argument("--repo", default=".")
    p_map.add_argument("--write", action="store_true")

    p_ctx = sub.add_parser("ctx", help="Pack domain context, outlines & matching skills")
    p_ctx.add_argument("keywords", nargs="*")
    p_ctx.add_argument("--repo", default=".")
    p_ctx.add_argument("--files", nargs="*", default=[])
    p_ctx.add_argument("--max-chars", type=int, default=28000)

    p_db = sub.add_parser("design-bundle", help="One-shot concurrent ctx + bodies + design_preflight + freeze_signatures")
    p_db.add_argument("keywords", nargs="*")
    p_db.add_argument("--repo", default=".")
    p_db.add_argument("--files", nargs="*", default=[])
    p_db.add_argument("--spec", default="")
    p_db.add_argument("--max-chars", type=int, default=36000)
    p_db.add_argument("--no-bodies", action="store_true", help="Omit full target file bodies (outlines only)")

    p_pre = sub.add_parser("preflight", help="Run bundled design_preflight.py directly without staging")
    p_pre.add_argument("--repo", default=".")
    p_pre.add_argument("--files", nargs="*", default=[])
    p_pre.add_argument("--spec", default="")
    p_pre.add_argument("--out", default="")

    p_frz = sub.add_parser("freeze", help="Run bundled freeze_signatures.py directly without staging")
    p_frz.add_argument("--repo", default=".")
    p_frz.add_argument("--files", nargs="+", required=True)
    p_frz.add_argument("--out", default="")

    p_seam = sub.add_parser("seam-check", help="Run bundled verify_seams_and_gates.py directly without staging")
    p_seam.add_argument("--repo", default=".")
    p_seam.add_argument("--files", nargs="*", default=[])
    p_seam.add_argument("--base", default="")
    p_seam.add_argument("--json", action="store_true")

    p_rpk = sub.add_parser("review-pack", help="Run bundled build_3hop_review_pack.py directly without staging")
    p_rpk.add_argument("--repo", default=".")
    p_rpk.add_argument("--base", default="")
    p_rpk.add_argument("--spec", default="")
    p_rpk.add_argument("--max-kb", type=int, default=220)
    p_rpk.add_argument("--out", required=True)

    p_aud = sub.add_parser("audit-pack", help="3-hop topology + house rules + static AST/TS audit radar")
    p_aud.add_argument("targets", nargs="*")
    p_aud.add_argument("--repo", default=".")
    p_aud.add_argument("--max-chars", type=int, default=28000)

    p_pack = sub.add_parser("pack", help="Pack file outlines & targeted line slices")
    p_pack.add_argument("--repo", default=".")
    p_pack.add_argument("--files", nargs="*", default=[])
    p_pack.add_argument("--slices", nargs="*", default=[])
    p_pack.add_argument("--grep", default="")
    p_pack.add_argument("--max-chars", type=int, default=32000)

    p_trace = sub.add_parser("trace", help="Denoised symbol trace ([DEF] vs [CALL])")
    p_trace.add_argument("symbol")
    p_trace.add_argument("--repo", default=".")
    p_trace.add_argument("--scope", nargs="*", default=[])
    p_trace.add_argument("--callers-only", action="store_true", help="Exclude symbol definitions and show call sites")

    p_debt = sub.add_parser("debt", help="Scan `shortcut:` / `ponytail:` technical debt ledger")
    p_debt.add_argument("paths", nargs="*", default=[])
    p_debt.add_argument("--repo", default=".")
    p_debt.add_argument("--json", action="store_true")
    p_debt.add_argument("--strict", action="store_true", help="Exit non-zero if any shortcut lacks an upgrade trigger")

    p_docs = sub.add_parser("check-docs", help="Verify Markdown links and inline code paths exist on disk")
    p_docs.add_argument("files", nargs="+")
    p_docs.add_argument("--repo", default=".")

    p_sk = sub.add_parser("skills", help="List or search local repository skills")
    p_sk.add_argument("keyword", nargs="?", default="")
    p_sk.add_argument("--repo", default=".")
    p_sk.add_argument("--read", action="store_true")

    p_ver = sub.add_parser("verify", help="Run concurrent verification lanes")
    p_ver.add_argument("files", nargs="*")
    p_ver.add_argument("--repo", default=".")
    p_ver.add_argument("--pytest", default="")
    p_ver.add_argument("--vitest", default="")
    p_ver.add_argument("--tsc", action="store_true")
    p_ver.add_argument("--strict-lines", action="store_true", help="Enforce max_new_file_lines strictly on touched files")
    p_ver.add_argument("--with-seams", action="store_true", help="Also run verify_seams_and_gates.py concurrently")
    p_ver.add_argument("--base", default="", help="Optional git diff range for --with-seams")
    p_ver.add_argument("--compact", action="store_true", help="Emit concise 1-line summary on pass or compact errors on fail")

    args = ap.parse_args(argv)
    repo = pathlib.Path(args.repo).resolve()
    cfg = load_devkit_config(repo)

    if args.cmd == "map":
        md = build_repo_map(repo, cfg)
        if args.write:
            out_path = repo / str(cfg.get("map_output", "docs/AI_MAP.md"))
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_text(md, "utf-8")
            print(f"Wrote {out_path} ({len(md)} chars)")
        else:
            print(md)
        return 0

    if args.cmd == "ctx":
        print(build_context_pack(repo, args.keywords, target_files=args.files, max_chars=args.max_chars))
        return 0

    if args.cmd == "design-bundle":
        print(
            build_design_bundle(
                repo,
                keywords=args.keywords,
                target_files=args.files,
                spec=args.spec,
                max_chars=args.max_chars,
                include_bodies=not args.no_bodies,
            )
        )
        return 0

    if args.cmd == "preflight":
        cli_args = ["--repo", str(repo)]
        if args.files:
            cli_args.extend(["--files", *args.files])
        if args.spec:
            cli_args.extend(["--spec", args.spec])
        if args.out:
            cli_args.extend(["--out", args.out])
        r = run_bundled_script("preflight", cli_args, cwd=repo)
        if r.stdout:
            sys.stdout.write(r.stdout)
        if r.stderr:
            sys.stderr.write(r.stderr)
        return r.returncode

    if args.cmd == "freeze":
        cli_args = ["--repo", str(repo), "--files", *args.files]
        if args.out:
            cli_args.extend(["--out", args.out])
        r = run_bundled_script("freeze", cli_args, cwd=repo)
        if r.stdout:
            sys.stdout.write(r.stdout)
        if r.stderr:
            sys.stderr.write(r.stderr)
        return r.returncode

    if args.cmd == "seam-check":
        cli_args = ["--repo", str(repo)]
        if args.files:
            cli_args.extend(["--files", *args.files])
        if args.base:
            cli_args.extend(["--base", args.base])
        if args.json:
            cli_args.append("--json")
        r = run_bundled_script("seams", cli_args, cwd=repo)
        if r.stdout:
            sys.stdout.write(r.stdout)
        if r.stderr:
            sys.stderr.write(r.stderr)
        return r.returncode

    if args.cmd == "review-pack":
        cli_args = ["--repo", str(repo), "--max-kb", str(args.max_kb), "--out", args.out]
        if args.spec:
            cli_args.extend(["--spec", args.spec])
        else:
            cli_args.extend(["--seam-script", str(_skill_script_path("seams"))])
            if args.base:
                cli_args.extend(["--base", args.base])
        r = run_bundled_script("review_pack", cli_args, cwd=repo)
        if r.stdout:
            sys.stdout.write(r.stdout)
        if r.stderr:
            sys.stderr.write(r.stderr)
        return r.returncode

    if args.cmd == "audit-pack":
        print(build_audit_pack(repo, targets=args.targets, max_chars=args.max_chars))
        return 0

    if args.cmd == "pack":
        print(pack_slices(repo, files=args.files, slices=args.slices, grep=args.grep, max_chars=args.max_chars))
        return 0

    if args.cmd == "trace":
        print(trace_symbol(repo, args.symbol, scopes=args.scope, callers_only=args.callers_only))
        return 0

    if args.cmd == "debt":
        ledger = scan_shortcut_debt(repo, paths=args.paths)
        if args.json:
            print(json.dumps(ledger, ensure_ascii=False, indent=2))
        else:
            print(
                f"=== SHORTCUT DEBT LEDGER ({ledger['count']} items, "
                f"{ledger['missing_trigger_count']} missing trigger) ==="
            )
            for it in ledger["items"]:
                warn = " [MISSING_TRIGGER]" if not it["has_trigger"] else ""
                print(f"- {it['path']}:{it['line']} [{it['tag']}]{warn}: {it['raw']}")
        return 1 if (args.strict and not ledger["ok"]) else 0

    if args.cmd == "check-docs":
        errs = check_doc_code_paths(repo, args.files)
        for e in errs:
            print(e)
        return 1 if errs else 0

    if args.cmd == "skills":
        skills = discover_local_skills(repo, cfg)
        kw = args.keyword.lower().strip()
        matched = [s for s in skills if not kw or kw in s["name"].lower() or kw in s["description"].lower()]
        for s in matched:
            print(f"- {s['name']} | {s['path']} | {s['description']}")
            if args.read:
                print((repo / s["path"]).read_text("utf-8", errors="ignore")[:4000])
                print("-" * 60)
        return 0

    if args.cmd == "verify":
        res = run_verify(
            repo,
            files=args.files,
            pytest_args=args.pytest,
            vitest_args=args.vitest,
            run_tsc=args.tsc or None,
            strict_lines=args.strict_lines,
            with_seams=args.with_seams,
            base_ref=args.base,
        )
        if args.compact:
            print(format_verify_compact(res))
        else:
            print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0 if res["ok"] else 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
