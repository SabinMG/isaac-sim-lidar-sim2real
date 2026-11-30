"""
sim2real room missing: find objects that are in the scanned mesh but missing from the box room.

Compares room.usd (scanned mesh, from `sim2real room convert`) with box_room.usda (from `sim2real room box`).
Mesh vertices that are outside every box AND farther than --min-dist from them are grouped into clusters
(voxel connectivity). Each cluster becomes an axis-aligned box in a draft extra_boxes.json.
Rename / label / trim the boxes by hand (photos help), then pass the file to
`sim2real room box --extra`.

Requires: pxr (Isaac Sim python, `pip install usd-core`, or Blender's bundled python) and numpy.

Run:
    sim2real room missing \
        --mesh data/room_model/room.usd --boxes data/room_model/box_room.usda \
        --out data/room_model/extra_boxes_draft.json
"""

import argparse
import json
from collections import deque

import numpy as np
from pxr import Usd, UsdGeom


def mesh_points(stage):
    pts = []
    for prim in stage.Traverse():
        if prim.GetTypeName() == "Mesh":
            xf = UsdGeom.Xformable(prim).ComputeLocalToWorldTransform(Usd.TimeCode.Default())
            pts += [list(xf.Transform(p)) for p in UsdGeom.Mesh(prim).GetPointsAttr().Get()]
    return np.array(pts)


def box_bounds(stage):
    out = []
    for prim in stage.Traverse():
        if prim.GetTypeName() == "Mesh":
            c = np.array(UsdGeom.Mesh(prim).GetPointsAttr().Get())
            out.append((c.min(0), c.max(0)))
    return out


def clusters_of(points, voxel, min_points):
    keys = np.floor(points / voxel).astype(int)
    vox = {}
    for i, k in enumerate(map(tuple, keys)):
        vox.setdefault(k, []).append(i)
    seen, result = set(), []
    for start in vox:
        if start in seen:
            continue
        seen.add(start)
        q, idx = deque([start]), []
        while q:
            c = q.popleft()
            idx += vox[c]
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    for dz in (-1, 0, 1):
                        n = (c[0] + dx, c[1] + dy, c[2] + dz)
                        if n in vox and n not in seen:
                            seen.add(n)
                            q.append(n)
        if len(idx) >= min_points:
            result.append(points[idx])
    return sorted(result, key=len, reverse=True)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--mesh", required=True, help="scanned room USD (room.usd)")
    p.add_argument("--boxes", required=True, help="box room USD (box_room.usda)")
    p.add_argument("--out", required=True, help="draft extra boxes JSON")
    p.add_argument("--min-dist", type=float, default=0.08, help="ignore vertices closer than this to a box (m)")
    p.add_argument("--voxel", type=float, default=0.06, help="cluster voxel size (m)")
    p.add_argument("--min-points", type=int, default=30, help="drop clusters with fewer vertices")
    p.add_argument("--floor-to-zero", type=float, default=0.15,
                   help="if a cluster starts below this height, extend it down to z=0 (objects stand on the floor)")
    args = p.parse_args(argv)

    s_mesh, s_box = Usd.Stage.Open(args.mesh), Usd.Stage.Open(args.boxes)
    P = mesh_points(s_mesh)
    inside = np.zeros(len(P), bool)
    dist = np.full(len(P), np.inf)
    for lo, hi in box_bounds(s_box):
        o = np.linalg.norm(np.maximum(np.maximum(lo - P, P - hi), 0), axis=1)
        inside |= o == 0
        dist = np.minimum(dist, o)
    F = P[(~inside) & (dist > args.min_dist)]
    print(f"[missing] {len(F)} of {len(P)} mesh vertices ({len(F) / len(P) * 100:.1f}%) are outside all boxes "
          f"by > {args.min_dist} m")

    boxes = []
    for i, c in enumerate(clusters_of(F, args.voxel, args.min_points)):
        lo, hi = np.percentile(c, 2, axis=0), np.percentile(c, 98, axis=0)
        if lo[2] < args.floor_to_zero:
            lo[2] = 0.0
        boxes.append({
            "name": f"Cluster_{i:02d}",
            "label": "UNLABELLED",
            "min": [round(float(v), 3) for v in lo],
            "max": [round(float(v), 3) for v in hi],
            "points": int(len(c)),
        })
        print(f"  Cluster_{i:02d} n={len(c):5d}  min {np.round(lo, 2)}  max {np.round(hi, 2)}  "
              f"size {np.round(hi - lo, 2)}")

    with open(args.out, "w") as f:
        json.dump({"frame": "room frame (same as room.usd / box_room.usda)", "boxes": boxes}, f, indent=2)
    print(f"[missing] wrote {args.out}")


if __name__ == "__main__":
    main()
