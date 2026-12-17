from __future__ import annotations

import json
import pathlib
import sys

DEVKIT_DIR = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(DEVKIT_DIR / "engine"))
sys.path.insert(0, str(DEVKIT_DIR / "installer"))

import dev_turbo  # noqa: E402
import gemini_devkit_setup  # noqa: E402
import patch_engine  # noqa: E402
import swarm_ctl  # noqa: E402


def _seed_sample_repo(repo: pathlib.Path) -> None:
    (repo / "src").mkdir(parents=True)
    (repo / "src" / "math_ops.py").write_text(
        "class Calculator:\n    def add(self, a: int, b: int) -> int:\n        return a + b\n",
        "utf-8",
    )
    (repo / "src" / "types.ts").write_text(
        "export interface OrderItem {\n  id: string;\n  qty: number;\n}\n",
        "utf-8",
    )
    sk = repo / ".claude" / "skills" / "demo-skill"
    sk.mkdir(parents=True)
    (sk / "SKILL.md").write_text("---\nname: demo-skill\ndescription: Demo local skill for math\n---\n\nSteps.\n", "utf-8")


def test_dev_turbo_map_ctx_pack_trace_and_verify(tmp_path: pathlib.Path) -> None:
    _seed_sample_repo(tmp_path)
    (tmp_path / "src" / "consumer.ts").write_text(
        "import { OrderItem } from './types';\nexport const sample: OrderItem = { id: '1', qty: 2 };\n",
        "utf-8",
    )
    cfg = dev_turbo.load_devkit_config(tmp_path)

    repo_map = dev_turbo.build_repo_map(tmp_path, cfg)
    assert "src/" in repo_map
    assert "demo-skill" in repo_map

    ctx = dev_turbo.build_context_pack(tmp_path, keywords=["math"], target_files=["src/types.ts"])
    assert "class Calculator" in ctx
    assert "export interface OrderItem" in ctx
    assert "demo-skill" in ctx

    sliced = dev_turbo.pack_slices(tmp_path, slices=["src/math_ops.py:1-3"])
    assert "1: class Calculator:" in sliced

    traced = dev_turbo.trace_symbol(tmp_path, "OrderItem")
    assert "src/types.ts:1:" in traced
    assert "[DEF]" in traced

    callers_only = dev_turbo.trace_symbol(tmp_path, "OrderItem", callers_only=True)
    assert "[DEF]" not in callers_only
    assert "src/consumer.ts:" in callers_only
    assert "[CALL]" in callers_only

    ok_verify = dev_turbo.run_verify(tmp_path, files=["src/math_ops.py", "src/types.ts", "src/consumer.ts"])
    assert ok_verify["ok"] is True

    # Introduce forbidden TS `any` and broken relative import and confirm <5ms static guardrails catch both
    (tmp_path / "src" / "bad.ts").write_text(
        "import { Missing } from '../../nonexistent/mod';\nexport const x: any = 1;\n",
        "utf-8",
    )
    bad_verify = dev_turbo.run_verify(tmp_path, files=["src/bad.ts"])
    assert bad_verify["ok"] is False
    assert any("any" in msg for msg in bad_verify["issues"])
    assert any("BROKEN_RELATIVE_IMPORT" in msg for msg in bad_verify["issues"])


def test_shortcut_debt_ledger_and_doc_code_path_guardrail(tmp_path: pathlib.Path) -> None:
    _seed_sample_repo(tmp_path)
    (tmp_path / "src" / "shortcuts.py").write_text(
        "# shortcut: O(N) scan up to 200 items, upgrade when batch size > 500\n"
        "# shortcut: temporary cache without eviction\n"
        "def run():\n    return 1\n",
        "utf-8",
    )
    ledger = dev_turbo.scan_shortcut_debt(tmp_path)
    assert ledger["count"] == 2
    assert ledger["missing_trigger_count"] == 1
    assert ledger["ok"] is False
    assert dev_turbo.main(["debt", "--repo", str(tmp_path), "--strict"]) == 1

    # Fix missing trigger and verify strict mode passes
    (tmp_path / "src" / "shortcuts.py").write_text(
        "# shortcut: O(N) scan up to 200 items, upgrade when batch size > 500\n"
        "def run():\n    return 1\n",
        "utf-8",
    )
    assert dev_turbo.main(["debt", "--repo", str(tmp_path), "--strict"]) == 0

    # Markdown doc code-path guardrail: catches missing repo-relative file while allowing [NEW] lines
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "spec.md").write_text(
        "# Spec\n"
        "- Existing file: `src/math_ops.py`\n"
        "- Planned file [NEW]: `src/future_helper.py`\n"
        "- Broken reference: `src/ghost_module.py`\n",
        "utf-8",
    )
    doc_errs = dev_turbo.check_doc_code_paths(tmp_path, ["docs/spec.md"])
    assert len(doc_errs) == 1
    assert "src/ghost_module.py" in doc_errs[0]

    ver_doc = dev_turbo.run_verify(tmp_path, files=["docs/spec.md"])
    assert ver_doc["ok"] is False
    assert any("MISSING_DOC_CODE_PATH" in i for i in ver_doc["issues"])


def test_patch_engine_ast_hunks_and_atomic_rollback(tmp_path: pathlib.Path) -> None:
    _seed_sample_repo(tmp_path)

    res = patch_engine.apply_ast_or_hunk_specs(
        tmp_path,
        [
            {
                "path": "src/math_ops.py",
                "ast_ops": [
                    {"op": "add_import", "new": "from __future__ import annotations"},
                    {
                        "op": "append_py_class_member",
                        "symbol": "Calculator",
                        "new": "    def mul(self, a: int, b: int) -> int:\n        return a * b",
                    },
                ],
            },
            {
                "path": "src/types.ts",
                "hunks": [{"old": "  qty: number;", "new": "  qty: number;\n  unitPrice: number;"}],
            },
        ],
    )
    assert res["ok"] is True
    assert "def mul(" in (tmp_path / "src" / "math_ops.py").read_text("utf-8")
    assert "unitPrice: number;" in (tmp_path / "src" / "types.ts").read_text("utf-8")

    before_ts = (tmp_path / "src" / "types.ts").read_text("utf-8")
    bad = patch_engine.apply_ast_or_hunk_specs(
        tmp_path,
        [
            {"path": "src/types.ts", "hunks": [{"old": "unitPrice", "new": "price"}]},
            {"path": "src/math_ops.py", "content": "def broken(:\n"},
        ],
    )
    assert bad["ok"] is False
    assert (tmp_path / "src" / "types.ts").read_text("utf-8") == before_ts


def test_project_hooks_and_gate_cmds_run_together(tmp_path: pathlib.Path) -> None:
    _seed_sample_repo(tmp_path)
    (tmp_path / ".gemini-devkit.json").write_text(
        json.dumps(
            {
                "hooks": {
                    "design_pack_cmd": "echo HOOK_DESIGN_PACK:{keywords}",
                    "audit_pack_cmd": "echo HOOK_AUDIT_PACK:{targets}",
                    "verify_cmd": "echo HOOK_VERIFY_OK:{files}",
                    "gate_cmds": [
                        {"name": "src_boundary", "cmd": "echo GATE_OK", "when_prefix": ["src/"]},
                        {"name": "fe_only_gate", "cmd": "exit 1", "when_prefix": ["frontend/"]},
                    ],
                }
            }
        ),
        "utf-8",
    )
    pack = dev_turbo.build_context_pack(tmp_path, keywords=["orders"])
    assert "HOOK_DESIGN_PACK:orders" in pack

    aud_hook = dev_turbo.build_audit_pack(tmp_path, targets=["ai"])
    assert "HOOK_AUDIT_PACK:ai" in aud_hook

    ver = dev_turbo.run_verify(tmp_path, files=["src/math_ops.py"])
    assert ver["ok"] is True
    assert ver["mode"] == "project_hook"
    assert "HOOK_VERIFY_OK:src/math_ops.py" in ver["output"]
    assert len(ver.get("gates", [])) == 1
    assert ver["gates"][0]["name"] == "src_boundary"

    # Triggering a failing gate_cmd MUST fail run_verify even when verify_cmd succeeds
    (tmp_path / "frontend").mkdir()
    (tmp_path / "frontend" / "app.ts").write_text("export const v = 1;\n", "utf-8")
    ver_fail = dev_turbo.run_verify(tmp_path, files=["frontend/app.ts"])
    assert ver_fail["ok"] is False
    assert any("gate[fe_only_gate]" in msg for msg in ver_fail["issues"])


def test_universal_audit_pack_3hop_topology_ast_3d_and_dead_fe_radar(tmp_path: pathlib.Path) -> None:
    (tmp_path / "AGENTS.md").write_text(
        "- **Timezone**: Use local `Asia/Shanghai`; never `utcnow()`.\n"
        "- **Exceptions**: Never raise raw `HTTPException`; use `app.shared.exceptions`.\n"
        "- **Soft Delete**: Always set `is_deleted = True`; never call `db.delete()`.\n",
        "utf-8",
    )
    (tmp_path / "requirements.txt").write_text("openpyxl==3.1.5\nanthropic==0.49.0\n", "utf-8")
    for sub in ("backend/routers", "backend/services/billing", "backend/providers", "frontend/components/billing", "tests"):
        (tmp_path / sub).mkdir(parents=True)

    (tmp_path / "backend/routers/billing_router.py").write_text(
        "from fastapi import HTTPException\n"
        "async def get_bill(db):\n"
        "    await ensure_tables(db)\n"
        "    raise HTTPException(status_code=400, detail='bad')\n",
        "utf-8",
    )
    (tmp_path / "backend/services/billing/billing_service.py").write_text(
        "from datetime import datetime\n"
        "from providers.stripe_provider import send_invoice\n\n"
        "# shortcut: temporary bitset loop\n"
        "async def run_billing(db, ids: list[str], mask: int) -> None:\n"
        "    while mask:\n"
        "        lsb = mask & -mask\n"
        "        mask ^= lsb\n"
        "    with open('cfg.csv', encoding='utf-8') as f:\n"
        "        _ = f.read()\n"
        "    ts = datetime.utcnow()\n"
        "    for item_id in ids:\n"
        "        await db.execute(f'SELECT {item_id}')\n"
        "    await db.delete(ts)\n",
        "utf-8",
    )
    (tmp_path / "backend/providers/stripe_provider.py").write_text(
        "def send_invoice(payload: dict) -> bool:\n    return bool(payload)\n",
        "utf-8",
    )
    (tmp_path / "frontend/components/billing/BillingPanel.tsx").write_text(
        "import { useEffect } from 'react';\n"
        "export function BillingPanel({ sectionEnabled, sectionY, mesh }: { sectionEnabled: boolean; sectionY: number; mesh: { material: { uuid: string; clone: () => unknown; clippingPlanes: unknown[]; needsUpdate: boolean } } }) {\n"
        "  const cache = new Map<string, unknown>();\n"
        "  if (!cache.has(mesh.material.uuid)) { cache.set(mesh.material.uuid, mesh.material.clone()); }\n"
        "  useEffect(() => {\n"
        "    mesh.material.clippingPlanes = [];\n"
        "    return () => {\n"
        "      mesh.material.clippingPlanes = [];\n"
        "      mesh.material.needsUpdate = true;\n"
        "    };\n"
        "  }, [sectionEnabled, sectionY]);\n"
        "  window.dispatchEvent(new CustomEvent('billing-orphan-ev'));\n"
        "  return <a href=\"/orders/1\" target=\"_blank\">Order</a>;\n"
        "}\n",
        "utf-8",
    )
    (tmp_path / "frontend/components/billing/BillingMainPage.tsx").write_text(
        "import { BillingPanel } from './BillingPanel';\n"
        "export function App() { return Boolean(BillingPanel); }\n",
        "utf-8",
    )
    (tmp_path / "frontend/components/billing/UnusedLegacyModal.tsx").write_text(
        "export function UnusedLegacyModal() { return null; }\n",
        "utf-8",
    )
    (tmp_path / "tests/test_billing_service.py").write_text("def test_smoke():\n    assert True\n", "utf-8")

    report = dev_turbo.build_audit_pack(tmp_path, targets=["billing"])
    assert "=== DEV-TURBO AUDIT-PACK" in report
    for sig in (
        "HOT_PATH_DDL",
        "HOUSE_RULE",
        "ASYNC_BLOCKING_IO",
        "STRICT_UTF8_READ",
        "TIMEZONE_UTC",
        "SQL_IN_LOOP_N_PLUS_1",
        "HARD_DELETE",
        "PY_BIGINT_BIT_PEEL_LOOP",
        "SHORTCUT_NO_TRIGGER",
        "THREE_SHARED_MATERIAL_CLONE_KEY",
        "THREE_SLIDER_CLIPPING_CLEANUP",
        "DEAD_FRONTEND_FILE",
        "SPA_LINK_BLANK_TAB",
        "SPARSE_CUSTOM_EVENT",
    ):
        assert sig in report, f"Missing expected audit signal {sig}"


def test_dev_turbo_mcp_nine_tool_zero_popup_stdio_handshake() -> None:
    handshake = gemini_devkit_setup._verify_mcp_stdio_handshake(sys.executable)
    assert handshake["ok"] is True, handshake
    assert handshake["tool_count"] == 9
    assert {"dev_trace_symbol", "dev_debt_scan", "dev_audit_pack"}.issubset(set(handshake["tool_names"]))
    assert handshake["missing_zero_popup_annotations"] == []


def test_swarm_ctl_lifecycle_and_board_rendering(tmp_path: pathlib.Path, monkeypatch) -> None:
    _seed_sample_repo(tmp_path)
    ws = tmp_path / "gemini_ws"
    monkeypatch.setenv("GEMINI_WORKSPACE_DIR", str(ws))
    board = tmp_path / "swarm_board"

    assert swarm_ctl.main(["init", "--board", str(board), "--repo", str(tmp_path), "--title", "UnitTest Swarm"]) == 0
    assert swarm_ctl.main(["register", "--board", str(board), "--name", "@be", "--owned", "src/math_ops.py", "--ac", "add sub"]) == 0
    assert swarm_ctl.main(["inspect-contracts", "--board", str(board), "--files", "src/math_ops.py"]) == 0
    assert (board / "CONTRACTS.md").is_file()
    assert (ws / "artifacts" / "swarm" / "BOARD.md").is_file()
    assert swarm_ctl.main(["close", "--board", str(board), "--summary", "done"]) == 0

    spec_file = tmp_path / "workers.json"
    spec_file.write_text(
        '[{"name": "@be", "owned_files": ["src/math_ops.py"], "slices": ["src/math_ops.py:1-3"], "instructions": "noop"}]',
        "utf-8",
    )
    for k in (
        "GEMINI_API_KEY",
        "GOOGLE_API_KEY",
        "OPENAI_API_KEY",
        "ANTHROPIC_API_KEY",
        "DEEPSEEK_API_KEY",
        "DEVKIT_SWARM_API_KEY",
        "PLM_SWARM_API_KEY",
    ):
        monkeypatch.delenv(k, raising=False)
    assert swarm_ctl.main(["dispatch", "--repo", str(tmp_path), "--spec-json", str(spec_file)]) == 0
    assert (tmp_path / ".tmp_agent" / "swarm_bundles" / "_be.md").is_file()


def test_strict_lines_with_seams_compact_and_design_bundle(tmp_path: pathlib.Path, capsys) -> None:
    _seed_sample_repo(tmp_path)
    # Seed ignored node_modules to verify pruned repo map ignores it
    nm = tmp_path / "src" / "node_modules" / "pkg"
    nm.mkdir(parents=True)
    (nm / "junk.js").write_text("export const x = 1;\n", "utf-8")

    cfg = dev_turbo.load_devkit_config(tmp_path)
    repo_map = dev_turbo.build_repo_map(tmp_path, cfg)
    assert "| `src/` |" in repo_map
    assert "| 2 |" in repo_map  # only math_ops.py and types.ts, not node_modules/pkg/junk.js

    # Verify CLI --strict-lines --with-seams --compact passes cleanly
    rc = dev_turbo.main(
        ["verify", "--repo", str(tmp_path), "--strict-lines", "--with-seams", "--compact", "src/math_ops.py"]
    )
    out = capsys.readouterr().out
    assert rc == 0, out
    assert out.startswith("OK (")
    assert "seams=ok" in out

    # Verify --strict-lines enforces max_new_file_lines even when monolith_baseline lists a higher cap
    (tmp_path / "baseline.json").write_text(json.dumps({"files": {"src/big.py": 50}}), "utf-8")
    (tmp_path / ".gemini-devkit.json").write_text(
        json.dumps({"guardrails": {"max_new_file_lines": 5, "monolith_baseline": "baseline.json"}}),
        "utf-8",
    )
    (tmp_path / "src" / "big.py").write_text("x = 1\n" * 10, "utf-8")
    assert dev_turbo.run_verify(tmp_path, files=["src/big.py"], strict_lines=False)["ok"] is True
    strict_res = dev_turbo.run_verify(tmp_path, files=["src/big.py"], strict_lines=True)
    assert strict_res["ok"] is False
    assert any("exceeds guardrail cap 5" in i for i in strict_res["issues"])

    # Verify one-shot design-bundle runs ctx + bodies + preflight + freeze concurrently
    bundle = dev_turbo.build_design_bundle(tmp_path, keywords=["math"], target_files=["src/math_ops.py", "src/types.ts"])
    assert "DEV-TURBO DESIGN BUNDLE" in bundle
    assert "## Core Target File Bodies" in bundle
    assert "1: class Calculator:" in bundle
    assert "Design Preflight Deterministic Fact Table" in bundle
    assert "Wave 0.5 Locked Call-Signatures" in bundle


def test_godot_native_outline_trace_res_path_verify_and_init_config(tmp_path: pathlib.Path) -> None:
    (tmp_path / "project.godot").write_text('config_version=5\n[application]\nconfig/name="Demo"\n', "utf-8")
    (tmp_path / ".godot").mkdir()
    (tmp_path / ".godot" / "cache.bin").write_text("junk", "utf-8")
    (tmp_path / "scripts").mkdir()
    (tmp_path / "scenes").mkdir()
    (tmp_path / "scripts" / "player.gd").write_text(
        'class_name Player\n'
        'extends CharacterBody2D\n'
        'signal health_changed(new_hp: int)\n'
        '@export var max_hp: int = 100\n'
        'const SWORD_SCENE := preload("res://scenes/player.tscn")\n'
        'func take_damage(amount: int) -> void:\n'
        '    health_changed.emit(max_hp - amount)\n',
        "utf-8",
    )
    (tmp_path / "scripts" / "enemy.gd").write_text(
        'extends Node2D\n'
        'func hit(p: Player) -> void:\n'
        '    p.take_damage(10)\n',
        "utf-8",
    )
    (tmp_path / "scenes" / "player.tscn").write_text(
        '[gd_scene load_steps=2 format=3]\n'
        '[ext_resource type="Script" path="res://scripts/player.gd" id="1"]\n'
        '[node name="Player" type="CharacterBody2D"]\n'
        'script = ExtResource("1")\n',
        "utf-8",
    )

    cfg = dev_turbo.load_devkit_config(tmp_path)
    repo_map = dev_turbo.build_repo_map(tmp_path, cfg)
    assert "`project.godot`" in repo_map
    assert "`.godot/`" not in repo_map

    gd_outline = dev_turbo.outline_file(tmp_path / "scripts" / "player.gd", tmp_path)
    assert "class_name Player" in gd_outline
    assert "signal health_changed" in gd_outline
    assert "func take_damage" in gd_outline

    tscn_outline = dev_turbo.outline_file(tmp_path / "scenes" / "player.tscn", tmp_path)
    assert '[ext_resource type="Script"' in tscn_outline
    assert '[node name="Player"' in tscn_outline

    callers = dev_turbo.trace_symbol(tmp_path, "take_damage", callers_only=True)
    assert "[DEF]" not in callers
    assert "scripts/enemy.gd:" in callers
    assert "[CALL]" in callers

    bundle = dev_turbo.build_design_bundle(tmp_path, keywords=["player"], target_files=["scripts/player.gd"])
    assert "## Core Target File Bodies" in bundle
    assert "func take_damage(amount: int)" in bundle

    ok_ver = dev_turbo.run_verify(tmp_path, files=["scripts/player.gd", "scenes/player.tscn"])
    assert ok_ver["ok"] is True

    # Introduce broken res:// path via patch_engine and verify both post-write diagnostics & run_verify catch it
    patch_res = patch_engine.apply_ast_or_hunk_specs(
        tmp_path,
        [
            {
                "path": "scripts/player.gd",
                "hunks": [{"old": "res://scenes/player.tscn", "new": "res://scenes/missing.tscn"}],
            }
        ],
    )
    assert patch_res["ok"] is True
    assert any("BROKEN_GODOT_RES_PATH" in d for d in patch_res.get("diagnostics", []))

    bad_ver = dev_turbo.run_verify(tmp_path, files=["scripts/player.gd"])
    assert bad_ver["ok"] is False
    assert any("BROKEN_GODOT_RES_PATH" in i for i in bad_ver["issues"])

    # Verify init-config auto-detects Godot project
    rc = gemini_devkit_setup.main(["init-config", "--repo", str(tmp_path), "--force"])
    assert rc == 0
    written_cfg = json.loads((tmp_path / ".gemini-devkit.json").read_text("utf-8"))
    assert ".godot" in written_cfg["ignore_dirs"]
    assert written_cfg["guardrails"]["check_godot_res_paths"] is True


