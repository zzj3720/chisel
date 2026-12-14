# Working on `chisel` (for agents)

`chisel` is a pure-Pion, zero-dependency, Agent-First 3D hard-surface modeling engine and embeddable geometry library for Caliber.

## Invariants

1. **Pure Pion, Zero External C/Rust Dependencies**: All geometry, BVH, CSG, bevel, shell, inspection, GLB/OBJ/STL export, CPU rasterizer, PNG Deflate encoder, DSL, and MCP server stay 100% pure `.pion`.
2. **SoA Data Layout**: Keep vertex/triangle storage in flat `Array[Double]` / `Array[Int]` buffers (`Mesh`) and flat `val struct`s (`Vec2`, `Vec3`, `Aabb`) to avoid per-element RC overhead.
3. **Strict Watertight Manifold Contract**: Every primitive, bevel, shell, and strict CSG boolean must preserve `boundary_edges == 0`, `non_manifold_edges == 0`, `degenerate_tris == 0`, and positive signed volume (`audit_topology().is_watertight`). Any strict failure in `dsl::Session::eval` must roll back session state transactionally.
4. **Coordinate Convention**: Modeling space is right-handed Z-up; glTF 2.0 `.glb` export defaults to right-handed Y-up via proper rotation `(x, y, z) -> (x, z, -y)` (`det = +1`, preserves CCW outward winding and volume), preserving named multi-part nodes and local pivots for Caliber Filament `gltfio`.

## Commands

```sh
./scripts/pion.sh check .
./scripts/pion.sh test --json .
./scripts/pion.sh build --release --package chisel -o out/chisel .
./out/chisel bench
./out/chisel lint --json examples/vault_lock.chisel
```
