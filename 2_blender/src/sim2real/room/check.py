"""
sim2real room check: how well do the room models match the Quest scan?

For every vertex of the scanned mesh (room.usd) it measures the distance to the nearest surface of each model
(box_room.usda, detailed_room.usda, ...): every model is made of boxes, so this is exact point-to-box distance.

Read the numbers with care: the Quest global mesh is coarse (~7 cm triangles) and "drapes" over furniture,
filling gaps (under desks, between chair parts). It cannot validate detail below ~5-10 cm; the real check is
the LiDAR comparison (step 5).

    sim2real room check --scan data/room_model/room.usd \
        --models data/room_model/box_room.usda data/room_model/detailed_room.usda [--out report.json]
"""

import argparse
import json
import os
from collections import Counter

import numpy as np
from pxr import Usd, UsdGeom


def scan_points(path):
    stage = Usd.Stage.Open(path)
    pts = []
    for prim in stage.Traverse():
        if prim.GetTypeName() == "Mesh":
            xf = UsdGeom.Xformable(prim).ComputeLocalToWorldTransform(Usd.TimeCode.Default())
            pts += [list(xf.Transform(p)) for p in UsdGeom.Mesh(prim).GetPointsAttr().Get()]
    return np.array(pts)


def model_boxes(path):
    """Oriented boxes (8 corners each, as written by the sim2real builders): (name, centre, axes, half sizes)."""
    stage = Usd.Stage.Open(path)
    out = []
    for prim in stage.Traverse():
        if prim.GetTypeName() != "Mesh":
            continue
        pts = np.array(UsdGeom.Mesh(prim).GetPointsAttr().Get())
        if len(pts) % 8:
            continue
        for c in pts.reshape(-1, 8, 3):
            ax = np.stack([c[1] - c[0], c[2] - c[0], c[4] - c[0]])
            length = np.linalg.norm(ax, axis=1)
            if np.any(length < 1e-9):
                continue
            out.append((prim.GetName(), c.mean(0), ax / length[:, None], length / 2))
    return out


def distances(P, boxes):
    """Distance from each point to the nearest box surface; also whether it is inside any box, and which box."""
    D = np.full(len(P), np.inf)
    inside_any = np.zeros(len(P), bool)
    nearest = np.empty(len(P), object)
    for name, ctr, A, h in boxes:
        q = (P - ctr) @ A.T
        outside = np.linalg.norm(np.maximum(np.abs(q) - h, 0), axis=1)
        inside = outside == 0
        d = np.where(inside, (h - np.abs(q)).min(1), outside)
        better = d < D
        D = np.where(better, d, D)
        nearest[better] = name
        inside_any |= inside
    return D, inside_any, nearest


def evaluate(scan, model):
    P = scan_points(scan)
    D, inside, nearest = distances(P, model_boxes(model))
    return {
        "model": os.path.basename(model),
        "scan_vertices": int(len(P)),
        "median_cm": round(float(np.median(D)) * 100, 1),
        "p90_cm": round(float(np.percentile(D, 90)) * 100, 1),
        "within_2cm_pct": round(float((D < 0.02).mean()) * 100, 1),
        "within_5cm_pct": round(float((D < 0.05).mean()) * 100, 1),
        "within_10cm_pct": round(float((D < 0.10).mean()) * 100, 1),
        "outside_all_by_8cm_pct": round(float(((D > 0.08) & ~inside).mean()) * 100, 1),
        "worst_objects": Counter(nearest[D > 0.10]).most_common(6),
    }


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--scan", required=True, help="room.usd (scanned mesh, from `sim2real room convert`)")
    p.add_argument("--models", nargs="+", required=True, help="room models to check")
    p.add_argument("--out", help="write the results as JSON")
    args = p.parse_args(argv)

    results = [evaluate(args.scan, m) for m in args.models if os.path.exists(m)]
    print(f"{'model':<22}{'median':>8}{'p90':>7}{'<2cm':>7}{'<5cm':>7}{'<10cm':>7}{'missing>8cm':>13}")
    for r in results:
        print(f"{r['model']:<22}{r['median_cm']:>6.1f}cm{r['p90_cm']:>5.1f}cm{r['within_2cm_pct']:>6.1f}%"
              f"{r['within_5cm_pct']:>6.1f}%{r['within_10cm_pct']:>6.1f}%{r['outside_all_by_8cm_pct']:>12.1f}%")
    if args.out:
        with open(args.out, "w") as f:
            json.dump(results, f, indent=2)
        print(f"[check] wrote {args.out}")
    return 0
