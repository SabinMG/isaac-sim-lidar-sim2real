"""
sim2real room box: rebuild the room from Quest scene anchors as simple boxes and write a USD.

Instead of the noisy scanned mesh, every labelled anchor from Space Setup becomes clean geometry:
  FLOOR / CEILING / WALL_FACE      -> slabs whose inner face lies exactly on the anchor plane
  TABLE / STORAGE / SCREEN / ...   -> boxes from the anchor's volume bounds
  DOOR_FRAME / WINDOW_FRAME / ...  -> thin panels on the wall (separate prims so materials can differ)
  --extra boxes.json               -> extra axis-aligned boxes for objects not labelled in Space Setup

Comparing a LiDAR scan of this "box room" with one of the scanned-mesh room (`sim2real room convert`) helps separate
room-model error from LiDAR-simulation error.

Requires only the USD Python bindings (pxr):
  - Isaac Sim's python.sh, or
  - pip install usd-core, or
  - Blender's bundled python (/Applications/Blender.app/Contents/Resources/<ver>/python/bin/python3.x)

Run:
    sim2real room box \
        --anchors data/room_model/room_anchors_roomframe.json \
        --out data/room_model/box_room.usda

Input: room_anchors_roomframe.json from `sim2real room convert` (already in the room frame), or the raw Quest
room_anchors.json together with --transform room_transform.json.

Frames: metres, right-handed, Z-up. Anchor local axes follow MRUK/Unity:
  plane rect in local XY, plane normal = local +Z (points into the room).
In the exported Z-up rotation R, Unity local axes map to:  x -> R@(0,-1,0),  y -> R@(0,0,1),  z -> R@(1,0,0).
"""

import argparse
import json
import os
import re
from collections import Counter

from pxr import Gf, Sdf, Usd, UsdGeom, UsdShade, Vt

# Labels drawn as slabs (structure). Thickness extrudes away from the room (behind the anchor plane).
STRUCTURE = {"FLOOR", "CEILING", "WALL_FACE", "INVISIBLE_WALL_FACE", "INNER_WALL_FACE"}
# Plane-only labels drawn as thin panels (thickness extrudes into the room, in front of the wall).
PANEL_THICKNESS = {"DOOR_FRAME": 0.005, "WINDOW_FRAME": 0.005, "WALL_ART": 0.02}
SKIP = {"GLOBAL_MESH"}

# Placeholder display colours per category (replace with non-visual materials in Isaac Sim).
COLORS = {
    "Floor": (0.45, 0.40, 0.35), "Ceiling": (0.90, 0.90, 0.90), "Wall": (0.80, 0.80, 0.78),
    "Furniture": (0.55, 0.40, 0.25), "Screen": (0.05, 0.05, 0.05), "Door": (0.60, 0.45, 0.30),
    "Window": (0.60, 0.80, 0.95), "Art": (0.70, 0.30, 0.30), "Other": (0.6, 0.6, 0.6),
}


def category(label):
    if "FLOOR" in label: return "Floor"
    if "CEILING" in label: return "Ceiling"
    if "WALL_FACE" in label: return "Wall"
    if "DOOR" in label: return "Door"
    if "WINDOW" in label: return "Window"
    if "WALL_ART" in label: return "Art"
    if "SCREEN" in label: return "Screen"
    return "Furniture"


# ---------------------------------------------------------------- math helpers (plain tuples)

def add(a, b): return tuple(x + y for x, y in zip(a, b))
def mul(a, s): return tuple(x * s for x in a)
def matvec(R, v): return tuple(sum(R[i][j] * v[j] for j in range(3)) for i in range(3))


def rows(flat9): return [flat9[0:3], flat9[3:6], flat9[6:9]]


def local_axes(anchor):
    """Unity-local x, y, z axes of the anchor expressed in the (Z-up) output frame."""
    R = rows(anchor["rotation"])
    return matvec(R, (0, -1, 0)), matvec(R, (0, 0, 1)), matvec(R, (1, 0, 0))


def apply_transform(anchor, T):
    """Move a raw-Quest anchor into the room frame with a 4x4 matrix (rotation part normalised)."""
    p = anchor["position"]
    anchor["position"] = [sum(T[i][j] * p[j] for j in range(3)) + T[i][3] for i in range(3)]
    s = sum(T[i][0] ** 2 for i in range(3)) ** 0.5
    M3 = [[T[i][j] / s for j in range(3)] for i in range(3)]
    R = rows(anchor["rotation"])
    RR = [[sum(M3[i][k] * R[k][j] for k in range(3)) for j in range(3)] for i in range(3)]
    anchor["rotation"] = [RR[i][j] for i in range(3) for j in range(3)]
    for key in ("planeRect", "volumeCenter", "volumeSize"):
        if anchor.get(key):
            anchor[key] = [v * s for v in anchor[key]]


# ---------------------------------------------------------------- geometry

def box_corners(origin, ax, ay, az, lo, hi):
    """8 corners of a box spanning [lo, hi] (local coords) along axes ax, ay, az from origin."""
    pts = []
    for k in (0, 1):
        for j in (0, 1):
            for i in (0, 1):
                l = (lo[0] if i == 0 else hi[0], lo[1] if j == 0 else hi[1], lo[2] if k == 0 else hi[2])
                pts.append(add(origin, add(add(mul(ax, l[0]), mul(ay, l[1])), mul(az, l[2]))))
    return pts


# Faces of the 8-corner box above (index = i + 2j + 4k), wound CCW when seen from outside
# for a right-handed (ax, ay, az) basis.
BOX_FACES = [(0, 2, 3, 1), (4, 5, 7, 6), (0, 1, 5, 4), (2, 6, 7, 3), (0, 4, 6, 2), (1, 3, 7, 5)]


def is_right_handed(ax, ay, az):
    cx = (ax[1] * ay[2] - ax[2] * ay[1], ax[2] * ay[0] - ax[0] * ay[2], ax[0] * ay[1] - ax[1] * ay[0])
    return sum(c * z for c, z in zip(cx, az)) > 0


def anchor_box(anchor, wall_thickness):
    """Return (corners, faces) for one anchor, or None to skip."""
    label = anchor["labels"]
    origin = tuple(anchor["position"])
    ax, ay, az = local_axes(anchor)

    if anchor.get("hasVolume") and not any(s in label for s in STRUCTURE):
        c, s = anchor["volumeCenter"], anchor["volumeSize"]
        lo = tuple(c[i] - s[i] / 2 for i in range(3))
        hi = tuple(c[i] + s[i] / 2 for i in range(3))
    elif anchor.get("hasPlane"):
        x, y, w, h = anchor["planeRect"]
        if any(s in label for s in STRUCTURE):
            zlo, zhi = -wall_thickness, 0.0            # behind the plane: inner face exactly on the anchor
        else:
            t = next((v for k, v in PANEL_THICKNESS.items() if k in label), 0.01)
            zlo, zhi = 0.0, t                          # in front of the wall
        lo, hi = (x, y, zlo), (x + w, y + h, zhi)
    else:
        return None

    corners = box_corners(origin, ax, ay, az, lo, hi)
    faces = BOX_FACES if is_right_handed(ax, ay, az) else [f[::-1] for f in BOX_FACES]
    return corners, faces


def extra_box(entry):
    """Axis-aligned box {name, label, min:[x,y,z], max:[x,y,z]} in the room frame -> (corners, faces)."""
    lo, hi = entry["min"], entry["max"]
    corners = box_corners((0.0, 0.0, 0.0), (1, 0, 0), (0, 1, 0), (0, 0, 1), lo, hi)
    return corners, BOX_FACES


# ---------------------------------------------------------------- USD

def make_material(stage, path, rgb):
    mat = UsdShade.Material.Define(stage, path)
    sh = UsdShade.Shader.Define(stage, path + "/PreviewSurface")
    sh.CreateIdAttr("UsdPreviewSurface")
    sh.CreateInput("diffuseColor", Sdf.ValueTypeNames.Color3f).Set(Gf.Vec3f(*rgb))
    sh.CreateInput("roughness", Sdf.ValueTypeNames.Float).Set(0.8)
    mat.CreateSurfaceOutput().ConnectToSource(sh.ConnectableAPI(), "surface")
    return mat


def safe(name):
    return re.sub(r"[^A-Za-z0-9_]", "_", name)


def anchor_name(label, counts):
    """Prim name for an anchor, e.g. 'TABLE' -> 'Table_00' (counts is updated). Same names in every room model."""
    base = safe(label.split(",")[0].strip()).title().replace("_", "")
    n = counts.get(base, 0)
    counts[base] = n + 1
    return f"{base}_{n:02d}"


def named_boxes(anchors, wall_thickness=0.10):
    """[{name, label, category, min, max}] for every anchor: axis-aligned bounds in the room frame."""
    out, counts = [], {}
    for a in anchors:
        if any(s in a["labels"] for s in SKIP):
            continue
        geo = anchor_box(a, wall_thickness)
        if geo is None:
            continue
        corners = geo[0]
        out.append({"name": anchor_name(a["labels"], counts), "label": a["labels"], "category": category(a["labels"]),
                    "min": [min(c[i] for c in corners) for i in range(3)],
                    "max": [max(c[i] for c in corners) for i in range(3)]})
    return out


def build(anchors, out_path, wall_thickness, extras=()):
    stage = Usd.Stage.CreateNew(out_path)
    UsdGeom.SetStageUpAxis(stage, UsdGeom.Tokens.z)
    UsdGeom.SetStageMetersPerUnit(stage, 1.0)
    root = UsdGeom.Xform.Define(stage, "/Room")
    stage.SetDefaultPrim(root.GetPrim())

    mats = {k: make_material(stage, f"/Room/Looks/{k}", v) for k, v in COLORS.items()}
    groups = {"Structure": ("Floor", "Ceiling", "Wall"), "Openings": ("Door", "Window", "Art")}
    counts = {}
    built = []

    items = []
    for a in anchors:
        label = a["labels"]
        if any(s in label for s in SKIP):
            continue
        geo = anchor_box(a, wall_thickness)
        if geo is None:
            continue
        cat = category(label)
        group = next((g for g, cats in groups.items() if cat in cats), "Furniture")
        name = anchor_name(label, counts)
        items.append((group, name, label, a.get("name", ""), cat, geo))
    for e in extras:
        if e.get("label", "").upper() == "IGNORE":
            continue
        cat = category(e.get("label", "OTHER"))
        items.append(("Extra", safe(e["name"]), e.get("label", "OTHER"), "extra_boxes.json", cat, extra_box(e)))

    for group, name, label, source, cat, (corners, faces) in items:
        path = f"/Room/{group}/{name}"
        if not stage.GetPrimAtPath(f"/Room/{group}"):
            UsdGeom.Xform.Define(stage, f"/Room/{group}")

        mesh = UsdGeom.Mesh.Define(stage, path)
        mesh.CreatePointsAttr(Vt.Vec3fArray([Gf.Vec3f(*p) for p in corners]))
        mesh.CreateFaceVertexCountsAttr(Vt.IntArray([4] * len(faces)))
        mesh.CreateFaceVertexIndicesAttr(Vt.IntArray([i for f in faces for i in f]))
        mesh.CreateSubdivisionSchemeAttr(UsdGeom.Tokens.none)
        mesh.CreateDoubleSidedAttr(True)
        mesh.CreateExtentAttr(UsdGeom.Mesh.ComputeExtent(mesh.GetPointsAttr().Get()))
        prim = mesh.GetPrim()
        prim.CreateAttribute("mruk:label", Sdf.ValueTypeNames.String).Set(label)
        prim.CreateAttribute("mruk:anchorName", Sdf.ValueTypeNames.String).Set(source)
        UsdShade.MaterialBindingAPI.Apply(prim).Bind(mats[cat])
        built.append((path, label, corners))

    stage.GetRootLayer().Save()
    return built


# ---------------------------------------------------------------- main

def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--anchors", required=True, help="room_anchors_roomframe.json (or raw room_anchors.json + --transform)")
    p.add_argument("--transform", help="room_transform.json from `sim2real room convert`, to convert raw Quest anchors")
    p.add_argument("--out", required=True, help="output .usd / .usda")
    p.add_argument("--extra", help="JSON of extra axis-aligned boxes (room frame) for objects not labelled in Space Setup; "
                                   "see `sim2real room missing`")
    p.add_argument("--wall-thickness", type=float, default=0.10, help="slab thickness behind walls/floor/ceiling (m)")
    args = p.parse_args(argv)

    with open(args.anchors) as f:
        data = json.load(f)
    anchors = data["anchors"]
    in_room_frame = str(data.get("frame", "")).startswith("room frame")
    if args.transform:
        if in_room_frame:
            p.error("--anchors is already in the room frame; drop --transform")
        with open(args.transform) as f:
            T = json.load(f)["quest_to_room_matrix"]
        for a in anchors:
            apply_transform(a, T)
    elif not in_room_frame:
        print("[box_room] warning: anchors are in the Quest tracking frame (pass --transform to align)")

    out = os.path.abspath(args.out)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    if os.path.exists(out):
        os.remove(out)
    extras = []
    if args.extra:
        with open(args.extra) as f:
            extras = json.load(f)["boxes"]
    built = build(anchors, out, args.wall_thickness, extras)

    print(f"[box_room] wrote {out}  ({len(built)} prims)")
    for path, label, corners in built:
        mn = [min(c[i] for c in corners) for i in range(3)]
        mx = [max(c[i] for c in corners) for i in range(3)]
        print(f"  {path:<32} {label:<14} min {[round(v, 2) for v in mn]}  max {[round(v, 2) for v in mx]}")


if __name__ == "__main__":
    main()
