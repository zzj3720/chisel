#!/usr/bin/env python3
"""End-to-end integration tests for Chisel CLI, all 4 examples, stdio MCP server, strict validation, and external Pion workspace import."""
from __future__ import annotations

import json
import struct
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BIN = ROOT / "out" / "chisel"
PION = ROOT / "scripts" / "pion.sh"


def run_cli(args: list[str], stdin_data: str | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run([str(BIN), *args], input=stdin_data, capture_output=True, text=True, timeout=60)


def glb_json(path: Path) -> dict:
    data = path.read_bytes()
    assert data[:4] == b"glTF"
    jlen = struct.unpack("<I", data[12:16])[0]
    return json.loads(data[20 : 20 + jlen])


def main() -> int:
    assert BIN.exists(), f"Missing release binary {BIN}; build it first"
    with tempfile.TemporaryDirectory(prefix="chisel-e2e-") as td:
        tmp = Path(td)

        # 1. All 4 examples/*.chisel pass strict mode + critique + GLB/colliders/PNG export
        for name in ("flange", "vault_lock", "tactical_crate", "bracket"):
            glb = tmp / f"{name}.glb"
            col = tmp / f"{name}.colliders.json"
            png = tmp / f"{name}.png"
            r = run_cli([
                "eval", "--strict", "--critique",
                "--out", str(glb), "--colliders", str(col), "--render", str(png),
                str(ROOT / "examples" / f"{name}.chisel"),
            ])
            assert r.returncode == 0, f"example {name} failed: {r.stderr}"
            j = json.loads(r.stdout)
            assert j["ok"] is True and j["audit"]["ok"] is True, f"example {name} audit failed: {j}"
            assert glb.stat().st_size > 1000 and col.stat().st_size > 100 and png.stat().st_size > 1000
            assert glb_json(glb)["asset"]["extras"]["boolean_approximate"] is False
            print(f"[PASS] example/{name}.chisel: parts={len(j['parts'])}, audit_ok=True, glb={glb.stat().st_size}B")

        # 2. Strict mode rejects invalid solids WITHOUT writing output files
        for label, code in (
            ("self_intersect_extrude", "p = extrude([(0,0),(1,1),(1,0),(0,1)], 1)\n"),
            ("zero_scale", "p = box(1) | scale(0, 1, 1)\n"),
            ("disjoint_intersect", "p = box(1) | intersect(box(1, at=(5,0,0)))\n"),
        ):
            src = tmp / f"bad_{label}.chisel"
            out = tmp / f"bad_{label}.glb"
            src.write_text(code)
            r = run_cli(["eval", "--strict", "--critique", "--out", str(out), str(src)])
            assert r.returncode != 0, f"{label} unexpectedly passed: {r.stdout}"
            assert not out.exists(), f"{label} leaked output file"
            print(f"[PASS] strict rejection ({label}): rc={r.returncode}, no file written")

        # 3. Full stdio MCP server transaction, view-validation, undo-parity, and per-part approximate isolation
        bad_glb = tmp / "mcp_bad.glb"
        bad_png = tmp / "mcp_bad.png"
        q_glb = tmp / "mcp_q.glb"
        reqs = [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
            # Failed eval must NOT leak checkpoint("leak")
            {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "eval", "arguments": {"code": 'tmp = box(1)\ncheckpoint("leak")\nbad = torus(1, 1)', "strict": True}}},
            {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "tx", "arguments": {"op": "restore", "name": "leak"}}},
            # Invalid view:"sideways" must fail without mutating session or writing files
            {"jsonrpc": "2.0", "id": 5, "method": "tools/call", "params": {"name": "eval", "arguments": {"code": "badv = box(1)", "view": "sideways", "out": [str(bad_glb), str(bad_png)]}}},
            {"jsonrpc": "2.0", "id": 6, "method": "tools/call", "params": {"name": "inspect", "arguments": {}}},
            # DSL rollback + double undo parity (no double push!)
            {"jsonrpc": "2.0", "id": 7, "method": "tools/call", "params": {"name": "tx", "arguments": {"op": "checkpoint", "name": "empty"}}},
            {"jsonrpc": "2.0", "id": 8, "method": "tools/call", "params": {"name": "eval", "arguments": {"code": "p = box(1)"}}},
            {"jsonrpc": "2.0", "id": 9, "method": "tools/call", "params": {"name": "eval", "arguments": {"code": 'rollback("empty")'}}},
            {"jsonrpc": "2.0", "id": 10, "method": "tools/call", "params": {"name": "tx", "arguments": {"op": "undo"}}},
            {"jsonrpc": "2.0", "id": 11, "method": "tools/call", "params": {"name": "inspect", "arguments": {}}},
            {"jsonrpc": "2.0", "id": 12, "method": "tools/call", "params": {"name": "tx", "arguments": {"op": "undo"}}},
            {"jsonrpc": "2.0", "id": 13, "method": "tools/call", "params": {"name": "inspect", "arguments": {}}},
            # Per-part exact export & units("mm") scaling via MCP
            {"jsonrpc": "2.0", "id": 14, "method": "tools/call", "params": {"name": "eval", "arguments": {"code": 'units("mm")\nq = box(120, 80, 10)', "strict": True}}},
            {"jsonrpc": "2.0", "id": 15, "method": "tools/call", "params": {"name": "export", "arguments": {"path": str(q_glb), "part": "q"}}},
        ]
        r = run_cli(["mcp"], stdin_data="\n".join(json.dumps(x) for x in reqs) + "\n")
        assert r.returncode == 0, f"mcp failed: {r.stderr}"
        resps = {json.loads(ln)["id"]: json.loads(ln) for ln in r.stdout.strip().splitlines()}
        assert resps[1]["result"]["serverInfo"]["name"] == "chisel"
        assert len(resps[2]["result"]["tools"]) == 4
        assert resps[3]["result"]["isError"] is True
        assert resps[4]["result"]["isError"] is True
        assert resps[5]["result"]["isError"] is True
        assert not bad_glb.exists() and not bad_png.exists()
        assert len(json.loads(resps[6]["result"]["content"][0]["text"])["parts"]) == 0
        assert [x["name"] for x in json.loads(resps[11]["result"]["content"][0]["text"])["parts"]] == ["p"]
        assert len(json.loads(resps[13]["result"]["content"][0]["text"])["parts"]) == 0
        assert resps[15]["result"]["isError"] is False
        qj = glb_json(q_glb)
        assert qj["asset"]["extras"]["boolean_approximate"] is False
        pos_acc = qj["accessors"][qj["meshes"][0]["primitives"][0]["attributes"]["POSITION"]]
        assert abs((pos_acc["max"][0] - pos_acc["min"][0]) - 0.12) < 1e-5
        print("[PASS] stdio MCP e2e: init, 4 tools, checkpoint non-leak, view rejection, double-undo parity, units(mm) GLB")

        # 4. External Pion workspace consuming geom/inspect/export/preview via [workspace.dependencies]
        ext = tmp / "ext_consumer"
        (ext / "app" / "src").mkdir(parents=True)
        (ext / "pion.toml").write_text(
            f"""[workspace]
members = ["app"]

[workspace.dependencies]
geom = {{ path = "{ROOT / 'packages/geom'}" }}
inspect = {{ path = "{ROOT / 'packages/inspect'}" }}
export = {{ path = "{ROOT / 'packages/export'}" }}
preview = {{ path = "{ROOT / 'packages/preview'}" }}
"""
        )
        (ext / "app" / "pion.toml").write_text(
            """[package]
name = "ext_app"
version = "0.1.0"
edition = "2026"

[dependencies]
geom = { workspace = true }
inspect = { workspace = true }
export = { workspace = true }
preview = { workspace = true }
"""
        )
        (ext / "app" / "src" / "main.pion").write_text(
            """import "geom"
import "inspect"
import "export"
import "preview"

fn main(world : World) -> Unit {
  let m = geom::prim_box(3.0, 2.0, 1.0)
  let sc = geom::scene_new()
  sc.add_part(geom::part_new("block", m))
  let st = inspect::audit_scene(sc, 0.02)
  let glb = export::export_scene_glb(sc, true, 35.0, false)
  let png = preview::render_scene_png(sc, preview::ViewMode::Quad, 128, 128)
  debug_assert(st.ok && glb.length() > 200 && png.length() > 500, "consumer ok")
  io_println(world, "EXT_OK vol=" + st.parts[0].stats.signed_volume.to_string() + " glb=" + glb.length().to_string() + " png=" + png.length().to_string())
}
"""
        )
        r_ext = subprocess.run([str(PION), "run", "--package", "ext_app", str(ext)], capture_output=True, text=True, timeout=60)
        assert r_ext.returncode == 0 and "EXT_OK vol=6" in r_ext.stdout, f"external workspace import failed: {r_ext.stdout} {r_ext.stderr}"
        print(f"[PASS] external Pion workspace import (4 packages): {r_ext.stdout.strip()}")

    print("\nALL E2E INTEGRATION CHECKS PASSED!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
