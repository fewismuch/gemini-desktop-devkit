"""
audit_engine.py — Universal <300ms Static Audit & 3-Hop Topology Radar for Gemini Desktop DevKit.

Works across any Python / TypeScript / JS / Monorepo repository without hardcoded domain paths:
  1. Optional `hooks.audit_pack_cmd` delegation via `.gemini-devkit.json`.
  2. Extracts house rules dynamically from `AGENTS.md` / `CLAUDE.md` + real dependency manifests.
  3. Discovers 3-hop topology closure:
     Upstream Entry (`routers`/`routes`/`controllers`/`handlers`/`api`)
     <- Core (`services`/`models`/`domain`/`core`/`engine`)
     -> Downstream Sinks (`providers`/`adapters`/`tools`/`clients` + +1 hop internal imports)
     + Frontend (`pages`/`components`/`views`/`ui`) + Existing Automated Tests.
  4. Runs zero-token Python AST anti-pattern radar (`ASYNC_BLOCKING_IO`, `SQL_IN_LOOP_N_PLUS_1`,
     `HOT_PATH_DDL`, `STRICT_UTF8_READ`, `PY_BIGINT_BIT_PEEL_LOOP`, `SHORTCUT_NO_TRIGGER`,
     plus `AGENTS.md`-driven timezone/exception/soft-delete checks).
  5. Runs single-pass ripgrep (with `/opt/homebrew/bin/rg` & pure-Python fallback) Frontend dead-file,
     3D WebGL material/shader trap (`THREE_SHARED_MATERIAL_CLONE_KEY`, `THREE_SLIDER_CLIPPING_CLEANUP`),
     shortcut trigger, and UX trap radar.
"""
from __future__ import annotations

import ast
import json
import os
import pathlib
import re
import shlex
import shutil
import subprocess
import time
from typing import Any

ENTRY_DIR_TOKENS = frozenset({"routers", "router", "routes", "controllers", "handlers", "api", "endpoints", "cmd"})
SINK_DIR_TOKENS = frozenset({"providers", "adapters", "tools", "clients", "integrations", "gateways", "repositories"})
FE_DIR_TOKENS = frozenset({"frontend", "web", "client", "ui", "components", "pages", "views", "app"})
SKIP_DEAD_STEMS = frozenset({
    "main",
    "App",
    "index",
    "vite-env.d",
    "vite.config",
    "vitest.config",
    "tailwind.config",
    "next.config",
    "playwright.config",
    "setupTests",
})

BLOCKING_CALL_NAMES = frozenset({
    "open",
    "ZipFile",
    "load_workbook",
    "Document",
    "PdfReader",
})
BLOCKING_ATTR_CALLS = frozenset({
    "zipfile.ZipFile",
    "pdfplumber.open",
    "subprocess.run",
    "subprocess.check_output",
    "time.sleep",
    "os.makedirs",
})
DB_EXEC_METHODS = frozenset({"execute", "scalar", "scalars", "get", "stream", "fetch", "fetchrow", "fetchall"})
AST_INTEREST_TOKENS = (
    "HTTPException",
    "create_all",
    "ensure_tables",
    "utcnow",
    "UTC",
    "timezone.utc",
    ".delete(",
    "encoding=",
    "open(",
    "ZipFile",
    "load_workbook",
    "Document(",
    "PdfReader",
    "pdfplumber",
    "subprocess.",
    "time.sleep",
    "makedirs(",
    "for ",
    "while ",
)
SHORTCUT_COMMENT_RE = re.compile(r"(?:#|//|/\*+)\s*(shortcut|ponytail)\s*:\s*(.+?)(?:\*/)?$", re.IGNORECASE)
TRIGGER_HINT_RE = re.compile(
    r"(?:,|;|—|--|\bwhen\b|\bif\b|\bonce\b|\bafter\b|\bexceeds?\b|\bupgrade\b|\breplace\b|\bremove\b|当|超过|达到|待|一旦|若)",
    re.IGNORECASE,
)


def _find_rg_bin() -> str | None:
    found = shutil.which("rg")
    if found:
        return found
    for cand in ("/opt/homebrew/bin/rg", "/usr/local/bin/rg"):
        if os.path.isfile(cand) and os.access(cand, os.X_OK):
            return cand
    return None


def _scan_shortcut_triggers(rel: str, txt: str) -> list[dict[str, Any]]:
    low = txt.lower()
    if "shortcut" not in low and "ponytail" not in low:
        return []
    out: list[dict[str, Any]] = []
    for idx, ln in enumerate(txt.splitlines(), 1):
        m = SHORTCUT_COMMENT_RE.search(ln)
        if not m:
            continue
        payload = m.group(2).strip()
        if not TRIGGER_HINT_RE.search(payload):
            out.append({
                "kind": "SHORTCUT_NO_TRIGGER",
                "loc": f"{rel}:L{idx}",
                "detail": f"`{m.group(1)}:` comment lacks explicit upgrade trigger (`reason, when to upgrade`): `{payload[:90]}`",
            })
    return out


def _is_lsb_peel_binop(node: ast.AST) -> bool:
    """Match `<var> & -<var>` or `<var> & (~<var> + 1)` bit-peeling idiom."""
    if not isinstance(node, ast.BinOp) or not isinstance(node.op, ast.BitAnd):
        return False
    if isinstance(node.left, ast.Name) and isinstance(node.right, ast.UnaryOp) and isinstance(node.right.op, ast.USub):
        if isinstance(node.right.operand, ast.Name) and node.right.operand.id == node.left.id:
            return True
    return False


def _is_test_rel(rel: str, name: str) -> bool:
    norm = f"/{rel}"
    return (
        "/tests/" in norm
        or "/test/" in norm
        or "/__tests__/" in norm
        or ".test." in name
        or ".spec." in name
        or name.startswith("test_")
        or name.endswith("_test.py")
    )


def _extract_house_rules(repo: pathlib.Path) -> tuple[str, dict[str, bool]]:
    flags = {
        "forbid_utc": False,
        "forbid_raw_http_exc": False,
        "require_soft_delete": False,
    }
    digest_lines: list[str] = []
    for doc_name in ("AGENTS.md", "CLAUDE.md"):
        fp = repo / doc_name
        if not fp.is_file():
            continue
        raw = fp.read_text("utf-8", errors="replace")
        low = raw.lower()
        if "asia/shanghai" in low or "utcnow" in low:
            flags["forbid_utc"] = True
        if "httpexception" in low and ("app.shared.exceptions" in low or "禁止" in raw or "never" in low):
            flags["forbid_raw_http_exc"] = True
        if "is_deleted" in low and ("db.delete" in low or "soft delete" in low or "逻辑删除" in raw):
            flags["require_soft_delete"] = True

        for ln in raw.splitlines():
            s = ln.strip()
            if not s:
                continue
            if (s.startswith(("- **", "| 逻辑删除", "| 业务异常", "| 业务时区", "| Alembic", "| 文件体积")) or (
                s.startswith("- ") and any(k in s.lower() for k in ("never", "must", "always", "禁止", "一律", "必须", "<= 1000", "≤1000"))
            )):
                digest_lines.append(f"  {s[:180]}")
                if len(digest_lines) >= 8:
                    break
        if digest_lines:
            break

    if not digest_lines:
        digest_lines = [
            "  - Follow repository conventions; avoid blocking sync I/O inside `async def` functions.",
            "  - Batch database queries outside loops (prevent N+1); keep schema DDL inside migrations.",
            "  - Keep new source files `<= 1000` lines and eliminate zero-import dead modules.",
        ]
    return "\n".join(digest_lines), flags


def _snapshot_deps(repo: pathlib.Path, kws: list[str]) -> str:
    probe = tuple(
        set(kws)
        | {
            "openpyxl",
            "xlrd",
            "calamine",
            "pdf",
            "docx",
            "pptx",
            "pillow",
            "anthropic",
            "openai",
            "mcp",
            "fastapi",
            "sqlalchemy",
            "httpx",
            "ortools",
        }
    )
    out: list[str] = []
    for rel_req in ("requirements.txt", "backend/requirements.txt"):
        fp = repo / rel_req
        if fp.is_file():
            hits = [
                ln.split("#")[0].strip()
                for ln in fp.read_text("utf-8", errors="replace").splitlines()
                if ln.strip() and not ln.strip().startswith("#") and any(t in ln.lower() for t in probe)
            ]
            if hits:
                out.append(f"  - `{rel_req}`: {', '.join(hits[:16])}")
    for rel_pkg in ("package.json", "frontend/package.json"):
        fp = repo / rel_pkg
        if fp.is_file():
            try:
                data = json.loads(fp.read_text("utf-8"))
                deps = {**data.get("dependencies", {}), **data.get("devDependencies", {})}
                hits = [
                    f"{k}@{v}"
                    for k, v in sorted(deps.items())
                    if any(
                        t in k.lower()
                        for t in (*kws, "react", "three", "markdown", "xlsx", "lucide", "mermaid", "vitest", "playwright")
                    )
                ]
                if hits:
                    out.append(f"  - `{rel_pkg}`: {', '.join(hits[:14])}")
            except (OSError, json.JSONDecodeError):
                pass
    for rel_other in ("pyproject.toml", "go.mod", "Cargo.toml"):
        if (repo / rel_other).is_file() and not out:
            out.append(f"  - Manifest present: `{rel_other}`")
    return "\n".join(out) if out else "  - Dependencies: (no matching manifest entries)"


def _classify_bucket(rel: str, suffix: str) -> str:
    parts = [p.lower() for p in pathlib.PurePosixPath(rel).parts[:-1]]
    if suffix in {".tsx", ".jsx", ".vue", ".svelte"} or any(p in FE_DIR_TOKENS for p in parts if p != "app"):
        if suffix in {".ts", ".tsx", ".js", ".jsx", ".vue", ".svelte"}:
            return "frontend"
    if any(p in ENTRY_DIR_TOKENS or p.endswith("_routers") for p in parts):
        return "entry_routers"
    if any(p in SINK_DIR_TOKENS or p.endswith(("_providers", "_tools", "_adapters", "_skills", "_audit")) for p in parts):
        return "downstream_sinks"
    return "core_services_models"


CODE_AUDIT_EXTS = frozenset({".py", ".ts", ".tsx", ".js", ".jsx"})
EXTRA_AUDIT_SKIP_DIRS = frozenset({
    "offline-packages",
    "outputs",
    "alembic",
    "migrations",
    "htmlcov",
    "site-packages",
    "reference_files",
})


def list_audit_code_files(repo: pathlib.Path, cfg: dict[str, Any], limit: int = 40000) -> list[pathlib.Path]:
    ignored = set(cfg.get("ignore_dirs") or ()) | EXTRA_AUDIT_SKIP_DIRS
    rg_bin = _find_rg_bin()
    if rg_bin:
        cmd = [rg_bin, "--files", "--glob", "*.{py,ts,tsx,js,jsx}", "--glob", "!*.min.js"]
        for ig in sorted(ignored):
            cmd.extend(["--glob", f"!{ig}/**"])
        r = subprocess.run(cmd, check=False, cwd=str(repo), capture_output=True, text=True, timeout=15)
        if r.returncode in (0, 1) and r.stdout:
            out = [repo / ln.strip() for ln in r.stdout.splitlines() if ln.strip()]
            if out:
                return out[:limit]

    results: list[pathlib.Path] = []
    for root, dirs, files in os.walk(repo):
        dirs[:] = sorted(d for d in dirs if d not in ignored and not d.startswith(".git"))
        for fname in sorted(files):
            if not fname.endswith(".min.js") and pathlib.Path(fname).suffix.lower() in CODE_AUDIT_EXTS:
                results.append(pathlib.Path(root) / fname)
                if len(results) >= limit:
                    return results
    return results


def _discover_universal_topology(
    repo: pathlib.Path,
    all_repo_files: list[pathlib.Path],
    targets: list[str],
) -> dict[str, list[pathlib.Path]]:
    buckets: dict[str, list[pathlib.Path]] = {
        "entry_routers": [],
        "core_services_models": [],
        "downstream_sinks": [],
        "frontend": [],
        "tests": [],
    }
    seen: set[pathlib.Path] = set()
    code_exts = {".py", ".ts", ".tsx", ".js", ".jsx"}

    def _add(fp: pathlib.Path, forced_bucket: str = "") -> None:
        rp = fp.resolve()
        if rp in seen or rp.suffix.lower() not in code_exts:
            return
        seen.add(rp)
        rel = str(rp.relative_to(repo))
        if _is_test_rel(rel, rp.name):
            buckets["tests"].append(rp)
        else:
            buckets[forced_bucket or _classify_bucket(rel, rp.suffix.lower())].append(rp)

    raw_tokens = [t.strip().strip("/") for t in targets if t.strip()]
    kws: list[str] = []

    for tok in raw_tokens:
        cand = repo / tok
        if cand.is_file():
            _add(cand)
            if cand.stem.lower() not in ("index", "main", "app"):
                kws.append(cand.stem.lower())
        elif cand.is_dir():
            rel_prefix = str(cand.relative_to(repo)).rstrip("/")
            for f in all_repo_files:
                f_rel = str(f.relative_to(repo))
                if f_rel == rel_prefix or f_rel.startswith(rel_prefix + "/"):
                    _add(f)
            if cand.name.lower() not in ("src", "app", "backend", "frontend"):
                kws.append(cand.name.lower().replace("-", "_"))
        else:
            kws.append(tok.lower().replace("-", "_"))

    if not raw_tokens:
        for f in all_repo_files[:300]:
            _add(f)
        return buckets

    for kw in dict.fromkeys(kws):
        kw_dash = kw.replace("_", "-")
        kw_compact = kw.replace("_", "")
        for f in all_repo_files:
            if f.suffix.lower() not in code_exts:
                continue
            rel = str(f.relative_to(repo))
            parts_low = [p.lower() for p in pathlib.PurePosixPath(rel).parts]
            stem_compact = f.stem.lower().replace("-", "").replace("_", "")
            dir_hit = any(
                p in (kw, kw_dash) or p.startswith((f"{kw}_", f"{kw_dash}-"))
                for p in parts_low[:-1]
            )
            file_hit = (
                stem_compact == kw_compact
                or (len(kw_compact) >= 3 and stem_compact.startswith(kw_compact))
                or (len(kw_compact) == 2 and stem_compact.startswith(kw_compact) and f.stem[:2].isupper())
                or (
                    _is_test_rel(rel, f.name)
                    and (
                        f"_{kw}_" in f.name.lower()
                        or f"-{kw_dash}-" in f.name.lower()
                        or f.stem.lower().startswith((f"test_{kw}", kw))
                    )
                )
            )
            if not (dir_hit or file_hit):
                continue
            if "ai_tools" in parts_low and "ai_tools" not in raw_tokens:
                if not any(k in f.name for k in ("file_tools", "registry", "routing", "attachment", "excel", "skill")):
                    continue
            _add(f)

    # +1 Hop downstream local Python imports from core files
    imp_re = re.compile(r"^\s*from\s+([A-Za-z0-9_.]+)\s+import\b", re.M)
    py_roots = [repo, repo / "backend", repo / "src"]
    for py_fp in buckets["core_services_models"][:35]:
        if py_fp.suffix != ".py":
            continue
        src = py_fp.read_text("utf-8", errors="replace")
        for m in imp_re.finditer(src):
            mod_rel = m.group(1).replace(".", "/") + ".py"
            for r_base in py_roots:
                cand_py = r_base / mod_rel
                if cand_py.is_file():
                    _add(cand_py, forced_bucket="downstream_sinks")
                    break

    return buckets


def _call_qualname(node: ast.Call) -> str:
    fn = node.func
    if isinstance(fn, ast.Name):
        return fn.id
    if isinstance(fn, ast.Attribute):
        if isinstance(fn.value, ast.Name):
            return f"{fn.value.id}.{fn.attr}"
        return fn.attr
    return ""


def scan_python_source(rel: str, src: str, flags: dict[str, bool] | None = None) -> list[dict[str, Any]]:
    if rel.endswith("/__init__.py"):
        return []
    findings: list[dict[str, Any]] = _scan_shortcut_triggers(rel, src)
    if not any(tok in src for tok in AST_INTEREST_TOKENS):
        return findings

    rule_flags = flags or {}
    lines = src.splitlines()
    try:
        tree = ast.parse(src)
    except SyntaxError as exc:
        findings.append({"kind": "SYNTAX_ERROR", "loc": f"{rel}:L{exc.lineno}", "detail": exc.msg})
        return findings

    for node in ast.walk(tree):
        if isinstance(node, ast.While):
            has_lsb_peel = any(_is_lsb_peel_binop(sub) for sub in ast.walk(node))
            if has_lsb_peel:
                lno = getattr(node, "lineno", 1)
                findings.append({
                    "kind": "PY_BIGINT_BIT_PEEL_LOOP",
                    "loc": f"{rel}:L{lno}",
                    "detail": "`while` loop peels LSB via `x & -x`; risks O(W^2) Python bigint allocation when bit-width > 1,000 (prefer 64-bit word chunking)",
                })
            continue
        if not isinstance(node, ast.Call):
            continue
        qn = _call_qualname(node)
        lno = getattr(node, "lineno", 1)
        line_txt = lines[lno - 1].strip() if 1 <= lno <= len(lines) else ""
        if rule_flags.get("forbid_raw_http_exc") and qn in ("HTTPException", "fastapi.HTTPException") and "noqa" not in line_txt:
            findings.append({
                "kind": "HOUSE_RULE",
                "loc": f"{rel}:L{lno}",
                "detail": "Raw `HTTPException` raised; repository house rules require domain exception classes",
            })
        if (qn.endswith((".create_all", ".ensure_tables")) or qn in ("create_all", "ensure_tables")) and not any(
            seg in rel for seg in ("alembic/", "migrations/")
        ):
            findings.append({
                "kind": "HOT_PATH_DDL",
                "loc": f"{rel}:L{lno}",
                "detail": f"`{qn}()` in runtime code; table DDL should stay in migrations",
            })
        if rule_flags.get("forbid_utc"):
            if qn in ("datetime.utcnow", "utcnow"):
                findings.append({
                    "kind": "TIMEZONE_UTC",
                    "loc": f"{rel}:L{lno}",
                    "detail": "`utcnow()` used; repository house rules require local timezone helper",
                })
            elif qn in ("datetime.now", "now") and node.args and ast.unparse(node.args[0]) in ("UTC", "timezone.utc", "datetime.UTC"):
                findings.append({
                    "kind": "TIMEZONE_UTC",
                    "loc": f"{rel}:L{lno}",
                    "detail": f"`datetime.now({ast.unparse(node.args[0])})` used; verify local wall-clock timezone rule",
                })
        if rule_flags.get("require_soft_delete") and qn in ("db.delete", "session.delete"):
            findings.append({
                "kind": "HARD_DELETE",
                "loc": f"{rel}:L{lno}",
                "detail": f"Physical `{qn}()` call; verify soft-delete (`is_deleted = True`) rule",
            })
        if qn == "open":
            kw_map = {k.arg: ast.unparse(k.value).strip("'\"") for k in node.keywords if k.arg}
            mode = ast.unparse(node.args[1]).strip("'\"") if len(node.args) >= 2 else kw_map.get("mode", "r")
            if "r" in mode and "b" not in mode and kw_map.get("encoding", "").lower() == "utf-8" and "errors" not in kw_map:
                findings.append({
                    "kind": "STRICT_UTF8_READ",
                    "loc": f"{rel}:L{lno}",
                    "detail": "`open(..., encoding='utf-8')` without `errors=` or fallback decoding",
                })

    def _walk_fn(fn_node: ast.FunctionDef | ast.AsyncFunctionDef, is_async: bool) -> None:
        def _visit(stmt: ast.AST, in_loop: bool, in_offload: bool) -> None:
            if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)) and stmt is not fn_node:
                _walk_fn(stmt, isinstance(stmt, ast.AsyncFunctionDef))
                return
            next_loop = in_loop or isinstance(stmt, (ast.For, ast.AsyncFor, ast.While, ast.ListComp, ast.SetComp))
            next_offload = in_offload
            if isinstance(stmt, ast.Call):
                qn = _call_qualname(stmt)
                lno = getattr(stmt, "lineno", 1)
                if qn in ("asyncio.to_thread", "to_thread", "loop.run_in_executor", "run_in_executor"):
                    next_offload = True
                elif is_async and not in_offload and (
                    qn in BLOCKING_ATTR_CALLS or qn in BLOCKING_CALL_NAMES or qn.endswith((".read_bytes", ".write_bytes"))
                ):
                    findings.append({
                        "kind": "ASYNC_BLOCKING_IO",
                        "loc": f"{rel}:L{lno} (`{fn_node.name}`)",
                        "detail": f"Sync `{qn}()` inside `async def` without `asyncio.to_thread`",
                    })
            if isinstance(stmt, ast.Await) and in_loop and isinstance(stmt.value, ast.Call):
                call = stmt.value
                qn = _call_qualname(call)
                lno = getattr(stmt, "lineno", 1)
                parts = qn.split(".")
                is_db_exec = len(parts) == 2 and parts[0] in ("db", "session", "_db", "conn") and parts[1] in DB_EXEC_METHODS
                passes_db_arg = any(
                    isinstance(a, ast.Name) and a.id in ("db", "session", "conn") for a in call.args[:2]
                ) or any(k.arg in ("db", "session", "conn") for k in call.keywords)
                if is_db_exec or passes_db_arg:
                    findings.append({
                        "kind": "SQL_IN_LOOP_N_PLUS_1",
                        "loc": f"{rel}:L{lno} (`{fn_node.name}`)",
                        "detail": f"`await {qn}(...)` inside loop; batch queries outside loop",
                    })
            for child in ast.iter_child_nodes(stmt):
                _visit(child, next_loop, next_offload)

        for body_stmt in fn_node.body:
            _visit(body_stmt, False, False)

    for top in tree.body:
        if isinstance(top, (ast.FunctionDef, ast.AsyncFunctionDef)):
            _walk_fn(top, isinstance(top, ast.AsyncFunctionDef))
        elif isinstance(top, ast.ClassDef):
            for member in top.body:
                if isinstance(member, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    _walk_fn(member, isinstance(member, ast.AsyncFunctionDef))

    return findings


def _collect_ts_imports_and_events(
    repo: pathlib.Path,
    all_repo_files: list[pathlib.Path],
    ignore_dirs: set[str],
) -> tuple[set[str], dict[str, int]]:
    imported_stems: set[str] = set()
    event_listeners: dict[str, int] = {}
    rg_bin = _find_rg_bin()
    if rg_bin:
        cmd = [
            rg_bin,
            "--no-filename",
            "-o",
            "--glob",
            "*.{ts,tsx,js,jsx}",
            r"(?:from\s+['\"][^'\"]+['\"]|import\(\s*['\"][^'\"]+['\"]\s*\)|addEventListener\(\s*['\"][^'\"]+['\"])",
        ]
        for ig in ignore_dirs:
            cmd.extend(["--glob", f"!{ig}/**"])
        cmd.append(str(repo))
        r = subprocess.run(cmd, check=False, capture_output=True, text=True, timeout=15)
        for ln in r.stdout.splitlines():
            if ln.startswith("addEventListener"):
                m_ev = re.search(r"['\"]([^'\"]+)['\"]", ln)
                if m_ev:
                    ev = m_ev.group(1)
                    event_listeners[ev] = event_listeners.get(ev, 0) + 1
            else:
                m_imp = re.search(r"['\"]([^'\"]+)['\"]", ln)
                if m_imp:
                    target = m_imp.group(1).split("?")[0].rstrip("/")
                    stem = pathlib.PurePosixPath(target).name
                    for ext in (".tsx", ".ts", ".jsx", ".js"):
                        stem = stem.removesuffix(ext)
                    imported_stems.add(stem)
        return imported_stems, event_listeners

    for fp in all_repo_files:
        if fp.suffix.lower() not in {".ts", ".tsx", ".js", ".jsx"}:
            continue
        txt = fp.read_text("utf-8", errors="replace")
        for m in re.finditer(r"(?:from|import\()\s*['\"]([^'\"]+)['\"]", txt):
            stem = pathlib.PurePosixPath(m.group(1).split("?")[0].rstrip("/")).name
            for ext in (".tsx", ".ts", ".jsx", ".js"):
                stem = stem.removesuffix(ext)
            imported_stems.add(stem)
        for m in re.finditer(r"addEventListener\(\s*['\"]([^'\"]+)['\"]", txt):
            ev = m.group(1)
            event_listeners[ev] = event_listeners.get(ev, 0) + 1
    return imported_stems, event_listeners


THREE_MAT_CLONE_UUID_RE = re.compile(
    r"\.(?:get|set|has)\(\s*[A-Za-z0-9_$.]*material[A-Za-z0-9_$.]*\.uuid\s*[,)]"
)
THREE_EFFECT_CLIPPING_CLEANUP_RE = re.compile(
    r"useEffect\(\s*\(\)\s*=>\s*\{[\s\S]{0,1800}?return\s*\(\)\s*=>\s*\{[\s\S]{0,650}?\.clippingPlanes\s*=\s*(?:\[\]|null)[\s\S]{0,250}?\.needsUpdate\s*=\s*true[\s\S]{0,350}?\}\s*;\s*\}\s*,\s*\[([^\]]+)\]\s*\)",
)


def _scan_frontend(
    repo: pathlib.Path,
    fe_files: list[pathlib.Path],
    all_repo_files: list[pathlib.Path],
    ignore_dirs: set[str],
    text_cache: dict[pathlib.Path, tuple[str, str, int]],
) -> list[dict[str, Any]]:
    if not fe_files:
        return []
    imported_stems, event_listeners = _collect_ts_imports_and_events(repo, all_repo_files, ignore_dirs)
    findings: list[dict[str, Any]] = []

    for fp in fe_files:
        if _is_test_rel(str(fp.relative_to(repo)), fp.name) or fp.name.endswith(".d.ts"):
            continue
        rel, txt, _ = text_cache[fp]
        findings.extend(_scan_shortcut_triggers(rel, txt))
        stem = fp.stem
        if (
            stem not in SKIP_DEAD_STEMS
            and stem not in imported_stems
            and not (stem == "index" and fp.parent.name in imported_stems)
        ):
            findings.append({
                "kind": "DEAD_FRONTEND_FILE",
                "loc": rel,
                "detail": f"`{fp.name}` has 0 imports across the repository (candidate for deletion)",
            })
        for m in re.finditer(r"<a\s[\s\S]{0,220}?target=['\"]_blank['\"]", txt):
            if "navigate(" not in txt:
                lno = txt[: m.start()].count("\n") + 1
                findings.append({
                    "kind": "SPA_LINK_BLANK_TAB",
                    "loc": f"{rel}:L{lno}",
                    "detail": "`<a target=\"_blank\">` without internal `/...` SPA router guard",
                })
        for m in re.finditer(r"new\s+CustomEvent(?:<[^>]+>)?\(\s*['\"]([^'\"]+)['\"]", txt):
            ev = m.group(1)
            cnt = event_listeners.get(ev, 0)
            if cnt <= 1:
                lno = txt[: m.start()].count("\n") + 1
                findings.append({
                    "kind": "SPARSE_CUSTOM_EVENT",
                    "loc": f"{rel}:L{lno}",
                    "detail": f"Dispatches `CustomEvent('{ev}')` with only {cnt} listener(s) repo-wide",
                })
        if ".clone(" in txt:
            for m_mat in THREE_MAT_CLONE_UUID_RE.finditer(txt):
                lno = txt[: m_mat.start()].count("\n") + 1
                findings.append({
                    "kind": "THREE_SHARED_MATERIAL_CLONE_KEY",
                    "loc": f"{rel}:L{lno}",
                    "detail": "Cloned Three.js material cached by `material.uuid` alone; shared GLTF materials across parts will bleed highlight/opacity (scope key by part/mesh)",
                })
        if "clippingPlanes" in txt and "needsUpdate" in txt:
            for m_clip in THREE_EFFECT_CLIPPING_CLEANUP_RE.finditer(txt):
                deps_raw = m_clip.group(1)
                dep_items = [d.strip() for d in deps_raw.split(",") if d.strip()]
                if len(dep_items) >= 2:
                    lno = txt[: m_clip.start()].count("\n") + 1
                    findings.append({
                        "kind": "THREE_SLIDER_CLIPPING_CLEANUP",
                        "loc": f"{rel}:L{lno}",
                        "detail": f"`useEffect` cleanup clears `clippingPlanes` + `needsUpdate = true` on deps `[{deps_raw.strip()}]`; triggers 2x shader recompile per slider tick",
                    })
    return findings


def build_universal_audit_pack(
    repo: pathlib.Path,
    cfg: dict[str, Any],
    all_repo_files: list[pathlib.Path] | None,
    targets: list[str],
    *,
    max_chars: int = 28000,
) -> str:
    hook_cmd = str((cfg.get("hooks") or {}).get("audit_pack_cmd") or "").strip()
    if hook_cmd:
        targets_str = " ".join(shlex.quote(t) for t in targets if t.strip())
        rendered = hook_cmd.format(repo=shlex.quote(str(repo)), targets=targets_str).strip()
        try:
            r = subprocess.run(rendered, shell=True, check=False, cwd=str(repo), capture_output=True, text=True, timeout=30)
            if r.returncode == 0 and r.stdout.strip():
                out_txt = r.stdout.strip()
                if len(out_txt) > max_chars:
                    return out_txt[:max_chars] + f"\n\n... [TRUNCATED at {max_chars}/{len(out_txt)} chars]"
                return out_txt
        except (OSError, subprocess.SubprocessError):
            pass

    t0 = time.monotonic()
    code_files = all_repo_files if all_repo_files is not None else list_audit_code_files(repo, cfg)
    house_rules, rule_flags = _extract_house_rules(repo)
    topo = _discover_universal_topology(repo, code_files, targets)
    all_code = topo["entry_routers"] + topo["core_services_models"] + topo["downstream_sinks"] + topo["frontend"]

    text_cache: dict[pathlib.Path, tuple[str, str, int]] = {}
    for fp in (*all_code, *topo["tests"][:40]):
        rel = str(fp.relative_to(repo))
        txt = fp.read_text("utf-8", errors="replace")
        lc = txt.count("\n") + (1 if txt and not txt.endswith("\n") else 0)
        text_cache[fp] = (rel, txt, lc)

    sections: list[str] = [
        "[0] REPO HOUSE RULES & KEY DEPENDENCIES:\n"
        + house_rules
        + "\n"
        + _snapshot_deps(repo, [t.lower() for t in targets])
    ]

    max_lines_cap = int((cfg.get("guardrails") or {}).get("max_new_file_lines", 1000))
    topo_lines = ["[1] 3-HOP TOPOLOGY CLOSURE (Entry -> Core -> Sink + Frontend + Tests):"]
    monoliths: list[tuple[int, str]] = []
    for label, key in (
        ("Upstream Entry (`routers`/`routes`/`controllers`/`api`)", "entry_routers"),
        ("Core Services & Domain Models", "core_services_models"),
        ("Downstream Sinks (`providers`/`tools`/`adapters`)", "downstream_sinks"),
        ("Frontend Pages / Components / Services", "frontend"),
        ("Existing Automated Tests", "tests"),
    ):
        items = topo[key]
        sample: list[str] = []
        for fp in items:
            if fp in text_cache:
                rel, _, lc = text_cache[fp]
            else:
                rel, lc = str(fp.relative_to(repo)), 0
            if key != "tests" and lc > max_lines_cap:
                monoliths.append((lc, rel))
            if len(sample) < 12:
                sample.append(f"`{rel}` ({lc}L)" if lc else f"`{rel}`")
        extra = f" ... (+{len(items) - 12} more)" if len(items) > 12 else ""
        topo_lines.append(
            f"  * {label} [{len(items)} files]: "
            + (", ".join(sample) + extra if sample else "(none matched)")
        )
    if monoliths:
        monoliths.sort(reverse=True)
        topo_lines.append(
            f"  ! OVER-{max_lines_cap}L MONOLITHS: "
            + ", ".join(f"`{r}` ({c}L)" for c, r in monoliths[:12])
        )
    sections.append("\n".join(topo_lines))

    py_files = [
        f for f in (topo["entry_routers"] + topo["core_services_models"] + topo["downstream_sinks"])
        if f.suffix == ".py"
    ]
    py_findings: list[dict[str, Any]] = []
    for pf in py_files:
        rel, src, _ = text_cache[pf]
        py_findings.extend(scan_python_source(rel, src, rule_flags))

    priority_order = (
        "HOT_PATH_DDL",
        "SQL_IN_LOOP_N_PLUS_1",
        "ASYNC_BLOCKING_IO",
        "PY_BIGINT_BIT_PEEL_LOOP",
        "HOUSE_RULE",
        "HARD_DELETE",
        "TIMEZONE_UTC",
        "STRICT_UTF8_READ",
        "SHORTCUT_NO_TRIGGER",
        "SYNTAX_ERROR",
    )
    be_lines = [f"[2] BACKEND AST ANTI-PATTERN RADAR ({len(py_findings)} signals across {len(py_files)} `.py` files):"]
    if py_findings:
        by_kind: dict[str, list[dict[str, Any]]] = {}
        for item in py_findings:
            by_kind.setdefault(item["kind"], []).append(item)
        ordered = [k for k in priority_order if k in by_kind] + [k for k in by_kind if k not in priority_order]
        for kind in ordered:
            grp = by_kind[kind]
            be_lines.append(f"  ### {kind} ({len(grp)})")
            for g in grp[:16]:
                be_lines.append(f"    - {g['loc']}: {g['detail']}")
            if len(grp) > 16:
                be_lines.append(f"    - ... (+{len(grp) - 16} more `{kind}` signals)")
    else:
        be_lines.append("  (0 static AST anti-patterns flagged)")
    sections.append("\n".join(be_lines))

    ignore_set = set(cfg.get("ignore_dirs") or ())
    fe_findings = _scan_frontend(repo, topo["frontend"], code_files, ignore_set, text_cache)
    fe_lines = [f"[3] FRONTEND DEAD-EXPORT, 3D WEBGL & UX TRAP RADAR ({len(fe_findings)} signals across {len(topo['frontend'])} files):"]
    if fe_findings:
        for f_item in fe_findings[:30]:
            fe_lines.append(f"  - [{f_item['kind']}] {f_item['loc']}: {f_item['detail']}")
    else:
        fe_lines.append("  (0 dead files, 3D WebGL traps, or UX traps flagged)")
    sections.append("\n".join(fe_lines))

    total_loc = sum(text_cache[f][2] for f in all_code)
    if total_loc >= 5000:
        sections.append(
            f"[4] DUAL-TRACK AUDIT REMINDER (Scope = {total_loc:,} LOC across {len(all_code)} files >= 5,000L):\n"
            "  - Track A (Backend/Protocol/Scale): Verify Entry auth/DDL -> Core transactions/N+1/threads/64-bit word chunking -> Sink API limits & manifest floor versions.\n"
            "  - Track B (Frontend/UX/3D/Routing): Verify all sibling event handlers (`pointermove` vs `pointerup`), 3D shader/material caching, narrow-viewport flex, and SPA link/event wiring."
        )

    elapsed_ms = round((time.monotonic() - t0) * 1000, 1)
    hdr = f"=== DEV-TURBO AUDIT-PACK (targets={targets}, {len(all_code)} code files, {total_loc:,} LOC, {elapsed_ms} ms) ===\n\n"
    full = hdr + "\n\n".join(sections) + "\n"
    if len(full) > max_chars:
        return full[:max_chars] + f"\n\n... [TRUNCATED at {max_chars}/{len(full)} chars]"
    return full
