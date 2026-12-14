#!/usr/bin/env python3
"""Reproducible side-by-side Caliber Filament Metal GPU render comparison: Chisel vs Sculta.

Requires Caliber's native libcaliber_render.dylib + studio IBL (pass --caliber-root or set CALIBER_ROOT).
Renders all 8 canonical models with identical camera, IBL, sun, and unclipped framing, plus a pipe_tee close-up
and a CPU 512x512 quad-preview side-by-side composite.
"""
from __future__ import annotations

import argparse
import ctypes
import math
import os
import struct
import zlib
from pathlib import Path

CHISEL_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CALIBER = Path(
    os.environ.get(
        "CALIBER_ROOT",
        "/Users/zuozijian/.stillfail/sessions/chat/c-1d7d2a2356ed8d41f0897c8ba3022444/workspace/caliber",
    )
)


def read_png_rgb(path: Path) -> tuple[int, int, bytearray]:
    data = path.read_bytes()
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    pos = 8
    idat = bytearray()
    w = h = ct = 0
    while pos < len(data):
        ln = struct.unpack(">I", data[pos : pos + 4])[0]
        tag = data[pos + 4 : pos + 8]
        chunk = data[pos + 8 : pos + 8 + ln]
        pos += 12 + ln
        if tag == b"IHDR":
            w, h, bd, ct, _, _, _ = struct.unpack(">IIBBBBB", chunk)
            assert bd == 8 and ct in (2, 6), f"unsupported png ct={ct} bd={bd}"
        elif tag == b"IDAT":
            idat.extend(chunk)
    bpp = 3 if ct == 2 else 4
    stride = w * bpp
    raw = zlib.decompress(bytes(idat))
    out = bytearray(w * h * 3)
    prev = bytearray(stride)
    p = 0
    for y in range(h):
        flt = raw[p]
        p += 1
        row = bytearray(raw[p : p + stride])
        p += stride
        if flt == 1:
            for i in range(bpp, stride):
                row[i] = (row[i] + row[i - bpp]) & 0xFF
        elif flt == 2:
            for i in range(stride):
                row[i] = (row[i] + prev[i]) & 0xFF
        elif flt == 3:
            for i in range(stride):
                a = row[i - bpp] if i >= bpp else 0
                row[i] = (row[i] + ((a + prev[i]) >> 1)) & 0xFF
        elif flt == 4:
            for i in range(stride):
                a = row[i - bpp] if i >= bpp else 0
                b = prev[i]
                c = prev[i - bpp] if i >= bpp else 0
                pa = abs(b - c)
                pb = abs(a - c)
                pc = abs(a + b - 2 * c)
                pr = a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)
                row[i] = (row[i] + pr) & 0xFF
        prev = row
        dst = y * w * 3
        if bpp == 3:
            out[dst : dst + w * 3] = row
        else:
            for x in range(w):
                out[dst + x * 3] = row[x * 4]
                out[dst + x * 3 + 1] = row[x * 4 + 1]
                out[dst + x * 3 + 2] = row[x * 4 + 2]
    return w, h, out


def write_png_rgb(path: Path, w: int, h: int, rgb: bytearray) -> None:
    def chunk(tag: bytes, d: bytes) -> bytes:
        return struct.pack(">I", len(d)) + tag + d + struct.pack(">I", zlib.crc32(tag + d) & 0xFFFFFFFF)

    raw = bytearray()
    for y in range(h):
        raw.append(0)
        raw.extend(rgb[y * w * 3 : (y + 1) * w * 3])
    out = (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(bytes(raw), 6))
        + chunk(b"IEND", b"")
    )
    path.write_bytes(out)


def blit(dst: bytearray, dw: int, dh: int, src: bytearray, sw: int, sh: int, x0: int, y0: int) -> None:
    for y in range(sh):
        dy = y0 + y
        if 0 <= dy < dh:
            dst[(dy * dw + x0) * 3 : (dy * dw + x0 + sw) * 3] = src[y * sw * 3 : (y + 1) * sw * 3]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--caliber-root", type=Path, default=DEFAULT_CALIBER)
    ap.add_argument("--out-dir", type=Path, default=CHISEL_ROOT / "out" / "bench_compare")
    args = ap.parse_args()

    dylib = args.caliber_root / "vendor/sdk/macos-arm64/lib/libcaliber_render.dylib"
    ibl_path = args.caliber_root / "assets/ibl/presets/studio/studio_ibl.ktx"
    lib = ctypes.CDLL(str(dylib))

    lib.cal_render_init_headless.argtypes = [ctypes.c_int32, ctypes.c_int32]
    lib.cal_render_init_headless.restype = ctypes.c_int32
    lib.cal_render_load_ibl_ktx.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_double]
    lib.cal_render_load_ibl_ktx.restype = ctypes.c_int32
    lib.cal_render_set_skybox_color.argtypes = [ctypes.c_double, ctypes.c_double, ctypes.c_double]
    lib.cal_render_set_sun.argtypes = [ctypes.c_double] * 7 + [ctypes.c_int32]
    lib.cal_render_load_gltf.argtypes = [ctypes.c_char_p]
    lib.cal_render_load_gltf.restype = ctypes.c_int32
    lib.cal_render_unload_asset.argtypes = [ctypes.c_int32]
    lib.cal_render_get_bounds.argtypes = [
        ctypes.c_int32,
        ctypes.POINTER(ctypes.c_double),
        ctypes.POINTER(ctypes.c_double),
    ]
    lib.cal_render_set_camera.argtypes = [ctypes.c_double] * 12
    lib.cal_render_frame.restype = ctypes.c_int32
    lib.cal_render_save_png.argtypes = [ctypes.c_char_p]
    lib.cal_render_save_png.restype = ctypes.c_int32
    lib.cal_render_backend_name.restype = ctypes.c_char_p

    W, H = 560, 400
    assert lib.cal_render_init_headless(W, H) != 0
    print("Caliber render backend:", lib.cal_render_backend_name().decode())
    lib.cal_render_load_ibl_ktx(str(ibl_path).encode(), None, 28000.0)
    lib.cal_render_set_skybox_color(0.11, 0.13, 0.17)
    lib.cal_render_set_sun(-0.55, -0.78, -0.42, 1.0, 0.97, 0.93, 68000.0, 1)

    out_dir = args.out_dir
    tmp_dir = out_dir / "_tmp_renders"
    tmp_dir.mkdir(parents=True, exist_ok=True)

    def render_one(glb_path: Path, png_path: Path, dist_mult: float = 2.95) -> None:
        h = lib.cal_render_load_gltf(str(glb_path).encode())
        assert h >= 0, f"failed to load {glb_path}"
        bmin = (ctypes.c_double * 3)()
        bmax = (ctypes.c_double * 3)()
        lib.cal_render_get_bounds(h, bmin, bmax)
        cx = 0.5 * (bmin[0] + bmax[0])
        cy = 0.5 * (bmin[1] + bmax[1])
        cz = 0.5 * (bmin[2] + bmax[2])
        dx = bmax[0] - bmin[0]
        dy = bmax[1] - bmin[1]
        dz = bmax[2] - bmin[2]
        r = max(0.5 * math.sqrt(dx * dx + dy * dy + dz * dz), 0.2)
        dist = r * dist_mult
        ex, ey, ez = cx + dist * 0.72, cy + dist * 0.52, cz + dist * 0.68
        lib.cal_render_set_camera(ex, ey, ez, cx, cy, cz, 0.0, 1.0, 0.0, 38.0, 0.05, 100.0)
        lib.cal_render_frame()
        lib.cal_render_frame()
        assert lib.cal_render_save_png(str(png_path).encode()) != 0
        lib.cal_render_unload_asset(h)

    groups = [
        ("filament_sculta_vs_chisel_1.png", ["flange_plate", "l_bracket", "pipe_tee", "hex_nut"]),
        ("filament_sculta_vs_chisel_2.png", ["beveled_enclosure", "stepped_shaft", "slotted_block", "table_frame"]),
    ]
    for out_name, names in groups:
        gap = 4
        cw = W * 2 + gap
        ch = H * len(names) + gap * (len(names) - 1)
        canvas = bytearray([45, 52, 64] * (cw * ch))
        for idx, nm in enumerate(names):
            p_c = tmp_dir / f"fil_{nm}_c.png"
            p_s = tmp_dir / f"fil_{nm}_s.png"
            render_one(out_dir / f"{nm}_chisel.glb", p_c, dist_mult=2.95)
            render_one(out_dir / f"{nm}_sculta.glb", p_s, dist_mult=2.95)
            wc, hc, rc = read_png_rgb(p_c)
            ws, hs, rs = read_png_rgb(p_s)
            y0 = idx * (H + gap)
            blit(canvas, cw, ch, rc, wc, hc, 0, y0)
            blit(canvas, cw, ch, rs, ws, hs, W + gap, y0)
        write_png_rgb(out_dir / out_name, cw, ch, canvas)
        print("Saved", out_dir / out_name)

    # Close-up comparison of pipe_tee junction (smooth normal & cylinder seam inspection)
    pt_c = tmp_dir / "pipe_tee_close_c.png"
    pt_s = tmp_dir / "pipe_tee_close_s.png"
    render_one(out_dir / "pipe_tee_chisel.glb", pt_c, dist_mult=1.95)
    render_one(out_dir / "pipe_tee_sculta.glb", pt_s, dist_mult=1.95)
    wc, hc, rc = read_png_rgb(pt_c)
    ws, hs, rs = read_png_rgb(pt_s)
    gap = 4
    canvas = bytearray([45, 52, 64] * ((W * 2 + gap) * H))
    blit(canvas, W * 2 + gap, H, rc, wc, hc, 0, 0)
    blit(canvas, W * 2 + gap, H, rs, ws, hs, W + gap, 0)
    write_png_rgb(out_dir / "filament_pipe_tee_closeup.png", W * 2 + gap, H, canvas)
    print("Saved", out_dir / "filament_pipe_tee_closeup.png")

    lib.cal_render_shutdown()

    # Side-by-side 512x512 CPU quad preview (Left: Chisel, Right: Sculta)
    wc, hc, rc = read_png_rgb(out_dir / "flange_chisel_quad.png")
    ws, hs, rs = read_png_rgb(out_dir / "flange_sculta_quad.png")
    gap = 6
    cw = wc + ws + gap
    ch = max(hc, hs)
    canvas = bytearray([45, 52, 64] * (cw * ch))
    blit(canvas, cw, ch, rc, wc, hc, 0, 0)
    blit(canvas, cw, ch, rs, ws, hs, wc + gap, 0)
    write_png_rgb(out_dir / "quad_sculta_vs_chisel.png", cw, ch, canvas)
    print("Saved", out_dir / "quad_sculta_vs_chisel.png")

    # Clean up temporary per-tile files
    for f in tmp_dir.glob("*.png"):
        f.unlink()
    tmp_dir.rmdir()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
