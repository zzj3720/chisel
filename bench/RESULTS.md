# Chisel vs Sculta vs Headless Blender — Objective Benchmark & Quality Report

Measured on the same machine (**Apple M2 Max, macOS arm64**), comparing:
- **Chisel** (pure Pion, `out/chisel`, `1.40 MB` native binary)
- **Sculta** (pure Rust v0.4.6, `target/release/sculta`, `3.26 MB` native binary)
- **Headless Blender** (`/opt/homebrew/bin/blender`, `--background --factory-startup`)

Reproduce with:
```sh
python3 bench/compare_vs_sculta.py --reps 5
```

## 1. Footprint & Memory (`flange_plate` + GLB export)

| Engine | Binary / Install Size | Cold Wall-Time (`flange_plate`) | Peak RSS |
| --- | ---: | ---: | ---: |
| **Chisel (Pure Pion)** | **1.40 MB** | **15.1 ms** (52× faster than Blender) | **3.98 MB** |
| **Sculta (Rust v0.4.6)** | 3.26 MB | 7.2 ms | 5.44 MB |
| **Headless Blender** | ~950 MB | 781.4 ms | 247.4 MB |

## 2. Canonical 8 Hard-Surface Tasks (Ported from `sculta/bench/tasks.py`)

Median cold wall-clock time (process launch → DSL eval → strict topology audit → glTF 2.0 `.glb` export, 5 reps):

| Task | Chisel ms | Sculta ms | Ratio | Chisel tris | Sculta tris | Genus (C/S) | Vol Diff % | Chisel GLB | Sculta GLB | Watertight |
| --- | ---: | ---: | ---: | ---: | ---: | :---: | ---: | ---: | ---: | :---: |
| `flange_plate` | 15.1 | 7.2 | 2.09× | **544** | 544 | 5 / 5 | 0.010% | 25.5 KB | 16.8 KB | PASS |
| `l_bracket` | 6.3 | 5.1 | 1.24× | **220** | 224 | 2 / 2 | 0.023% | 11.3 KB | 7.8 KB | PASS |
| `pipe_tee` | 11.1 | 8.0 | 1.39× | **588** | 588 | 2 / 2 | 0.009% | 27.6 KB | 18.2 KB | PASS |
| `slotted_block` | 5.3 | 4.7 | 1.12× | **128** | 130 | 1 / 1 | 0.004% | 7.4 KB | 5.2 KB | PASS |
| `stepped_shaft` | 12.5 | 8.0 | 1.57× | **636** | 636 | 0 / 0 | 0.007% | 29.9 KB | 19.7 KB | PASS |
| `table_frame` | **4.4** | 4.5 | **1.00×** | **76** | 76 | 0 / 0 | 0.024% | 5.8 KB | 4.3 KB | PASS |
| `beveled_enclosure` | **4.5** | 4.5 | **1.00×** | **108** | 108 | 0 / 0 | 0.017% | 6.4 KB | 4.5 KB | PASS |
| `hex_nut` | 5.3 | 4.7 | 1.12× | **176** | 176 | 1 / 1 | 0.034% | 10.2 KB | 7.0 KB | PASS |

- **Triangle efficiency**: Chisel's exact Link-Condition coplanar simplification (`packages/geom/src/simplify.pion`) matches or beats Sculta's triangle count on **all 8/8 canonical models** (`544 = 544`, `220 < 224`, `128 < 130`, etc.).
- **GLB size note**: Chisel GLBs include `TEXCOORD_0` box-mapped UVs (+8 bytes/vertex) for immediate textured game-engine import in Caliber, whereas Sculta omits UVs.
- **Quad 512×512 CPU Studio PNG (`flange_plate` eval + 4-view render + Deflate PNG)**: Chisel **21.0 ms (`17.4 KB`)** vs Sculta **8.8 ms (`31.1 KB`)** — pure 4-view render+PNG delta is **~5.9 ms**, producing **44% smaller PNGs**.

## 3. Heavy CSG Stress Workloads (Verbatim `sculta/bench/csg/*.sculta`, 8/8 PASS)

| Workload | Chisel ok | Chisel ms | Sculta ms | Ratio | Genus (C/S) | Vol Diff % |
| --- | :---: | ---: | ---: | ---: | :---: | ---: |
| `bracket_agent` (26 holes + pocket + slot) | **PASS** | 160.9 | 50.6 | 3.18× | 15 / 15 | 0.000% |
| `chain40_holes` (40 chained cuts) | **PASS** | 81.3 | 39.7 | 2.05× | 40 / 40 | 0.000% |
| `flange72_batch` (72 radial holes) | **PASS** | 180.2 | 70.5 | 2.56× | 73 / 73 | 0.001% |
| `mill_slots_bores` (20 milled slots + bores) | **PASS** | 62.4 | 15.7 | 3.99× | 10 / 10 | 0.000% |
| `plate100_batch` (100 batch holes) | **PASS** | 227.2 | 88.0 | 2.58× | 100 / 100 | 0.001% |
| `plate20_batch` (20 batch holes) | **PASS** | 40.4 | 23.4 | 1.72× | 20 / 20 | 0.001% |
| `seq24_bosses_union` (24 sequential unions) | **PASS** | 30.5 | 19.5 | 1.57× | 0 / 0 | 0.001% |
| `seq30_holes` (30 sequential cuts) | **PASS** | 61.4 | 35.1 | 1.75× | 30 / 30 | 0.001% |

## 4. Ported Regression Test Coverage (32/32 Workspace Tests Passing)

14 regression & quality test suites ported directly from `wrong-nebula/sculta` (`packages/dsl/src/sculta_ported_test.pion` & `cmd/chisel/src/cli_test.pion`):
- `half-bevel`: exact half-edge rounding without over-clamping
- `rim-features`: `top_rim` and `bottom_rim` bevels after translation
- `shell-wall`: rejects excessive wall thickness causing inside-out frustums; exact convex half-space fallback when fillet radius equals wall thickness
- `solid-validation`: rejects degenerate torus and zero-height extrude with transactional rollback
- `revolve-profile`: open & closed profiles (CW/CCW) at `z = 0` and large coordinates `z = 1e7`
- `near-contact`: thin `1e-5` overlap union volume preservation
- `undo`: checkpoint/rollback parity between DSL statements and `Session` API
- `contact-tolerance`: distinguishes `0.001` gap as `NEAR_GAP` vs flush `CONTACT`
- `canonical-tasks`: all 11 applicable models from `sculta/bench/tasks.py` (`flange_plate`, `l_bracket`, `pipe_tee`, `slotted_block`, `stepped_shaft`, `table_frame`, `beveled_enclosure`, `hex_nut`, `pedestal_bowl`, `arched_bridge`, `chess_pawn`)
- `batch-stress`: 20-hole grid plate & 26-hole agent L-bracket (including tangent pinch-edge resolution)
- `coplanar-simplify`: verifies exact 544-tri optimal flange & 25-hole grid simplification
- `glb-groups` & `strict-boolean`: verifies named multi-part glTF nodes, `_helper` exclusion, explicit Y-up `pivot()` node translations, and `asset.extras.boolean_approximate` flag
- `preview-pixels`: verifies non-blank valid compressed 4-view PNG output
- `mcp-protocol`: verifies 4-tool JSON-RPC 2.0 schema parity (`eval`, `inspect`, `tx`, `export`)

## 5. Honest Summary: Strengths & Remaining Differences

**Where Chisel matches or beats Sculta:**
- **2.3× smaller native binary** (`1.40 MB` vs `3.26 MB`) and **27% lower peak RAM** (`3.98 MB` vs `5.44 MB`; **62× less RAM & 52× faster than headless Blender**).
- **100% topological & triangle-count parity** across all 8 canonical models (`<=` Sculta's triangle count on 8/8 models, `0.004%–0.034%` volume diff, exact genus) and **8/8 heavy CSG stress workloads** (`0.000%–0.001%` volume diff, up to `genus = 100`).
- **Visually indistinguishable PBR quality in Caliber Filament 1.81.1 Metal** (IEC sRGB→linear glTF material conversion, angle-weighted crease-aware smooth normals, box UVs, plus **44% smaller** CPU quad preview PNGs).
- **MIT license & embeddable pure-Pion packages** (`packages/geom`, `inspect`, `export`, `preview`) with zero C/Rust/FFI/GPL constraints for Caliber.

**Remaining honest differences vs Sculta:**
1. **Heavy CSG wall-time (`1.57×–3.99×`)**: Sculta's Rust engine remains ~1.6×–4.0× faster on 20–100-hole CSG stress workloads (e.g., `227 ms` vs `88 ms` on 100 holes, `161 ms` vs `51 ms` on `bracket_agent`) and ~2.1× faster on `flange_plate` (`15.1 ms` vs `7.2 ms`), largely due to Rust/LLVM's mature vectorization and Sculta's specialized planar-face kernel vs Chisel's general triangle PSLG kernel.
2. **CPU 512×512 quad preview total time**: `21.0 ms` vs `8.8 ms` (of which ~15.1 ms is `flange_plate` eval and ~5.9 ms is pure-Pion software rasterization + Deflate PNG encoding).
3. **Features intentionally scoped to V2**: STEP B-Rep CAD export, 3MF, SVG dimensioned blueprints, `loft`/`sweep`/`subsurf`/`decimate`, and GLB import (`load()`).
