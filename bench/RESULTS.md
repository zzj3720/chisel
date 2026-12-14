# Chisel vs Sculta vs Headless Blender — Objective Benchmark & Quality Report

Measured on the same machine (**Apple M2 Max, macOS arm64**), comparing:
- **Chisel** (pure Pion, `out/chisel`, `1.52 MB` native binary, Pion toolchain `pion-14a5a63`)
- **Sculta** (pure Rust v0.4.6 `ad920b8`, `target/release/sculta`, `3.26 MB` native binary)
- **Headless Blender** (`/opt/homebrew/bin/blender`, `--background --factory-startup`)

## Prerequisites & Reproduction

1. Build Chisel release binary & run full unit + E2E integration suites (requires Pion toolchain, default `~/pionws/pion-14a5a63`):
   ```sh
   ./scripts/pion.sh check .
   ./scripts/pion.sh test --json .
   ./scripts/pion.sh build --release --package chisel -o out/chisel .
   python3 scripts/test_e2e.py
   ```
2. Build reference Sculta binary (`wrong-nebula/sculta`, pinned commit `ad920b8`):
   ```sh
   git clone https://github.com/wrong-nebula/sculta.git ../sculta-ref
   (cd ../sculta-ref && git checkout ad920b8 && cargo build --release)
   ```
3. Run the head-to-head benchmark (verifies watertightness, genus, independent GLB-parsed volume & bounding-box parity, and exits non-zero on any failure):
   ```sh
   python3 bench/compare_vs_sculta.py --reps 5
   ```
4. (Optional) Re-render Caliber Filament 1.81.1 Metal GPU comparison plates (requires Caliber SDK `libcaliber_render.dylib` and `studio_ibl.ktx`):
   ```sh
   python3 bench/render_filament_compare.py --caliber-root /path/to/caliber
   ```

## 1. Footprint & Memory (`flange_plate` + GLB export)

| Engine | Binary / Install Size | Cold Wall-Time (`flange_plate`) | Peak RSS |
| --- | ---: | ---: | ---: |
| **Chisel (Pure Pion)** | **1.52 MB** | **14.7 ms** (50× faster than Blender) | **4.08 MB** |
| **Sculta (Rust v0.4.6)** | 3.26 MB | 6.7 ms | 5.44 MB |
| **Headless Blender** | ~950 MB | 740.2 ms | 250.6 MB |

## 2. Canonical 8 Hard-Surface Tasks (Ported from `sculta/bench/tasks.py`, 5 reps)

Median cold wall-clock time (process launch → DSL eval → strict topology audit → glTF 2.0 `.glb` export) with **independent GLB binary verification** (world-space AABB & float32 signed volume parsed directly from the exported `.glb` files):

| Task | Chisel ms | Sculta ms | Ratio | Chisel tris | Sculta tris | Genus (C/S) | GLB Vol Diff % | GLB BBox Max Diff | Chisel GLB | Sculta GLB | Status |
| --- | ---: | ---: | ---: | ---: | ---: | :---: | ---: | ---: | ---: | ---: | :---: |
| `flange_plate` | 14.7 | 6.7 | 2.19× | **544** | 544 | 5 / 5 | **0.0000%** | `0.00e+00` | 25.5 KB | 16.8 KB | PASS |
| `l_bracket` | 6.3 | 5.0 | 1.26× | **220** | 224 | 2 / 2 | **0.0000%** | `0.00e+00` | 11.3 KB | 7.8 KB | PASS |
| `pipe_tee` | 10.9 | 7.6 | 1.44× | **588** | 588 | 2 / 2 | **0.0000%** | `7.15e-08` | 27.6 KB | 18.2 KB | PASS |
| `slotted_block` | 4.8 | 4.6 | 1.06× | **128** | 130 | 1 / 1 | **0.0000%** | `0.00e+00` | 7.4 KB | 5.2 KB | PASS |
| `stepped_shaft` | 12.0 | 7.5 | 1.60× | **636** | 636 | 0 / 0 | **0.0000%** | `4.77e-08` | 29.9 KB | 19.7 KB | PASS |
| `table_frame` | 4.2 | 4.0 | 1.03× | **76** | 76 | 0 / 0 | **0.0000%** | `0.00e+00` | 5.8 KB | 4.3 KB | PASS |
| `beveled_enclosure` | 4.3 | 4.2 | 1.03× | **108** | 108 | 0 / 0 | **0.0020%** | `0.00e+00` | 6.4 KB | 4.5 KB | PASS |
| `hex_nut` | 5.3 | 4.7 | 1.13× | **176** | 176 | 1 / 1 | **0.0000%** | `0.00e+00` | 10.2 KB | 7.0 KB | PASS |

- **Canonical triangle efficiency**: Chisel's exact Link-Condition coplanar simplification (`packages/geom/src/simplify.pion`) matches or beats Sculta's triangle count on **all 8/8 canonical models**.
- **GLB size note**: Chisel GLBs include `TEXCOORD_0` box-mapped UVs (+8 bytes/vertex) for immediate textured game-engine import in Caliber, whereas Sculta omits UVs.
- **Quad 512×512 CPU Studio PNG (`flange_plate`, apples-to-apples `eval` vs `eval --render`, 5 reps; delta is a cold-process median difference estimate subject to ~±1 ms launch jitter)**:
  - **Chisel**: **20.9 ms** total (`eval = 13.2 ms`, estimated 4-view render + Deflate PNG delta ≈ **7.8 ms**, output **17.4 KB**).
  - **Sculta**: **8.9 ms** total (`eval = 6.2 ms`, estimated 4-view render + PNG delta ≈ **2.8 ms**, output **31.1 KB**).

## 3. Heavy CSG Stress Workloads (Verbatim `sculta/bench/csg/*.sculta`, 5 reps, 8/8 PASS)

Each stress workload checks the primary target solid (`b` for `bracket_agent`, `f` for `flange72_batch`, `p` otherwise) for strict watertightness, exact genus match, CLI volume diff `<= 0.05%`, and for `bracket_agent` (`units("mm")`) independent GLB meter bounding-box parity (`0.12 m` width, diff `<= 1e-4`):

| Workload | Target | Status | Chisel ms | Sculta ms | Ratio | Tris (C / S) | Genus (C / S) | Vol Diff % |
| --- | :---: | :---: | ---: | ---: | ---: | ---: | :---: | ---: |
| `bracket_agent` (26 holes + pocket + slot, `units("mm")`) | `b` | **PASS** | 166.5 | 51.4 | 3.24× | 3246 / 3222 | 15 / 15 | 0.000% |
| `chain40_holes` (40 chained cuts) | `p` | **PASS** | 81.4 | 38.5 | 2.11× | 5504 / 5568 | 40 / 40 | 0.000% |
| `flange72_batch` (72 radial holes) | `f` | **PASS** | 184.0 | 70.6 | 2.61× | 10246 / 10152 | 73 / 73 | 0.001% |
| `mill_slots_bores` (20 milled slots + bores) | `p` | **PASS** | 62.7 | 15.3 | 4.10× | 1690 / 1690 | 10 / 10 | 0.000% |
| `plate100_batch` (100 batch holes) | `p` | **PASS** | 229.9 | 87.5 | 2.63× | 13794 / 13318 | 100 / 100 | 0.001% |
| `plate20_batch` (20 batch holes) | `p` | **PASS** | 40.3 | 23.4 | 1.72× | 2764 / 2736 | 20 / 20 | 0.001% |
| `seq24_bosses_union` (24 sequential unions) | `p` | **PASS** | 31.2 | 19.6 | 1.60× | 3152 / 3142 | 0 / 0 | 0.001% |
| `seq30_holes` (30 sequential cuts) | `p` | **PASS** | 62.4 | 35.2 | 1.77× | 4150 / 4208 | 30 / 30 | 0.001% |

Note: On heavy stress workloads, Chisel uses fewer or equal triangles on 3/8 (`chain40_holes`, `seq30_holes`, `mill_slots_bores`) and +0.3% to +3.6% more on 5/8 (`plate100_batch`: 13,794 vs 13,318) due to remaining boundary vertices from gap-plane spatial slicing.

## 4. Test Coverage Classification (34/34 Workspace Tests + E2E Suite)

- **Equivalent ported suites from `wrong-nebula/sculta` (10 suites in `packages/dsl/src/sculta_ported_test.pion`)**:
  - `half-bevel`: exact `r = 3.0` half-edge full rounding on `box(6,6,2)` (64 verts, 124 tris, zero `±0.003` clamping strip)
  - `rim-features`: `top_rim` and `bottom_rim` bevels after translation + multi-segment fillets (`segs = 1, 2, 3`)
  - `shell-wall`: rejects excessive wall thickness causing inside-out frustums; exact half-space fallback when fillet radius equals wall thickness
  - `solid-validation`: rejects degenerate torus, zero-height extrude, self-intersecting bowtie extrude, zero scale, and empty disjoint intersection with clean rollback
  - `revolve-profile`: open profiles (with analytical volume checks at `z = 0` and `z = 1e7`) & closed CW/CCW rings at `z = 0` and `z = 1e7` with `< 1e-4` volume accuracy
  - `near-contact`: exact `±1e-6` sweep (`dx = 1.999999`, exact flush `2.0`, gap `2.000001`) with `< 1e-9` volume accuracy
  - `undo`: DSL `rollback` vs `Session::restore` single & double `undo` parity + failed-eval checkpoint non-leak
  - `contact-tolerance`: distinguishes `0.001` & `0.05` penetration (`INTERSECTING`, `-0.001` / `-0.05`), flush (`CONTACT`, `0`), and `0.001` gap (`NEAR_GAP`, `+0.001`)
  - `canonical-tasks`: 11 models from `sculta/bench/tasks.py` (`flange_plate`, `l_bracket`, `pipe_tee`, `slotted_block`, `stepped_shaft`, `table_frame`, `beveled_enclosure`, `hex_nut`, `pedestal_bowl`, `arched_bridge` with `segs=2`, `chess_pawn`)
  - `batch-stress`: 20-hole grid plate & 26-hole agent L-bracket (including tangent pinch-edge resolution)
- **Adapted suites from Sculta (`packages/dsl/src/sculta_ported_test.pion` & `cmd/chisel/src/cli_test.pion`, 3 suites)**:
  - `coplanar-simplify`: verifies exact 544-tri optimal flange & 25-hole grid simplification
  - `glb-groups`: verifies named root nodes, `_helper` exclusion, `units("mm")` meter export, Y-up `pivot()` translations, and per-part `boolean_approximate` metadata
  - `preview-pixels`: verifies non-blank compressed 4-view PNG distinct from blank studio canvas
- **Chisel core & end-to-end suites (21 workspace tests + `scripts/test_e2e.py`)**:
  - 18 core unit tests across `geom`, `inspect`, `export`, `preview`, `dsl`, `chisel` + flagship `vault_lock` strict regression test + 9-case multi-component pattern CSG boolean regression test + MCP schema/view-rejection test
  - `scripts/test_e2e.py`: executes all 4 `examples/*.chisel` in strict mode (GLB + colliders + PNG), verifies strict rejection & atomic CLI `--out` validation without writing files, exercises the real stdio `chisel mcp` server (checkpoint/write-fail non-leak, invalid `view:"sideways"` & overflow `size:4294967424` rejection, empty-scene guard, double-undo parity, real approximate grazing boolean propagation through bare expressions & per-part isolation, `units("mm")` export), and compiles+runs an external Pion workspace consuming `geom`/`inspect`/`export`/`preview` via `[workspace.dependencies]`.

## 5. Honest Summary: Strengths & Remaining Differences

**Where Chisel matches or beats Sculta:**
- **2.1× smaller native binary** (`1.52 MB` vs `3.26 MB`) and **25% lower peak RAM** (`4.08 MB` vs `5.44 MB`; **61× less RAM & 50× faster than headless Blender**).
- **100% topological parity** across all 8 canonical models (independent GLB volume diff `0.0000%–0.0020%`, bbox diff `<= 7.15e-08`, triangle count `<=` Sculta on 8/8) and **8/8 heavy CSG stress workloads** (exact genus up to `g = 100`, exact `units("mm")` meter scaling).
- **Close PBR visual quality in Caliber Filament 1.81.1 Metal** across all 8 tested views (IEC sRGB→linear glTF material conversion, angle-weighted crease-aware smooth normals, box UVs; on `pipe_tee` close-up, diagonal cylinder triangulation produces a subtle specular band difference along the main barrel with zero geometric crack; CPU quad preview PNGs are **44% smaller**).
- **MIT license & embeddable pure-Pion packages** (`packages/geom`, `inspect`, `export`, `preview`) with zero C/Rust/FFI/GPL constraints for Caliber.

**Remaining honest differences vs Sculta:**
1. **Heavy CSG wall-time (`1.60×–4.10×`)**: Sculta's Rust engine remains ~1.6×–4.1× faster on 20–100-hole CSG stress workloads (`230 ms` vs `88 ms` on 100 holes, `167 ms` vs `51 ms` on `bracket_agent`) and ~2.2× faster on `flange_plate` (`14.7 ms` vs `6.7 ms`), largely due to Rust/LLVM's mature vectorization and Sculta's specialized planar-face kernel vs Chisel's general triangle PSLG kernel.
2. **CPU 512×512 quad preview speed**: `20.9 ms` total (~`7.8 ms` estimated PNG delta) vs Sculta's `8.9 ms` total (~`2.8 ms` estimated PNG delta).
3. **Stress-workload triangle overhead**: 5/8 heavy stress workloads have +0.3% to +3.6% more triangles than Sculta (`13,794` vs `13,318` on `plate100_batch`).
4. **Features intentionally scoped to V2**: STEP B-Rep CAD export, 3MF, SVG dimensioned blueprints, `loft`/`sweep`/`subsurf`/`decimate`, and GLB import (`load()`).
