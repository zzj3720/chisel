---
name: chisel-3d
description: Use Chisel (pure-Pion headless 3D hard-surface modeling engine) via CLI or MCP to create watertight procedural .glb game assets, inspect assembly contacts/clearances, and render zero-GPU 4-view studio previews.
---

# Chisel 3D Modeling Skill

Use `chisel` whenever you need precise, watertight hard-surface 3D assets (props, mechanical assemblies, CNC mechanisms, level blockouts, brackets, crates) for Caliber or any glTF 2.0 engine without launching Blender.

## CLI Workflow

```sh
chisel spec                                      # Compact DSL reference
chisel eval --strict --critique \
  --out asset.glb \
  --colliders asset.colliders.json \
  --render preview.png \
  model.chisel
chisel lint --json model.chisel                  # Topology + pairwise contact graph
```

## MCP Configuration

```json
{
  "mcpServers": {
    "chisel": {
      "command": "chisel",
      "args": ["mcp"]
    }
  }
}
```

Tools:
- `eval`: Execute Chisel-Pipe code transactionally (`strict: true` rolls back on non-watertight booleans); optionally export `out: ["part.glb", "preview.png"]` and run `lint: true` in one call.
- `inspect`: Audit part/scene topology (`watertight`, `manifold`, `genus`, `volume`, `bounds`, `pivot`) and assembly contact graph (`INTERSECTING`, `CONTACT`, `NEAR_GAP`, `DISJOINT`).
- `tx`: `checkpoint`, `restore`, `undo`, `reset`.
- `export`: Export full scene or single `part` to `.glb`, `.obj`, `.stl`, `.png`, or `.json` colliders.

## Best Practices

1. Prefix helper cutter/union geometry with `_` (`_hole = cyl(...)`) so it is excluded from exported assembly parts.
2. Always run `--critique` or `inspect` to verify `watertight: true`, `boundary_edges: 0`, and zero unwanted `INTERSECTING` or `NEAR_GAP` contacts before shipping to Caliber.
3. Attach explicit `| pivot(x, y, z)` on movable mechanical sub-parts (dials, bolts, doors, levers) so Caliber nodes animate around their true mechanical hinge/axis.
4. Inspect the 4-view `quad` PNG before final GPU rendering in Caliber.
