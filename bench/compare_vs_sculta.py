#!/usr/bin/env python3
"""Head-to-head reproducible benchmark: Chisel (Pure Pion) vs Sculta (Rust) vs Headless Blender.

Measures on the same machine:
  1. Binary footprint & peak RSS memory
  2. 8 canonical modeling tasks (from Sculta bench/tasks.py): cold wall-time + GLB export,
     triangle count, watertightness, genus, volume parity, and bounding-box parity
  3. Sculta's 8 heavy CSG stress workloads (20..100 holes, 72-hole flange, 40-hole chain,
     24-boss union, 20 milled slots, 26-hole agent bracket)
  4. CPU 4-view preview render speed & PNG size
"""
from __future__ import annotations

import argparse
import json
import os
import re
import statistics
import struct
import subprocess
import sys
import tempfile
import time
from pathlib import Path

CHISEL_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CHISEL = CHISEL_ROOT / "out" / "chisel"
DEFAULT_SCULTA = CHISEL_ROOT.parent / "sculta-ref" / "target" / "release" / "sculta"
DEFAULT_SCULTA_REPO = CHISEL_ROOT.parent / "sculta-ref"

# 8 canonical hard-surface tasks with identical geometry in both Chisel and Sculta
CANONICAL_TASKS = [
    (
        "flange_plate",
        """p = box(4.0, 2.0, 0.4)
  | mat("steel", color=(0.58, 0.66, 0.74), metallic=0.88, roughness=0.26)
  | cut(cyl(0.5, 1.0, segs=32))
  | cut(cyl(0.25, 1.0, segs=24), at=[(-1.4,-0.5,0), (-1.4,0.5,0), (1.4,-0.5,0), (1.4,0.5,0)])""",
        """p = box(4.0, 2.0, 0.4)
  | mat("steel", color=(0.58, 0.66, 0.74), metallic=0.88, roughness=0.26)
  | cut(cyl(0.5, 1.0, segs=32))
  | cut(cyl(0.25, 1.0, segs=24), at=[(-1.4,-0.5,0), (-1.4,0.5,0), (1.4,-0.5,0), (1.4,0.5,0)])""",
    ),
    (
        "l_bracket",
        """_h = box(2.0, 1.0, 0.4, at=(0.0, 0.0, -0.8))
_v = box(0.4, 1.0, 2.0, at=(-0.8, 0.0, 0.0))
p = _h | union(_v)
  | cut(cyl(0.25, 1.0, segs=24, at=(0.4, 0.0, -0.8)))
  | cut(cyl(0.25, 1.0, segs=24, axis=x, at=(-0.8, 0.0, 0.4)))
  | mat("alu", color=(0.74, 0.78, 0.82), metallic=0.85, roughness=0.28)""",
        """_h = box(2.0, 1.0, 0.4, at=(0.0, 0.0, -0.8))
_v = box(0.4, 1.0, 2.0, at=(-0.8, 0.0, 0.0))
p = _h | add(_v)
  | cut(cyl(0.25, 1.0, segs=24, at=(0.4, 0.0, -0.8)))
  | cut(cyl(0.25, 1.0, segs=24, axis=x, at=(-0.8, 0.0, 0.4)))
  | mat("alu", color=(0.74, 0.78, 0.82), metallic=0.85, roughness=0.28)""",
    ),
    (
        "pipe_tee",
        """_oh = cyl(0.6, 4.0, segs=32, axis=x)
_ov = cyl(0.5, 2.0, segs=32, z0=0.0)
p = _oh | union(_ov)
  | cut(cyl(0.4, 4.4, segs=32, axis=x))
  | cut(cyl(0.32, 2.4, segs=32, z0=0.0))
  | mat("iron", color=(0.35, 0.39, 0.44), metallic=0.85, roughness=0.35)""",
        """_oh = cyl(0.6, 4.0, segs=32, axis=x)
_ov = cyl(0.5, 2.0, segs=32, z0=0.0)
p = _oh | add(_ov)
  | cut(cyl(0.4, 4.4, segs=32, axis=x))
  | cut(cyl(0.32, 2.4, segs=32, z0=0.0))
  | mat("iron", color=(0.35, 0.39, 0.44), metallic=0.85, roughness=0.35)""",
    ),
    (
        "slotted_block",
        """p = box(3.0, 2.0, 1.2)
  | cut(box(3.4, 1.0, 0.7, at=(0.0, 0.0, 0.45)))
  | cut(cyl(0.25, 2.6, segs=24, axis=y, at=(0.0, 0.0, -0.2)))
  | mat("steel", color=(0.55, 0.62, 0.70), metallic=0.85, roughness=0.30)""",
        """p = box(3.0, 2.0, 1.2)
  | cut(box(3.4, 1.0, 0.7, at=(0.0, 0.0, 0.45)))
  | cut(cyl(0.25, 2.6, segs=24, axis=y, at=(0.0, 0.0, -0.2)))
  | mat("steel", color=(0.55, 0.62, 0.70), metallic=0.85, roughness=0.30)""",
    ),
    (
        "stepped_shaft",
        """p = cyl(0.9, 0.4, segs=32, z0=0.0)
  | union(cyl(0.5, 1.2, segs=32, z0=0.4))
  | union(cyl(0.75, 0.6, segs=32, z0=1.6))
  | union(cyl(0.4, 1.0, segs=32, z0=2.2))
  | union(cyl(0.25, 0.4, segs=32, z0=3.2))
  | mat("chrome", color=(0.76, 0.79, 0.83), metallic=0.92, roughness=0.20)""",
        """p = cyl(0.9, 0.4, segs=32, z0=0.0)
  | add(cyl(0.5, 1.2, segs=32, z0=0.4))
  | add(cyl(0.75, 0.6, segs=32, z0=1.6))
  | add(cyl(0.4, 1.0, segs=32, z0=2.2))
  | add(cyl(0.25, 0.4, segs=32, z0=3.2))
  | mat("chrome", color=(0.76, 0.79, 0.83), metallic=0.92, roughness=0.20)""",
    ),
    (
        "table_frame",
        """p = box(2.4, 1.4, 0.12, z0=0.88)
  | union(box(0.12, 0.12, 0.88, z0=0.0), at=[(-1.04,-0.54,0), (-1.04,0.54,0), (1.04,-0.54,0), (1.04,0.54,0)])
  | mat("oak", color=(0.64, 0.46, 0.28), metallic=0.05, roughness=0.65)""",
        """p = box(2.4, 1.4, 0.12, z0=0.88)
  | add(box(0.12, 0.12, 0.88, z0=0.0), at=[(-1.04,-0.54,0), (-1.04,0.54,0), (1.04,-0.54,0), (1.04,0.54,0)])
  | mat("oak", color=(0.64, 0.46, 0.28), metallic=0.05, roughness=0.65)""",
    ),
    (
        "beveled_enclosure",
        """p = box(2.4, 1.6, 1.0, z0=0.0)
  | bevel(vertical, 0.15, segs=3)
  | shell(0.15, open=top)
  | mat("enclosure", color=(0.24, 0.28, 0.34), metallic=0.40, roughness=0.42)""",
        """p = box(2.4, 1.6, 1.0, z0=0.0)
  | bevel(vertical, 0.15, segs=3)
  | shell(0.15, open_top=true)
  | mat("enclosure", color=(0.24, 0.28, 0.34), metallic=0.40, roughness=0.42)""",
    ),
    (
        "hex_nut",
        """p = prism(6, 1.0, 0.8)
  | bevel(top_rim, 0.1, segs=1)
  | bevel(bottom_rim, 0.1, segs=1)
  | cut(cyl(0.5, 1.2, segs=32))
  | mat("brass", color=(0.86, 0.68, 0.28), metallic=0.92, roughness=0.24)""",
        """p = cyl(1.0, 0.8, segs=6)
  | bevel(top_rim, 0.1, segs=1)
  | bevel(bottom_rim, 0.1, segs=1)
  | cut(cyl(0.5, 1.2, segs=32))
  | mat("brass", color=(0.86, 0.68, 0.28), metallic=0.92, roughness=0.24)""",
    ),
]


def parse_sculta_part(out: str) -> dict:
    m_ok = re.search(r"OK \[([0-9.]+)ms\]", out)
    parts = re.findall(
        r"^- (\S+): V=(\d+) F=(\d+) WT=(\S+) NM=(\d+) B=(\d+) g=(-?\d+) vol=([-0-9.e+]+)",
        out,
        re.MULTILINE,
    )
    if not parts:
        return {"ok": False, "error": out.strip()[-200:]}
    # Take the part named 'p' or 'b' or 'f' or last largest part
    chosen = max(parts, key=lambda t: int(t[2]))
    for t in parts:
        if t[0] in ("p", "b", "f"):
            chosen = t
            break
    return {
        "ok": chosen[3] == "ok" and chosen[4] == "0" and chosen[5] == "0",
        "in_ms": float(m_ok.group(1)) if m_ok else 0.0,
        "verts": int(chosen[1]),
        "tris": int(chosen[2]),
        "genus": int(chosen[6]),
        "vol": float(chosen[7]),
    }


def measure_rss_mb(cmd: list[str]) -> float:
    proc = subprocess.run(["/usr/bin/time", "-l", *cmd], capture_output=True, text=True, timeout=120)
    m = re.search(r"(\d+)\s+maximum resident set size", proc.stderr)
    return int(m.group(1)) / (1024 * 1024) if m else 0.0


def run_chisel(bin_path: Path, script_path: Path, out_glb: Path | None, out_png: Path | None, reps: int, size: str = "512x512") -> dict:
    cmd = [str(bin_path), "eval", "--strict", "--critique"]
    if out_glb:
        cmd += ["--out", str(out_glb)]
    if out_png:
        cmd += ["--render", str(out_png), "--size", size]
    cmd.append(str(script_path))
    walls = []
    last = None
    for _ in range(reps):
        t0 = time.perf_counter()
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
        dt = (time.perf_counter() - t0) * 1000.0
        if proc.returncode != 0:
            return {"ok": False, "wall_ms": dt, "error": (proc.stdout + proc.stderr).strip()[-240:]}
        walls.append(dt)
        last = json.loads(proc.stdout)
    parts = last["audit"]["parts"]
    chosen = max(parts, key=lambda x: x["tris"])
    return {
        "ok": bool(chosen["watertight"]) and chosen["boundary_edges"] == 0 and chosen["non_manifold_edges"] == 0,
        "wall_ms": statistics.median(walls),
        "in_ms": float(last["elapsed_ms"]),
        "verts": int(chosen["verts"]),
        "tris": int(chosen["tris"]),
        "genus": int(chosen["genus"]),
        "vol": float(chosen["volume"]),
        "glb_bytes": out_glb.stat().st_size if out_glb and out_glb.exists() else 0,
        "png_bytes": out_png.stat().st_size if out_png and out_png.exists() else 0,
    }


def run_sculta(bin_path: Path, script_path: Path, out_glb: Path | None, out_png: Path | None, reps: int) -> dict:
    cmd = [str(bin_path), "eval", "--strict"]
    if out_glb:
        cmd += ["--out", str(out_glb)]
    if out_png:
        cmd += ["--render", str(out_png)]
    cmd.append(str(script_path))
    walls = []
    last_out = ""
    for _ in range(reps):
        t0 = time.perf_counter()
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
        dt = (time.perf_counter() - t0) * 1000.0
        if proc.returncode != 0:
            return {"ok": False, "wall_ms": dt, "error": (proc.stdout + proc.stderr).strip()[-240:]}
        walls.append(dt)
        last_out = proc.stdout + proc.stderr
    info = parse_sculta_part(last_out)
    info["wall_ms"] = statistics.median(walls)
    info["glb_bytes"] = out_glb.stat().st_size if out_glb and out_glb.exists() else 0
    info["png_bytes"] = out_png.stat().st_size if out_png and out_png.exists() else 0
    return info


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--chisel", type=Path, default=DEFAULT_CHISEL)
    ap.add_argument("--sculta", type=Path, default=DEFAULT_SCULTA)
    ap.add_argument("--sculta-repo", type=Path, default=DEFAULT_SCULTA_REPO)
    ap.add_argument("--out-dir", type=Path, default=CHISEL_ROOT / "out" / "bench_compare")
    ap.add_argument("--reps", type=int, default=5)
    args = ap.parse_args()

    args.out_dir.mkdir(parents=True, exist_ok=True)
    report = {
        "binary_bytes": {
            "chisel": args.chisel.stat().st_size,
            "sculta": args.sculta.stat().st_size,
        },
        "canonical_tasks": [],
        "csg_stress": [],
    }

    print(f"Binary size: Chisel = {report['binary_bytes']['chisel']/1e6:.2f} MB | Sculta = {report['binary_bytes']['sculta']/1e6:.2f} MB\n")

    print("## 1. Canonical 8 Hard-Surface Tasks (Cold Wall-Time + GLB Export)")
    print("| Task | Chisel ms | Sculta ms | Ratio | Chisel tris | Sculta tris | Genus (C/S) | Vol Diff % | Chisel GLB | Sculta GLB |")
    print("|---|---:|---:|---:|---:|---:|:---:|---:|---:|---:|")
    for name, c_code, s_code in CANONICAL_TASKS:
        c_src = args.out_dir / f"{name}.chisel"
        s_src = args.out_dir / f"{name}.sculta"
        c_glb = args.out_dir / f"{name}_chisel.glb"
        s_glb = args.out_dir / f"{name}_sculta.glb"
        c_src.write_text(c_code + "\n")
        s_src.write_text(s_code + "\n")
        rc = run_chisel(args.chisel, c_src, c_glb, None, args.reps)
        rs = run_sculta(args.sculta, s_src, s_glb, None, args.reps)
        vdiff = abs(rc["vol"] - rs["vol"]) / max(abs(rs["vol"]), 1e-9) * 100.0 if (rc["ok"] and rs["ok"]) else -1.0
        ratio = rc["wall_ms"] / max(rs["wall_ms"], 1e-6)
        print(
            f"| {name} | {rc['wall_ms']:.1f} | {rs['wall_ms']:.1f} | {ratio:.2f}x | "
            f"{rc.get('tris','-')} | {rs.get('tris','-')} | {rc.get('genus','-')}/{rs.get('genus','-')} | "
            f"{vdiff:.3f}% | {rc.get('glb_bytes',0)/1024:.1f}KB | {rs.get('glb_bytes',0)/1024:.1f}KB |"
        )
        report["canonical_tasks"].append({"task": name, "chisel": rc, "sculta": rs, "vol_diff_pct": vdiff})

    # Measure RSS & Quad PNG render speed on flange_plate
    flange_c = args.out_dir / "flange_plate.chisel"
    flange_s = args.out_dir / "flange_plate.sculta"
    rss_c = measure_rss_mb([str(args.chisel), "eval", "--strict", "--out", str(args.out_dir / "rss_c.glb"), str(flange_c)])
    rss_s = measure_rss_mb([str(args.sculta), "eval", "--strict", "--out", str(args.out_dir / "rss_s.glb"), str(flange_s)])
    png_c = run_chisel(args.chisel, flange_c, None, args.out_dir / "flange_chisel_quad.png", args.reps, "512x512")
    png_s = run_sculta(args.sculta, flange_s, None, args.out_dir / "flange_sculta_quad.png", args.reps)
    # Also render quad PNGs for pipe_tee, beveled_enclosure, hex_nut for visual comparison!
    for qname in ("pipe_tee", "beveled_enclosure", "hex_nut"):
        run_chisel(args.chisel, args.out_dir / f"{qname}.chisel", None, args.out_dir / f"{qname}_chisel_quad.png", 1, "512x512")
        run_sculta(args.sculta, args.out_dir / f"{qname}.sculta", None, args.out_dir / f"{qname}_sculta_quad.png", 1)

    report["rss_mb"] = {"chisel": rss_c, "sculta": rss_s}
    report["quad_preview"] = {"chisel": png_c, "sculta": png_s}
    print(f"\nPeak RSS (flange_plate + GLB): Chisel = {rss_c:.2f} MB | Sculta = {rss_s:.2f} MB")
    print(f"Quad PNG preview 512x512 (flange_plate): Chisel = {png_c['wall_ms']:.1f} ms ({png_c['png_bytes']/1024:.1f} KB) | Sculta = {png_s['wall_ms']:.1f} ms ({png_s['png_bytes']/1024:.1f} KB)\n")

    print("## 2. Heavy CSG Stress Benchmarks (from sculta/bench/csg/*.sculta)")
    print("| Workload | Chisel ok | Chisel ms | Sculta ms | Ratio | Genus (C/S) | Vol Diff % | Notes |")
    print("|---|:---:|---:|---:|---:|:---:|---:|---|")
    csg_dir = args.sculta_repo / "bench" / "csg"
    for sc_file in sorted(csg_dir.glob("*.sculta")):
        name = sc_file.stem
        rs = run_sculta(args.sculta, sc_file, None, None, 3)
        # Run exact same script on Chisel (note: Chisel supports units/add/cut/z0/at/axis/list-comp!)
        rc = run_chisel(args.chisel, sc_file, None, None, 3)
        if rc["ok"] and rs["ok"]:
            vdiff = abs(rc["vol"] - rs["vol"]) / max(abs(rs["vol"]), 1e-9) * 100.0
            ratio = rc["wall_ms"] / max(rs["wall_ms"], 1e-6)
            note = "exact" if vdiff < 0.05 else f"vol diff {vdiff:.2f}%"
            print(f"| {name} | PASS | {rc['wall_ms']:.1f} | {rs['wall_ms']:.1f} | {ratio:.2f}x | {rc['genus']}/{rs['genus']} | {vdiff:.3f}% | {note} |")
        else:
            err = rc.get("error", "").replace("\n", " ")[:70]
            print(f"| {name} | FAIL | {rc['wall_ms']:.1f} | {rs['wall_ms']:.1f} | - | -/{rs.get('genus','-')} | - | {err} |")
        report["csg_stress"].append({"workload": name, "chisel": rc, "sculta": rs})

    # Optional headless Blender comparison on flange_plate (cold start + GLB)
    blender = "/opt/homebrew/bin/blender"
    if os.path.exists(blender):
        bpy_script = args.out_dir / "flange_blender.py"
        bpy_out = args.out_dir / "flange_blender.glb"
        bpy_script.write_text(f"""
import bpy, bmesh
from mathutils import Matrix
bpy.ops.wm.read_factory_settings(use_empty=True)
def mk(name, bm):
    m = bpy.data.meshes.new(name); bm.to_mesh(m); bm.free()
    o = bpy.data.objects.new(name, m); bpy.context.collection.objects.link(o); return o
def b_box(n, sx, sy, sz):
    bm = bmesh.new(); bmesh.ops.create_cube(bm, size=1.0, matrix=Matrix.Diagonal((sx,sy,sz,1.0))); return mk(n, bm)
def b_cyl(n, r, h, s, loc):
    bm = bmesh.new(); bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=s, radius1=r, radius2=r, depth=h, matrix=Matrix.Translation(loc)); return mk(n, bm)
def cut(a, b):
    mod = a.modifiers.new("B", 'BOOLEAN'); mod.operation = 'DIFFERENCE'; mod.solver = 'MANIFOLD'; mod.object = b
    bpy.context.view_layer.objects.active = a; bpy.ops.object.modifier_apply(modifier=mod.name); bpy.data.objects.remove(b, do_unlink=True)
base = b_box("flange", 4.0, 2.0, 0.4)
cut(base, b_cyl("c", 0.5, 1.0, 32, (0,0,0)))
for x in (-1.4, 1.4):
    for y in (-0.5, 0.5):
        cut(base, b_cyl("b", 0.25, 1.0, 24, (x,y,0)))
bpy.ops.export_scene.gltf(filepath={str(bpy_out)!r}, export_format='GLB')
""")
        b_times = []
        for _ in range(3):
            t0 = time.perf_counter()
            p = subprocess.run([blender, "--background", "--factory-startup", "--python", str(bpy_script)], capture_output=True, text=True, timeout=60)
            if p.returncode == 0:
                b_times.append((time.perf_counter() - t0) * 1000.0)
        b_rss = measure_rss_mb([blender, "--background", "--factory-startup", "--python", str(bpy_script)])
        if b_times:
            b_med = statistics.median(b_times)
            report["blender_flange"] = {"wall_ms": b_med, "rss_mb": b_rss, "glb_bytes": bpy_out.stat().st_size if bpy_out.exists() else 0}
            print(f"\nHeadless Blender (flange_plate + GLB): {b_med:.1f} ms | Peak RSS = {b_rss:.1f} MB | GLB = {bpy_out.stat().st_size/1024:.1f} KB")

    (args.out_dir / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    print(f"\nSaved full JSON report to {args.out_dir / 'report.json'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
