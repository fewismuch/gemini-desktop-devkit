#!/usr/bin/env python3
"""
patch_engine.py — Zero-line-number atomic multi-file patcher & AST symbol editor.

Supports 3 edit modes per file specification:
  1) Full write: {"path": "rel/path.py", "content": "..."}
  2) Anchor / literal hunks:
     {"path": "...", "hunks": [
       {"start_anchor": "...", "end_anchor": "...", "new": "..."},
       {"insert_after": "...", "new": "..."},
       {"old": "...", "new": "...", "replace_all": false}
     ]}
  3) Symbol-level AST ops:
     {"path": "...", "ast_ops": [
       {"op": "replace_py_symbol", "symbol": "Class.method" | "func_name", "new": "..."},
       {"op": "append_py_class_member", "symbol": "ClassName", "new": "..."},
       {"op": "replace_ts_symbol", "symbol": "exportName", "new": "..."},
       {"op": "add_import", "new": "import ..."}
     ]}

All edits are staged in memory first (atomic pre-validation), syntax-checked for `.py`
files, and only written to disk when every edit passes (unless dry_run=True).
"""
from __future__ import annotations

import ast
import pathlib
import re
from typing import Any


def _safe_resolve(repo: pathlib.Path, rel_path: str) -> pathlib.Path:
    cleaned = rel_path.strip().lstrip("/")
    if not cleaned or ".." in pathlib.PurePosixPath(cleaned).parts:
        raise ValueError(f"Unsafe relative path: {rel_path!r}")
    target = (repo / cleaned).resolve()
    repo_res = repo.resolve()
    if target != repo_res and repo_res not in target.parents:
        raise ValueError(f"Path escapes repository root: {rel_path!r}")
    return target


def _apply_hunk(text: str, hunk: dict[str, Any]) -> str:
    if "old" in hunk:
        old = str(hunk["old"])
        new = str(hunk.get("new", ""))
        if not old:
            raise ValueError("Hunk 'old' must be non-empty")
        count = text.count(old)
        if count == 0:
            raise ValueError(f"Target literal not found: {old[:80]!r}")
        if count > 1 and not hunk.get("replace_all", False):
            raise ValueError(
                f"Target literal matched {count} times (set replace_all=true or add context): {old[:80]!r}"
            )
        return text.replace(old, new) if hunk.get("replace_all") else text.replace(old, new, 1)

    if "insert_after" in hunk:
        anchor = str(hunk["insert_after"])
        new = str(hunk.get("new", ""))
        idx = text.find(anchor)
        if idx == -1:
            raise ValueError(f"insert_after anchor not found: {anchor[:80]!r}")
        if text.count(anchor) > 1:
            raise ValueError(f"insert_after anchor is ambiguous: {anchor[:80]!r}")
        pos = idx + len(anchor)
        sep = "" if (not new or anchor.endswith("\n") or new.startswith("\n")) else "\n"
        return text[:pos] + sep + new + text[pos:]

    if "start_anchor" in hunk and "end_anchor" in hunk:
        sa = str(hunk["start_anchor"])
        ea = str(hunk["end_anchor"])
        new = str(hunk.get("new", ""))
        s_idx = text.find(sa)
        if s_idx == -1:
            raise ValueError(f"start_anchor not found: {sa[:80]!r}")
        e_idx = text.find(ea, s_idx + len(sa))
        if e_idx == -1:
            raise ValueError(f"end_anchor not found after start_anchor: {ea[:80]!r}")
        end_pos = e_idx + len(ea)
        return text[:s_idx] + new + text[end_pos:]

    raise ValueError(f"Unsupported hunk keys: {sorted(hunk.keys())}")


def _find_py_node(tree: ast.Module, symbol: str) -> ast.AST | None:
    parts = [p for p in symbol.split(".") if p]
    if not parts:
        return None
    if len(parts) == 1:
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and node.name == parts[0]:
                return node
        return None
    cls_name, member_name = parts[0], parts[1]
    for node in tree.body:
        if isinstance(node, ast.ClassDef) and node.name == cls_name:
            for item in node.body:
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)) and item.name == member_name:
                    return item
    return None


def _node_start_line(node: ast.AST) -> int:
    decos = getattr(node, "decorator_list", None) or []
    if decos:
        return min(getattr(d, "lineno", node.lineno) for d in decos)  # type: ignore[attr-defined]
    return int(getattr(node, "lineno", 1))


def _find_ts_block(text: str, symbol: str) -> tuple[int, int] | None:
    pat = re.compile(
        rf"^(?:export\s+)?(?:default\s+)?(?:async\s+)?(?:function|class|interface|type|const|let)\s+{re.escape(symbol)}\b",
        re.MULTILINE,
    )
    m = pat.search(text)
    if not m:
        return None
    start = m.start()
    brace_pos = text.find("{", m.end())
    semi_pos = text.find(";", m.end())
    if brace_pos == -1 or (semi_pos != -1 and semi_pos < brace_pos):
        end = semi_pos + 1 if semi_pos != -1 else text.find("\n", m.end())
        return (start, len(text) if end == -1 else end)
    depth = 0
    in_str: str | None = None
    escaped = False
    for idx in range(brace_pos, len(text)):
        ch = text[idx]
        if in_str:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == in_str:
                in_str = None
            continue
        if ch in ("'", '"', "`"):
            in_str = ch
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                end = idx + 1
                if end < len(text) and text[end] == ";":
                    end += 1
                return (start, end)
    return None


def _apply_ast_op(text: str, op_spec: dict[str, Any], suffix: str) -> str:
    op = str(op_spec.get("op", "")).strip()
    new_code = str(op_spec.get("new", ""))

    if op == "add_import":
        imp_line = new_code.strip()
        if not imp_line:
            raise ValueError("add_import requires non-empty 'new'")
        if imp_line in text:
            return text
        lines = text.splitlines(keepends=True)
        insert_at = 0
        for i, ln in enumerate(lines):
            stripped = ln.strip()
            if stripped.startswith(("import ", "from ")):
                insert_at = i + 1
            elif insert_at == 0 and stripped.startswith(("#", '"""', "'''")):
                insert_at = i + 1
        lines.insert(insert_at, imp_line + "\n")
        return "".join(lines)

    if op in ("replace_py_symbol", "append_py_class_member"):
        if suffix != ".py":
            raise ValueError(f"{op} is only valid on .py files")
        symbol = str(op_spec.get("symbol", "")).strip()
        tree = ast.parse(text)
        node = _find_py_node(tree, symbol)
        if node is None:
            raise ValueError(f"Python symbol not found: {symbol!r}")
        lines = text.splitlines(keepends=True)
        start_ln = _node_start_line(node)
        end_ln = int(getattr(node, "end_lineno", start_ln))
        if op == "replace_py_symbol":
            replacement = new_code if new_code.endswith("\n") else new_code + "\n"
            return "".join(lines[: start_ln - 1]) + replacement + "".join(lines[end_ln:])
        if not isinstance(node, ast.ClassDef):
            raise ValueError(f"append_py_class_member target is not a class: {symbol!r}")
        snippet = new_code if new_code.endswith("\n") else new_code + "\n"
        if not snippet.startswith("\n"):
            snippet = "\n" + snippet
        return "".join(lines[:end_ln]) + snippet + "".join(lines[end_ln:])

    if op == "replace_ts_symbol":
        symbol = str(op_spec.get("symbol", "")).strip()
        span = _find_ts_block(text, symbol)
        if span is None:
            raise ValueError(f"TS/JS symbol not found: {symbol!r}")
        return text[: span[0]] + new_code + text[span[1] :]

    raise ValueError(f"Unsupported ast_op: {op!r}")


def apply_ast_or_hunk_specs(
    repo: pathlib.Path,
    edits: list[dict[str, Any]],
    *,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Atomically validate and apply a batch of file edits inside `repo`."""
    staged: list[tuple[pathlib.Path, str, str, int, int]] = []
    errors: list[dict[str, str]] = []

    for idx, spec in enumerate(edits):
        rel = str(spec.get("path", "")).strip()
        try:
            target = _safe_resolve(repo, rel)
            existed = target.is_file()
            before = target.read_text("utf-8") if existed else ""
            after = before

            if "content" in spec:
                after = str(spec["content"])
            else:
                if not existed:
                    raise FileNotFoundError(f"Cannot patch missing file without 'content': {rel}")
                for op_spec in spec.get("ast_ops") or []:
                    after = _apply_ast_op(after, op_spec, target.suffix.lower())
                for hunk in spec.get("hunks") or []:
                    after = _apply_hunk(after, hunk)

            if target.suffix.lower() == ".py":
                ast.parse(after, filename=rel)

            old_lines = len(before.splitlines())
            new_lines = len(after.splitlines())
            staged.append((target, rel, after, old_lines, new_lines))
        except Exception as exc:
            errors.append({"index": str(idx), "path": rel, "error": str(exc)})

    if errors:
        return {"ok": False, "dry_run": dry_run, "files": [], "errors": errors}

    summary: list[dict[str, Any]] = []
    diagnostics: list[str] = []
    has_godot_proj = (repo / "project.godot").is_file()
    res_pat = re.compile(r'["\'](res://[^"\'\s]+)["\']')
    for target, rel, after, old_lines, new_lines in staged:
        if not dry_run:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(after, "utf-8")
        if rel.endswith((".gd", ".tscn", ".tres")) and (has_godot_proj or rel.endswith(".gd")):
            for idx, ln in enumerate(after.splitlines(), 1):
                if ln.strip().startswith(("#", "//")):
                    continue
                for m in res_pat.finditer(ln):
                    raw = m.group(1).strip()
                    if any(ch in raw for ch in ("%", "{", "}", "$", "*", "..")):
                        continue
                    rel_res = raw.removeprefix("res://").lstrip("/")
                    if rel_res and not rel_res.endswith("/") and not (repo / rel_res).exists():
                        diagnostics.append(f"{rel}:{idx}: BROKEN_GODOT_RES_PATH `{raw}` does not exist on disk")
        elif rel.endswith((".ts", ".tsx")):
            for idx, ln in enumerate(after.splitlines(), 1):
                if re.search(r"(:\s*any\b|\bas\s+any\b)", ln):
                    diagnostics.append(f"{rel}:{idx}: forbidden TypeScript 'any'")
        summary.append(
            {
                "path": rel,
                "old_lines": old_lines,
                "new_lines": new_lines,
                "delta": new_lines - old_lines,
            }
        )

    out: dict[str, Any] = {"ok": True, "dry_run": dry_run, "files": summary, "errors": []}
    if diagnostics:
        out["diagnostics"] = diagnostics[:20]
    return out
