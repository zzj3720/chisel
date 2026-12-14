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


def inspect_glb_part(glb_path: Path, part_name: str | None = None) -> dict:
    """Independently parse exported GLB binary to verify world-space AABB and exact float32 signed volume."""
    data = glb_path.read_bytes()
    assert data[:4] == b"glTF"
    jlen = struct.unpack("<I", data[12:16])[0]
    gltf = json.loads(data[20 : 20 + jlen])
    bin_off = 20 + jlen + 8
    bin_buf = data[bin_off:]
    nodes = gltf.get("nodes", [])
    chosen = None
    if part_name:
        for nd in nodes:
            if nd.get("name") == part_name:
                chosen = nd
                break
        if chosen is None:
            raise ValueError(f"target part `{part_name}` not found in GLB {glb_path}")
    else:
        if not nodes:
            raise ValueError(f"empty GLB {glb_path}")
        chosen = nodes[0]
    mesh = gltf["meshes"][chosen["mesh"]]
    tx, ty, tz = chosen.get("translation", [0.0, 0.0, 0.0])
    min_b = [1e30, 1e30, 1e30]
    max_b = [-1e30, -1e30, -1e30]
    vol6 = 0.0
    total_tris = 0
    for prim in mesh["primitives"]:
        p_acc = gltf["accessors"][prim["attributes"]["POSITION"]]
        p_bv = gltf["bufferViews"][p_acc["bufferView"]]
        p_start = p_bv.get("byteOffset", 0) + p_acc.get("byteOffset", 0)
        verts = []
        for i in range(p_acc["count"]):
            x, y, z = struct.unpack_from("<fff", bin_buf, p_start + i * 12)
            wx, wy, wz = x + tx, y + ty, z + tz
            verts.append((wx, wy, wz))
            if wx < min_b[0]: min_b[0] = wx
            if wy < min_b[1]: min_b[1] = wy
            if wz < min_b[2]: min_b[2] = wz
            if wx > max_b[0]: max_b[0] = wx
            if wy > max_b[1]: max_b[1] = wy
            if wz > max_b[2]: max_b[2] = wz
        i_acc = gltf["accessors"][prim["indices"]]
        i_bv = gltf["bufferViews"][i_acc["bufferView"]]
        i_start = i_bv.get("byteOffset", 0) + i_acc.get("byteOffset", 0)
        ct = i_acc["componentType"]
        fmt, step = ("<H", 2) if ct == 5123 else ("<I", 4)
        idx = [struct.unpack_from(fmt, bin_buf, i_start + k * step)[0] for k in range(i_acc["count"])]
        total_tris += len(idx) // 3
        ref = verts[0] if verts else (0.0, 0.0, 0.0)
        for k in range(0, len(idx), 3):
            a = verts[idx[k]]; b = verts[idx[k + 1]]; c = verts[idx[k + 2]]
            ax, ay, az = a[0] - ref[0], a[1] - ref[1], a[2] - ref[2]
            bx, by, bz = b[0] - ref[0], b[1] - ref[1], b[2] - ref[2]
            cx, cy, cz = c[0] - ref[0], c[1] - ref[1], c[2] - ref[2]
            vol6 += ax * (by * cz - bz * cy) + ay * (bz * cx - bx * cz) + az * (bx * cy - by * cx)
    return {"tris": total_tris, "vol": vol6 / 6.0, "min": min_b, "max": max_b}


def parse_sculta_part(out: str, target_part: str | None = None) -> dict:
    m_ok = re.search(r"OK \[([0-9.]+)ms\]", out)
    parts = re.findall(
        r"^- (\S+): V=(\d+) F=(\d+) WT=(\S+) NM=(\d+) B=(\d+) g=(-?\d+) vol=([-0-9.e+]+)",
        out,
        re.MULTILINE,
    )
    if not parts:
        return {"ok": False, "error": out.strip()[-200:]}
    chosen = None
    if target_part:
        for t in parts:
            if t[0] == target_part:
                chosen = t
                break
        if chosen is None:
            return {"ok": False, "error": f"target part `{target_part}` missing in Sculta output"}
    else:
        chosen = max(parts, key=lambda t: int(t[2]))
    return {
        "ok": chosen[3] == "ok" and chosen[4] == "0" and chosen[5] == "0",
        "part": chosen[0],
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


def run_chisel(
    bin_path: Path,
    script_path: Path,
    out_glb: Path | None,
    out_png: Path | None,
    reps: int,
    size: str = "512x512",
    target_part: str | None = None,
) -> dict:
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
            return {"ok": False, "wall_ms": dt, "glb_bytes": 0, "png_bytes": 0, "error": (proc.stdout + proc.stderr).strip()[-240:]}
        walls.append(dt)
        last = json.loads(proc.stdout)
    parts = last["audit"]["parts"]
    chosen = None
    if target_part:
        for pt in parts:
            if pt["name"] == target_part:
                chosen = pt
                break
        if chosen is None:
            return {"ok": False, "wall_ms": statistics.median(walls), "glb_bytes": 0, "png_bytes": 0, "error": f"target part `{target_part}` missing in Chisel output"}
    else:
        chosen = max(parts, key=lambda x: x["tris"])
    return {
        "ok": bool(chosen["watertight"]) and chosen["boundary_edges"] == 0 and chosen["non_manifold_edges"] == 0,
        "part": chosen["name"],
        "wall_ms": statistics.median(walls),
        "in_ms": float(last["elapsed_ms"]),
        "verts": int(chosen["verts"]),
        "tris": int(chosen["tris"]),
        "genus": int(chosen["genus"]),
        "vol": float(chosen["volume"]),
        "glb_bytes": out_glb.stat().st_size if out_glb and out_glb.is_file() else 0,
        "png_bytes": out_png.stat().st_size if out_png and out_png.is_file() else 0,
    }


def run_sculta(
    bin_path: Path,
    script_path: Path,
    out_glb: Path | None,
    out_png: Path | None,
    reps: int,
    target_part: str | None = None,
) -> dict:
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
            return {"ok": False, "wall_ms": dt, "glb_bytes": 0, "png_bytes": 0, "error": (proc.stdout + proc.stderr).strip()[-240:]}
        walls.append(dt)
        last_out = proc.stdout + proc.stderr
    info = parse_sculta_part(last_out, target_part=target_part)
    info["wall_ms"] = statistics.median(walls)
    info["glb_bytes"] = out_glb.stat().st_size if out_glb and out_glb.is_file() else 0
    info["png_bytes"] = out_png.stat().st_size if out_png and out_png.is_file() else 0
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

    failures = 0
    print("## 1. Canonical 8 Hard-Surface Tasks (Cold Wall-Time + GLB Export + Independent GLB Audit)")
    print("| Task | Chisel ms | Sculta ms | Ratio | Chisel tris | Sculta tris | Genus (C/S) | GLB Vol Diff % | BBox Max Diff | Chisel GLB | Sculta GLB | Status |")
    print("|---|---:|---:|---:|---:|---:|:---:|---:|---:|---:|---:|:---:|")
    for name, c_code, s_code in CANONICAL_TASKS:
        c_src = args.out_dir / f"{name}.chisel"
        s_src = args.out_dir / f"{name}.sculta"
        c_glb = args.out_dir / f"{name}_chisel.glb"
        s_glb = args.out_dir / f"{name}_sculta.glb"
        if c_glb.exists(): c_glb.unlink()
        if s_glb.exists(): s_glb.unlink()
        c_src.write_text(c_code + "\n")
        s_src.write_text(s_code + "\n")
        rc = run_chisel(args.chisel, c_src, c_glb, None, args.reps, target_part="p")
        rs = run_sculta(args.sculta, s_src, s_glb, None, args.reps, target_part="p")
        gc = inspect_glb_part(c_glb, "p") if (rc["ok"] and c_glb.is_file()) else None
        gs = inspect_glb_part(s_glb, "p") if (rs["ok"] and s_glb.is_file()) else None
        if gc and gs:
            vdiff = abs(gc["vol"] - gs["vol"]) / max(abs(gs["vol"]), 1e-9) * 100.0
            bdiff = max(
                max(abs(gc["min"][k] - gs["min"][k]) for k in range(3)),
                max(abs(gc["max"][k] - gs["max"][k]) for k in range(3)),
            )
            passed = rc["ok"] and rs["ok"] and rc["genus"] == rs["genus"] and vdiff <= 0.05 and bdiff <= 1e-4
        else:
            vdiff, bdiff, passed = -1.0, -1.0, False
        if not passed:
            failures += 1
        ratio = rc["wall_ms"] / max(rs["wall_ms"], 1e-6)
        status = "PASS" if passed else "FAIL"
        print(
            f"| {name} | {rc['wall_ms']:.1f} | {rs['wall_ms']:.1f} | {ratio:.2f}x | "
            f"{rc.get('tris','-')} | {rs.get('tris','-')} | {rc.get('genus','-')}/{rs.get('genus','-')} | "
            f"{vdiff:.4f}% | {bdiff:.2e} | {rc.get('glb_bytes',0)/1024:.1f}KB | {rs.get('glb_bytes',0)/1024:.1f}KB | {status} |"
        )
        report["canonical_tasks"].append({
            "task": name,
            "passed": passed,
            "chisel": rc,
            "sculta": rs,
            "glb_chisel": gc,
            "glb_sculta": gs,
            "glb_vol_diff_pct": vdiff,
            "glb_bbox_max_diff": bdiff,
        })

    # Measure RSS & apples-to-apples Quad PNG render speed on flange_plate (eval-only vs eval+PNG)
    flange_c = args.out_dir / "flange_plate.chisel"
    flange_s = args.out_dir / "flange_plate.sculta"
    rss_c = measure_rss_mb([str(args.chisel), "eval", "--strict", "--out", str(args.out_dir / "rss_c.glb"), str(flange_c)])
    rss_s = measure_rss_mb([str(args.sculta), "eval", "--strict", "--out", str(args.out_dir / "rss_s.glb"), str(flange_s)])
    eval_only_c = run_chisel(args.chisel, flange_c, None, None, args.reps, target_part="p")
    eval_only_s = run_sculta(args.sculta, flange_s, None, None, args.reps, target_part="p")
    flange_c_png = args.out_dir / "flange_chisel_quad.png"
    flange_s_png = args.out_dir / "flange_sculta_quad.png"
    for p_old in (flange_c_png, flange_s_png):
        if p_old.is_file(): p_old.unlink()
    png_c = run_chisel(args.chisel, flange_c, None, flange_c_png, args.reps, "512x512", target_part="p")
    png_s = run_sculta(args.sculta, flange_s, None, flange_s_png, args.reps, target_part="p")
    png_c_ok = bool(png_c.get("ok")) and flange_c_png.is_file() and flange_c_png.stat().st_size > 500
    png_s_ok = bool(png_s.get("ok")) and flange_s_png.is_file() and flange_s_png.stat().st_size > 500
    if not png_c_ok:
        png_c["ok"] = False
        png_c["png_bytes"] = 0
        failures += 1
    if not png_s_ok:
        png_s["ok"] = False
        png_s["png_bytes"] = 0
        failures += 1
    png_delta_c = max(0.0, png_c["wall_ms"] - eval_only_c["wall_ms"]) if (png_c_ok and eval_only_c.get("ok")) else None
    png_delta_s = max(0.0, png_s["wall_ms"] - eval_only_s["wall_ms"]) if (png_s_ok and eval_only_s.get("ok")) else None
    # Also render quad PNGs for pipe_tee, beveled_enclosure, hex_nut and strictly verify every output!
    extra_previews = []
    for qname in ("pipe_tee", "beveled_enclosure", "hex_nut"):
        cp = args.out_dir / f"{qname}_chisel_quad.png"
        sp = args.out_dir / f"{qname}_sculta_quad.png"
        if cp.is_file(): cp.unlink()
        if sp.is_file(): sp.unlink()
        rc_q = run_chisel(args.chisel, args.out_dir / f"{qname}.chisel", None, cp, 1, "512x512", target_part="p")
        rs_q = run_sculta(args.sculta, args.out_dir / f"{qname}.sculta", None, sp, 1, target_part="p")
        ok_c = bool(rc_q.get("ok")) and cp.is_file() and cp.stat().st_size > 500
        ok_s = bool(rs_q.get("ok")) and sp.is_file() and sp.stat().st_size > 500
        if not ok_c or not ok_s:
            failures += 1
        extra_previews.append({"task": qname, "chisel_ok": ok_c, "sculta_ok": ok_s, "chisel_bytes": cp.stat().st_size if cp.is_file() else 0, "sculta_bytes": sp.stat().st_size if sp.is_file() else 0})

    report["rss_mb"] = {"chisel": rss_c, "sculta": rss_s}
    report["quad_preview"] = {
        "chisel_ok": png_c_ok,
        "sculta_ok": png_s_ok,
        "chisel": png_c,
        "sculta": png_s,
        "chisel_eval_only_ms": eval_only_c["wall_ms"],
        "sculta_eval_only_ms": eval_only_s["wall_ms"],
        "chisel_png_delta_ms": png_delta_c,
        "sculta_png_delta_ms": png_delta_s,
        "extra": extra_previews,
    }
    print(f"\nPeak RSS (flange_plate + GLB): Chisel = {rss_c:.2f} MB | Sculta = {rss_s:.2f} MB")
    c_delta_s = f"{png_delta_c:.1f} ms" if png_delta_c is not None else "N/A"
    s_delta_s = f"{png_delta_s:.1f} ms" if png_delta_s is not None else "N/A"
    print(
        f"Quad PNG preview 512x512 (flange_plate): "
        f"Chisel = {'PASS' if png_c_ok else 'FAIL'} {png_c['wall_ms']:.1f} ms (eval={eval_only_c['wall_ms']:.1f} ms, PNG delta={c_delta_s}, {png_c.get('png_bytes', 0)/1024:.1f} KB) | "
        f"Sculta = {'PASS' if png_s_ok else 'FAIL'} {png_s['wall_ms']:.1f} ms (eval={eval_only_s['wall_ms']:.1f} ms, PNG delta={s_delta_s}, {png_s.get('png_bytes', 0)/1024:.1f} KB)\n"
    )

    print(f"## 2. Heavy CSG Stress Benchmarks (from sculta/bench/csg/*.sculta, reps={args.reps})")
    print("| Workload | Target | Status | Chisel ms | Sculta ms | Ratio | Tris (C/S) | Genus (C/S) | Vol Diff % |")
    print("|---|---|:---:|---:|---:|---:|---:|:---:|---:|")
    csg_dir = args.sculta_repo / "bench" / "csg"
    expected_stress = [
        ("bracket_agent", "b"),
        ("chain40_holes", "p"),
        ("flange72_batch", "f"),
        ("mill_slots_bores", "p"),
        ("plate100_batch", "p"),
        ("plate20_batch", "p"),
        ("seq24_bosses_union", "p"),
        ("seq30_holes", "p"),
    ]
    if not csg_dir.is_dir():
        print(f"ERROR: missing Sculta CSG benchmark directory: {csg_dir}", file=sys.stderr)
    for name, tpart in expected_stress:
        sc_file = csg_dir / f"{name}.sculta"
        if not sc_file.is_file():
            print(f"| {name} | `{tpart}` | FAIL (missing file) | - | - | - | -/- | -/- | - |")
            failures += 1
            report["csg_stress"].append({"workload": name, "target_part": tpart, "passed": False, "error": f"missing {sc_file}"})
            continue
        c_glb = (args.out_dir / f"stress_{name}_chisel.glb") if name == "bracket_agent" else None
        s_glb = (args.out_dir / f"stress_{name}_sculta.glb") if name == "bracket_agent" else None
        if c_glb and c_glb.exists(): c_glb.unlink()
        if s_glb and s_glb.exists(): s_glb.unlink()
        rs = run_sculta(args.sculta, sc_file, s_glb, None, args.reps, target_part=tpart)
        rc = run_chisel(args.chisel, sc_file, c_glb, None, args.reps, target_part=tpart)
        if rc["ok"] and rs["ok"]:
            vdiff = abs(rc["vol"] - rs["vol"]) / max(abs(rs["vol"]), 1e-9) * 100.0
            bbox_ok = True
            if c_glb is not None and s_glb is not None:
                if not (c_glb.is_file() and s_glb.is_file()):
                    bbox_ok = False
                else:
                    gc = inspect_glb_part(c_glb, tpart)
                    gs = inspect_glb_part(s_glb, tpart)
                    bdiff = max(
                        max(abs(gc["min"][k] - gs["min"][k]) for k in range(3)),
                        max(abs(gc["max"][k] - gs["max"][k]) for k in range(3)),
                    )
                    bbox_ok = bdiff <= 1e-4
                    rc["glb_bbox_diff_m"] = bdiff
            passed = rc["genus"] == rs["genus"] and vdiff <= 0.05 and bbox_ok
            if not passed:
                failures += 1
            ratio = rc["wall_ms"] / max(rs["wall_ms"], 1e-6)
            status = "PASS" if passed else "FAIL"
            print(
                f"| {name} | `{tpart}` | {status} | {rc['wall_ms']:.1f} | {rs['wall_ms']:.1f} | {ratio:.2f}x | "
                f"{rc['tris']}/{rs['tris']} | {rc['genus']}/{rs['genus']} | {vdiff:.3f}% |"
            )
        else:
            failures += 1
            passed = False
            vdiff = -1.0
            print(f"| {name} | `{tpart}` | FAIL | {rc['wall_ms']:.1f} | {rs['wall_ms']:.1f} | - | -/{rs.get('tris','-')} | -/{rs.get('genus','-')} | - |")
        report["csg_stress"].append({"workload": name, "target_part": tpart, "passed": passed, "vol_diff_pct": vdiff, "chisel": rc, "sculta": rs})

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
        for _ in range(args.reps):
            t0 = time.perf_counter()
            p = subprocess.run([blender, "--background", "--factory-startup", "--python", str(bpy_script)], capture_output=True, text=True, timeout=60)
            if p.returncode == 0:
                b_times.append((time.perf_counter() - t0) * 1000.0)
        b_rss = measure_rss_mb([blender, "--background", "--factory-startup", "--python", str(bpy_script)])
        if b_times:
            b_med = statistics.median(b_times)
            report["blender_flange"] = {"wall_ms": b_med, "rss_mb": b_rss, "glb_bytes": bpy_out.stat().st_size if bpy_out.exists() else 0}
            print(f"\nHeadless Blender (flange_plate + GLB): {b_med:.1f} ms | Peak RSS = {b_rss:.1f} MB | GLB = {bpy_out.stat().st_size/1024:.1f} KB")

    report["failures"] = failures
    (args.out_dir / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    print(f"\nSaved full JSON report to {args.out_dir / 'report.json'} (failures={failures})")
    return 1 if failures > 0 else 0


if __name__ == "__main__":
    sys.exit(main())
