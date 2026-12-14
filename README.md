# Chisel

**A ~1.5 MB pure-Pion, zero-dependency, Agent-First 3D hard-surface modeling engine — CLI, MCP Server, and embeddable Pion geometry kernel for [Caliber](https://github.com/zzj3720/caliber).**

Chisel replaces brittle headless Blender (`bpy`) scripting for hard-surface game props, mechanical assemblies, and level blockouts with a single native Pion binary (`1.47 MB`, `4.22 MB` peak RSS, zero GPU required for previews):

- **Pure Pion, Zero External C/Rust Dependencies**: Double-precision SoA polyhedral mesh kernel, BVH acceleration, exact manifold CSG booleans, polyhedral bevel/fillet, constant-thickness shell, 2D concave extrude & lathe revolve, crease-aware normal splitting & box UV generation, glTF 2.0 `.glb` / `.obj` / `.stl` / Jolt collider export, and pure-CPU 4-view studio PNG renderer with RFC 1951 LZ77 Deflate compression.
- **Built for AI Agents (`Chisel-Pipe` DSL + MCP)**: Compact declarative pipe syntax (`box(4, 2, 0.4) | bevel(vertical, 0.25, segs=3) | cut(cyl(0.5, 1))`), semantic edge/face selectors, transactional rollback on non-watertight booleans, checkpoints/undo, and a 4-tool stdio MCP server (`eval`, `inspect`, `tx`, `export`).
- **Built for Caliber**: Exports standard right-handed Y-up glTF 2.0 `.glb` preserving named multi-part root nodes, explicit local pivots, unit-scaled meter coordinates (`units("mm")`), PBR metallic-roughness + emissive factors, crease-aware normals, box UVs, and AABB + 3D convex hull collider JSON — and its `packages/geom`, `packages/inspect`, `packages/export`, and `packages/preview` libraries can be imported directly from any Pion workspace.

## Measured Performance vs Sculta & Headless Blender (Apple M2 Max, arm64)

Full reproducible benchmark in [`bench/RESULTS.md`](bench/RESULTS.md) (`python3 bench/compare_vs_sculta.py --reps 5`):

| Metric (`flange_plate` + GLB export) | **Chisel (Pure Pion)** | Sculta (Rust v0.4.6) | Headless Blender |
| --- | ---: | ---: | ---: |
| Binary / install size | **1.47 MB** | 3.26 MB | ~950 MB |
| Peak memory RSS | **4.22 MB** | 5.69 MB | 249.5 MB |
| Cold wall-clock (`flange_plate` + GLB) | **15.5 ms** | 7.0 ms | 779.1 ms |
| Output triangle count (`flange_plate`) | **544** | 544 | — |
| 512×512 4-view CPU PNG (`flange_plate`) | **21.1 ms** (`7.9 ms` PNG delta, `17.4 KB`) | 8.6 ms (`2.6 ms` delta, `31.1 KB`) | — |
| 100-hole stress plate (`plate100_batch`, `g=100`) | **231.9 ms** (`PASS`) | 86.5 ms (`PASS`) | — |

## Architecture

```
packages/
  geom/      SoA double-precision Mesh, BVH, watertight primitives, CSG booleans, bevel, shell, ops, UVs
  inspect/   Topology audit (watertight/manifold/genus/volume), pairwise assembly contact graph, 3D clearance, Z-section
  export/    glTF 2.0 .glb (Y-up, PBR, named nodes & local pivots), .obj, binary .stl, 3D convex hull colliders
  preview/   Zero-GPU CPU studio rasterizer (quad/iso/front/right/top) + pure-Pion Deflate PNG encoder
  dsl/       Chisel-Pipe lexer, parser, transactional evaluator (snapshots, rollback, checkpoints, undo)
cmd/
  chisel/    Single-binary native CLI + JSON-RPC 2.0 stdio MCP server
```

## Quick Start

```sh
# Type-check & run all 33 workspace tests
./scripts/pion.sh check .
./scripts/pion.sh test --json .

# Build single-binary native executable & run end-to-end CLI / MCP / external-workspace tests
./scripts/pion.sh build --release --package chisel -o out/chisel .
python3 scripts/test_e2e.py

# Run self-benchmark
./out/chisel bench

# Evaluate a Chisel-Pipe script -> strict lint + GLB + colliders + 4-view PNG
./out/chisel eval --strict --critique \
  --out out/vault_lock.glb \
  --colliders out/vault_lock.colliders.json \
  --render out/vault_lock_quad.png \
  examples/vault_lock.chisel

# Print compact DSL reference (~500 tokens) for AI agents
./out/chisel spec

# Run JSON-RPC 2.0 stdio MCP server
./out/chisel mcp
```

## Example: Multi-Part Mechanical Vault Lock (`examples/vault_lock.chisel`)

```text
_bolt_slot = box(1.2, 0.44, 0.44) | move(0.9, 0.0, 0.05)
_dial_pocket = cyl(0.56, 0.22, segs=32) | move(-0.25, 0.0, 0.41)

housing = box(2.4, 1.6, 0.8)
  | bevel(vertical, 0.16, segs=3)
  | cut(_bolt_slot)
  | cut(_dial_pocket)
  | cut(cyl(0.08, 1.2, segs=16), at=[(-0.98,-0.58,0), (-0.98,0.58,0), (0.98,-0.58,0), (0.98,0.58,0)])
  | mat("gunmetal_cnc", color=(0.24, 0.27, 0.31), metallic=0.82, roughness=0.34)

deadbolt = box(1.1, 0.38, 0.38)
  | bevel(all, 0.04)
  | move(1.05, 0.0, 0.05)
  | pivot(0.5, 0.0, 0.05)
  | mat("machined_brass", color=(0.86, 0.67, 0.28), metallic=0.92, roughness=0.24)
```

## Using Chisel Directly as a Pion Library in Caliber

Because `inspect`, `export`, and `preview` depend on `geom` via `workspace = true`, declare Chisel's packages in your root workspace `pion.toml` under `[workspace.dependencies]` (verified by `scripts/test_e2e.py`):

```toml
# Root workspace pion.toml (e.g. Caliber)
[workspace]
members = ["app"]

[workspace.dependencies]
geom = { git = "https://github.com/zzj3720/chisel.git", subdir = "packages/geom" }
inspect = { git = "https://github.com/zzj3720/chisel.git", subdir = "packages/inspect" }
export = { git = "https://github.com/zzj3720/chisel.git", subdir = "packages/export" }
preview = { git = "https://github.com/zzj3720/chisel.git", subdir = "packages/preview" }
```

Then reference them in any member package's `pion.toml`:

```toml
[dependencies]
geom = { workspace = true }
inspect = { workspace = true }
export = { workspace = true }
preview = { workspace = true }
```

## License

[MIT](LICENSE)
