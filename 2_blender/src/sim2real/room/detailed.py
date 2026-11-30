"""
sim2real room detailed: build a detailed room USD from Quest anchors plus a furniture spec.

  structure  : floor, ceiling and walls from the Quest anchors (exact planes, as in `sim2real room box`)
  recesses   : window / niche openings cut into the walls, with reveals and a back surface (depth from spec)
  furniture  : parametric objects made of parts (desk = top + legs + drawer unit, open shelf = panels, chair = ...)
               defined in a per-room JSON spec (see 2_blender/rooms/<room>/furniture.json)

Every dimension in the spec carries a "src" tag (scan / anchor / photo / tape / catalogue) so estimates stay
visible; replace them with tape measurements and rebuild.

Requires only pxr (Isaac Sim python, `pip install usd-core`, or Blender's bundled python).

Run:
    sim2real room detailed \
        --anchors data/room_model/room_anchors_roomframe.json \
        --spec 2_blender/rooms/home_office/furniture.json \
        --out data/room_model/detailed_room.usda

Frame: metres, right-handed, Z-up, the room frame of `sim2real room convert` (floor corner at origin).
Object local frame (furniture): origin = centre of the footprint on the floor, local -y = FRONT,
local +x = right when looking at the front, z up. "yaw" (deg) rotates the object about Z:
  yaw 0 -> front faces -y,  90 -> faces +x,  -90 -> faces -x,  180 -> faces +y.
"""

import argparse
import json
import math
import os

from pxr import Gf, Sdf, Usd, UsdGeom, UsdShade, Vt

from .box_room import BOX_FACES, anchor_box, category, safe

COLORS = {
    "Floor": (0.45, 0.40, 0.35), "Ceiling": (0.92, 0.92, 0.92), "Wall": (0.85, 0.85, 0.83),
    "Wood": (0.62, 0.45, 0.28), "White": (0.90, 0.90, 0.88), "Black": (0.08, 0.08, 0.08),
    "Cardboard": (0.65, 0.50, 0.32), "Fabric": (0.15, 0.15, 0.16), "Metal": (0.55, 0.56, 0.58),
    "Screen": (0.03, 0.03, 0.03), "Door": (0.60, 0.42, 0.25), "Blind": (0.88, 0.88, 0.85),
    "Art": (0.70, 0.30, 0.30), "Window": (0.88, 0.88, 0.85), "Canvas": (0.95, 0.95, 0.92), "Other": (0.6, 0.6, 0.6),
}
STRUCT_LABELS = ("FLOOR", "CEILING", "WALL_FACE")


# ---------------------------------------------------------------- small vector helpers

def v(x): return x["v"] if isinstance(x, dict) else x     # spec values may be {"v": 0.75, "src": "scan"}


def rot_z(deg):
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return ((c, -s, 0.0), (s, c, 0.0), (0.0, 0.0, 1.0))


def rot_x(deg):
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return ((1.0, 0.0, 0.0), (0.0, c, -s), (0.0, s, c))


def mat_mul(A, B): return tuple(tuple(sum(A[i][k] * B[k][j] for k in range(3)) for j in range(3)) for i in range(3))
def mat_vec(A, p): return tuple(sum(A[i][k] * p[k] for k in range(3)) for i in range(3))
def vadd(a, b): return tuple(x + y for x, y in zip(a, b))


# ---------------------------------------------------------------- parts: oriented boxes

def part(center, size, tilt_x=0.0, yaw=0.0):
    """Box part in object-local coordinates. tilt_x tilts about local X (e.g. a leaning canvas)."""
    return {"c": tuple(center), "s": tuple(size), "R": mat_mul(rot_z(yaw), rot_x(tilt_x))}


def aabb_part(lo, hi):
    return part([(a + b) / 2 for a, b in zip(lo, hi)], [b - a for a, b in zip(lo, hi)])


def part_corners(p, obj_R=None, obj_t=(0, 0, 0)):
    """8 corners (index i + 2j + 4k, matching BOX_FACES) in room coordinates."""
    out = []
    for k in (-0.5, 0.5):
        for j in (-0.5, 0.5):
            for i in (-0.5, 0.5):
                q = vadd(p["c"], mat_vec(p["R"], (i * p["s"][0], j * p["s"][1], k * p["s"][2])))
                if obj_R is not None:
                    q = vadd(mat_vec(obj_R, q), obj_t)
                out.append(q)
    return out


# ---------------------------------------------------------------- furniture builders (local frame)

def b_box(p):
    W, D, H = v(p["W"]), v(p["D"]), v(p["H"])
    z0 = v(p.get("z0", 0.0))
    return [part((0, 0, z0 + H / 2), (W, D, H))]


def b_desk(p):
    W, D, H, t = v(p["W"]), v(p["D"]), v(p["H"]), v(p["top_t"])
    parts = [part((0, 0, H - t / 2), (W, D, t))]
    for leg in p.get("legs", []):
        s = v(leg["size"])
        parts.append(part((v(leg["x"]), v(leg["y"]), (H - t) / 2), (s, s, H - t)))
    for du in p.get("drawer_units", []):
        w, d, h = v(du["W"]), v(du["D"]), v(du["H"])
        parts.append(part((v(du["x"]), v(du["y"]), h / 2), (w, d, h)))
    return parts


def b_open_shelf(p):
    """Open cubby shelf (e.g. KALLAX): outer panels + dividers, optional back."""
    W, D, H, t = v(p["W"]), v(p["D"]), v(p["H"]), v(p["t"])
    cols, rows = int(v(p["cols"])), int(v(p["rows"]))
    parts = [
        part((-W / 2 + t / 2, 0, H / 2), (t, D, H)), part((W / 2 - t / 2, 0, H / 2), (t, D, H)),
        part((0, 0, t / 2), (W - 2 * t, D, t)), part((0, 0, H - t / 2), (W - 2 * t, D, t)),
    ]
    inner_w, inner_h = W - 2 * t, H - 2 * t
    for c in range(1, cols):
        x = -W / 2 + t + c * inner_w / cols
        parts.append(part((x, 0, H / 2), (t * 0.5, D, inner_h)))
    for r in range(1, rows):
        z = t + r * inner_h / rows
        parts.append(part((0, 0, z), (inner_w, D, t * 0.5)))
    if p.get("back"):
        parts.append(part((0, D / 2 - 0.005, H / 2), (W, 0.01, H)))
    return parts


def b_cabinet(p):
    """Carcass with an open section (with shelves) and a closed section (door)."""
    W, D, H, t = v(p["W"]), v(p["D"]), v(p["H"]), v(p["t"])
    split = v(p.get("open_fraction", 0.5))          # left part (local -x) is open
    n_shelves = int(v(p.get("open_shelves", 1)))
    xs = -W / 2 + split * W
    parts = [
        part((-W / 2 + t / 2, 0, H / 2), (t, D, H)), part((W / 2 - t / 2, 0, H / 2), (t, D, H)),
        part((0, 0, t / 2), (W, D, t)), part((0, 0, H - t / 2), (W, D, t)),
        part((0, D / 2 - t / 2, H / 2), (W, t, H)),                       # back
        part((xs, 0, H / 2), (t, D, H)),                                   # divider
        part(((xs + W / 2) / 2, -D / 2 + t / 2, H / 2), (W / 2 - xs, t, H - 2 * t)),  # door (right section)
    ]
    for i in range(1, n_shelves + 1):
        z = t + i * (H - 2 * t) / (n_shelves + 1)
        parts.append(part(((-W / 2 + xs) / 2, 0, z), (xs + W / 2 - t, D - t, t)))
    return parts


def b_chair(p):
    """Office chair: 5-star base, gas column, seat, backrest, optional armrests."""
    sh, sw, sd = v(p["seat_h"]), v(p["seat_w"]), v(p["seat_d"])
    bt, bw, bth = v(p["back_top"]), v(p["back_w"]), v(p["back_t"])
    r = v(p["base_r"])
    parts = []
    for k in range(5):                                        # base spokes
        a = 90 + k * 72
        parts.append(part((r / 2 * math.cos(math.radians(a)), r / 2 * math.sin(math.radians(a)), 0.06),
                          (r, 0.05, 0.04), yaw=a))
    parts.append(part((0, 0, (sh - 0.08) / 2 + 0.04), (0.05, 0.05, sh - 0.12)))   # column
    parts.append(part((0, 0, sh - 0.04), (sw, sd, 0.08)))                         # seat
    back_h = bt - sh - 0.05
    parts.append(part((0, sd / 2 - bth / 2 + 0.02, sh + 0.05 + back_h / 2), (bw, bth, back_h), tilt_x=-8))
    if p.get("armrests", True):
        ah = v(p.get("arm_h", sh + 0.22))
        for sx in (-1, 1):
            parts.append(part((sx * (sw / 2 + 0.03), 0, ah), (0.06, sd * 0.6, 0.04)))
            parts.append(part((sx * (sw / 2 + 0.03), 0.05, (sh + ah) / 2), (0.03, 0.04, ah - sh)))
    return parts


def b_stool(p):
    W, D, H, t, l = v(p["W"]), v(p["D"]), v(p["H"]), v(p["top_t"]), v(p["leg"])
    parts = [part((0, 0, H - t / 2), (W, D, t))]
    for sx in (-1, 1):
        for sy in (-1, 1):
            parts.append(part((sx * (W / 2 - l), sy * (D / 2 - l), (H - t) / 2), (l, l, H - t)))
    return parts


def b_easel(p):
    """Studio easel: mast + two front legs + tray + leaning canvas (front = local -y)."""
    mh, cw, ch, cz, tilt = v(p["mast_h"]), v(p["canvas_w"]), v(p["canvas_h"]), v(p["canvas_z"]), v(p["tilt"])
    parts = [part((0, 0.10, mh / 2), (0.04, 0.04, mh), tilt_x=-tilt)]           # mast, leans back
    for sx in (-1, 1):
        parts.append(part((sx * 0.25, 0.0, 0.70), (0.03, 0.03, 1.45), tilt_x=-tilt, yaw=0))
    parts.append(part((0, -0.08, cz - 0.04), (cw * 0.8, 0.10, 0.03)))           # tray
    parts.append(part((0, -0.06, cz + ch / 2), (cw, 0.03, ch), tilt_x=-tilt))  # canvas
    return parts


def b_monitor(p):
    W, H, bz, t = v(p["W"]), v(p["H"]), v(p["bottom_z"]), v(p.get("t", 0.05))
    base = v(p["stand_z"])
    return [
        part((0, 0, bz + H / 2), (W, t, H)),                                   # panel
        part((0, 0.06, (base + bz) / 2 + 0.05), (0.05, 0.04, bz - base + 0.10)),  # neck
        part((0, 0.04, base + 0.01), (0.25, 0.20, 0.02)),                      # foot
    ]


def b_radiator(p):
    W, H, D, z0 = v(p["W"]), v(p["H"]), v(p["D"]), v(p["z0"])
    return [part((0, 0, z0 + H / 2), (W, D, H))]


BUILDERS = {"box": b_box, "desk": b_desk, "open_shelf": b_open_shelf, "cabinet": b_cabinet,
            "chair": b_chair, "stool": b_stool, "easel": b_easel, "monitor": b_monitor, "radiator": b_radiator}


# ---------------------------------------------------------------- structure + recesses (room frame, AABBs)

def aabb_of(corners):
    return ([min(c[i] for c in corners) for i in range(3)], [max(c[i] for c in corners) for i in range(3)])


def subtract_aabb(lo, hi, clo, chi):
    """Remove box [clo,chi] from box [lo,hi]; returns up to 6 AABBs covering the remainder."""
    if any(chi[i] <= lo[i] or clo[i] >= hi[i] for i in range(3)):
        return [(lo, hi)]
    out, lo, hi = [], list(lo), list(hi)
    for ax in range(3):
        if clo[ax] > lo[ax]:
            a, b = list(lo), list(hi); b[ax] = clo[ax]; out.append((a, b)); lo[ax] = clo[ax]
        if chi[ax] < hi[ax]:
            a, b = list(lo), list(hi); a[ax] = chi[ax]; out.append((a, b)); hi[ax] = chi[ax]
    return out


def apply_recess(struct, openings, rec, room_center, wall_t):
    """Cut an opening (window/niche) into the wall behind it and add reveals + back surface."""
    name = rec["opening"]
    if name not in openings:
        raise KeyError(f"recess: opening {name} not found (have {sorted(openings)})")
    lo, hi, label = openings[name]
    ax = min(range(3), key=lambda i: hi[i] - lo[i])               # thin axis = wall normal axis
    side = 1 if room_center[ax] > lo[ax] else -1                  # +1: room is on the + side of the wall
    plane = lo[ax] if side == 1 else hi[ax]
    depth = v(rec["depth"])
    t = wall_t

    clo, chi = list(lo), list(hi)                                 # cut-out volume (through the wall slab)
    clo[ax], chi[ax] = (plane - depth - t - 0.01, plane + 0.001) if side == 1 else (plane - 0.001, plane + depth + t + 0.01)
    for wname in list(struct):
        if not wname.startswith("Wall"):
            continue
        slo, shi, lab = struct.pop(wname)
        pieces = subtract_aabb(slo, shi, clo, chi)
        for i, (a, b) in enumerate(pieces):
            struct[wname if len(pieces) == 1 else f"{wname}_{i}"] = (a, b, lab)

    back = plane - side * depth                                  # recess back plane
    u = [i for i in range(3) if i != ax]
    parts = {}
    # back surface of the recess
    blo, bhi = list(lo), list(hi)
    blo[ax], bhi[ax] = sorted((back, back - side * t))
    # the opening's own surface (window blind, niche back wall) sits at the back of the recess
    parts[f"{name}_Back"] = (blo, bhi, rec.get("back_label", label))
    # reveals: the four sides of the recess (skip a side that sits on the floor)
    for k in u:
        for end in (0, 1):
            rlo, rhi = list(lo), list(hi)
            rlo[ax], rhi[ax] = sorted((plane, back - side * t))
            if end == 0:
                if k == 2 and lo[2] <= 0.001:
                    continue
                rlo[k], rhi[k] = lo[k] - t, lo[k]
            else:
                rlo[k], rhi[k] = hi[k], hi[k] + t
            parts[f"{name}_Reveal{'XYZ'[k]}{end}"] = (rlo, rhi, "WALL_FACE")
    del openings[name]                                            # replaced by the back surface
    return parts


# ---------------------------------------------------------------- USD writing

def make_material(stage, path, rgb):
    mat = UsdShade.Material.Define(stage, path)
    sh = UsdShade.Shader.Define(stage, path + "/PreviewSurface")
    sh.CreateIdAttr("UsdPreviewSurface")
    sh.CreateInput("diffuseColor", Sdf.ValueTypeNames.Color3f).Set(Gf.Vec3f(*rgb))
    sh.CreateInput("roughness", Sdf.ValueTypeNames.Float).Set(0.8)
    mat.CreateSurfaceOutput().ConnectToSource(sh.ConnectableAPI(), "surface")
    return mat


def write_mesh(stage, path, corner_sets, label, mat):
    pts, counts, idx = [], [], []
    for corners in corner_sets:
        base = len(pts)
        pts += corners
        for f in BOX_FACES:
            counts.append(4)
            idx += [base + i for i in f]
    mesh = UsdGeom.Mesh.Define(stage, path)
    mesh.CreatePointsAttr(Vt.Vec3fArray([Gf.Vec3f(*p) for p in pts]))
    mesh.CreateFaceVertexCountsAttr(Vt.IntArray(counts))
    mesh.CreateFaceVertexIndicesAttr(Vt.IntArray(idx))
    mesh.CreateSubdivisionSchemeAttr(UsdGeom.Tokens.none)
    mesh.CreateDoubleSidedAttr(True)
    mesh.CreateExtentAttr(UsdGeom.Mesh.ComputeExtent(mesh.GetPointsAttr().Get()))
    prim = mesh.GetPrim()
    prim.CreateAttribute("room:label", Sdf.ValueTypeNames.String).Set(label)
    UsdShade.MaterialBindingAPI.Apply(prim).Bind(mat)
    return prim


def box_from_aabb(lo, hi):
    return part_corners(aabb_part(lo, hi))


# ---------------------------------------------------------------- main

def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--anchors", required=True, help="room_anchors_roomframe.json from `sim2real room convert`")
    ap.add_argument("--spec", required=True, help="furniture spec JSON (2_blender/rooms/<room>/furniture.json)")
    ap.add_argument("--out", required=True, help="output .usd / .usda")
    ap.add_argument("--wall-thickness", type=float, default=0.10)
    args = ap.parse_args(argv)

    with open(args.anchors) as f:
        anchors = json.load(f)["anchors"]
    with open(args.spec) as f:
        spec = json.load(f)
    t = args.wall_thickness

    # Structure + openings from anchors (anchor furniture is replaced by the spec).
    struct, openings, counts = {}, {}, {}
    for a in anchors:
        label = a["labels"]
        if "GLOBAL_MESH" in label:
            continue
        cat = category(label)
        if cat not in ("Floor", "Ceiling", "Wall", "Door", "Window", "Art"):
            continue
        geo = anchor_box(a, t)
        if geo is None:
            continue
        base = safe(label.split(",")[0].strip()).title().replace("_", "")
        n = counts.get(base, 0); counts[base] = n + 1
        lo, hi = aabb_of(geo[0])
        (struct if cat in ("Floor", "Ceiling", "Wall") else openings)[f"{base}_{n:02d}"] = (lo, hi, label)

    flo, fhi, _ = struct["Floor_00"]
    room_center = [(flo[i] + fhi[i]) / 2 for i in range(3)]

    recess_parts = {}
    for rec in spec.get("recesses", []):
        recess_parts.update(apply_recess(struct, openings, rec, room_center, t))

    out = os.path.abspath(args.out)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    if os.path.exists(out):
        os.remove(out)
    stage = Usd.Stage.CreateNew(out)
    UsdGeom.SetStageUpAxis(stage, UsdGeom.Tokens.z)
    UsdGeom.SetStageMetersPerUnit(stage, 1.0)
    root = UsdGeom.Xform.Define(stage, "/Room")
    stage.SetDefaultPrim(root.GetPrim())
    for g in ("Structure", "Openings", "Furniture"):
        UsdGeom.Xform.Define(stage, f"/Room/{g}")
    mats = {k: make_material(stage, f"/Room/Looks/{k}", c) for k, c in COLORS.items()}

    n_prims = 0
    for name, (lo, hi, label) in {**struct, **recess_parts}.items():
        cat = category(label)
        write_mesh(stage, f"/Room/Structure/{safe(name)}", [box_from_aabb(lo, hi)], label, mats.get(cat, mats["Wall"]))
        n_prims += 1
    for name, (lo, hi, label) in openings.items():
        cat = category(label)
        write_mesh(stage, f"/Room/Openings/{safe(name)}", [box_from_aabb(lo, hi)], label, mats.get(cat, mats["Other"]))
        n_prims += 1

    summary = []
    for obj in spec["objects"]:
        typ = obj["type"]
        parts = BUILDERS[typ](obj["params"])
        pos = (v(obj["pos"][0]), v(obj["pos"][1]), 0.0)
        R = rot_z(v(obj.get("yaw", 0.0)))
        corner_sets = [part_corners(p, R, pos) for p in parts]
        mat = mats.get(obj.get("material", "Other"), mats["Other"])
        write_mesh(stage, f"/Room/Furniture/{safe(obj['name'])}", corner_sets, obj.get("label", typ.upper()), mat)
        lo, hi = aabb_of([c for cs in corner_sets for c in cs])
        summary.append((obj["name"], typ, len(parts), lo, hi))
        n_prims += 1

    stage.GetRootLayer().Save()
    print(f"[detailed_room] wrote {out}  ({n_prims} prims)")
    for name, typ, n, lo, hi in summary:
        print(f"  {name:<16} {typ:<11} {n:2d} parts  min {[round(x, 2) for x in lo]}  max {[round(x, 2) for x in hi]}")


if __name__ == "__main__":
    main()
