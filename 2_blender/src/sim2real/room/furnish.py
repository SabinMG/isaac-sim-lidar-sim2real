"""
sim2real room furnish: draft a furniture spec (furniture.json) for `sim2real room detailed`, using Claude + photos.

Who decides what:
  Claude (from photos)   object type (desk / open_shelf / chair ...), which way it faces, inner structure
                         (legs, drawer units, shelf compartments), sizes of parts the scan can't see,
                         and which measured boxes belong to which real object.
  The scan (this code)   position and outer size: every object linked to measured boxes (Quest anchors or
                         scan clusters) is fitted to the union of those boxes. Those values are tagged "scan";
                         values from Claude are tagged "claude" (photo estimates: replace with tape measurements).

Input:
  --anchors  room_anchors_roomframe.json
  --extra    extra_boxes.json (named clusters, from `sim2real photos identify`) or extra_boxes_draft.json
  --photos   folder of room photos
Output:
  --out      furniture.json (+ <out>.claude.json with Claude's raw answer)

Claude backend (--backend): `api` = Anthropic API key, `claude-code` = local Claude Code CLI login,
`auto` (default) = api if ANTHROPIC_API_KEY is set, else claude-code. --dry-run prints the prompt only.
"""

import argparse
import json
import os
import sys
from typing import List, Literal, Optional

from pydantic import BaseModel

from ..claude import add_backend_arg, ask, camel_name, list_photos, photo_blocks
from .box_room import named_boxes

ObjType = Literal["box", "desk", "open_shelf", "cabinet", "chair", "stool", "easel", "monitor", "radiator"]
Material = Literal["Wood", "White", "Black", "Cardboard", "Fabric", "Metal", "Screen", "Door", "Canvas", "Other"]


class Leg(BaseModel):
    x: float
    y: float
    size: float


class DrawerUnit(BaseModel):
    x: float
    y: float
    W: float
    D: float
    H: float


class FurnitureObject(BaseModel):
    name: str                         # CamelCase, e.g. "Desk", "OfficeChair"
    type: ObjType
    label: str                        # TABLE, CHAIR, STORAGE, SCREEN, DOOR_LEAF, OTHER ...
    material: Material
    sources: List[str]                # names of measured boxes this object occupies ([] if photo-only)
    yaw: float                        # degrees: 0 front faces -y, 90 +x, -90 -x, 180 +y
    pos_x: float                      # footprint centre (used only when sources is empty)
    pos_y: float
    W: Optional[float]
    D: Optional[float]
    H: Optional[float]
    z0: Optional[float]
    top_t: Optional[float]
    t: Optional[float]
    cols: Optional[int]
    rows: Optional[int]
    open_fraction: Optional[float]
    open_shelves: Optional[int]
    seat_h: Optional[float]
    seat_w: Optional[float]
    seat_d: Optional[float]
    back_top: Optional[float]
    back_w: Optional[float]
    back_t: Optional[float]
    base_r: Optional[float]
    arm_h: Optional[float]
    leg: Optional[float]
    mast_h: Optional[float]
    canvas_w: Optional[float]
    canvas_h: Optional[float]
    canvas_z: Optional[float]
    tilt: Optional[float]
    bottom_z: Optional[float]
    stand_z: Optional[float]
    legs: Optional[List[Leg]]
    drawer_units: Optional[List[DrawerUnit]]
    note: str                         # what it is, what was uncertain


class Recess(BaseModel):
    opening: str                      # opening name from the list, e.g. "WindowFrame_00"
    depth: float                      # metres behind the wall surface (photo estimate)
    back_label: Literal["WINDOW_FRAME", "WALL_FACE"]
    note: str


class IgnoredSource(BaseModel):
    source: str
    reason: str


class FurnitureSpec(BaseModel):
    objects: List[FurnitureObject]
    recesses: List[Recess]
    ignored_sources: List[IgnoredSource]
    notes: str


TYPE_PARAMS = {
    "box": ["W", "D", "H", "z0"],
    "desk": ["W", "D", "H", "top_t", "legs", "drawer_units"],
    "open_shelf": ["W", "D", "H", "t", "cols", "rows"],
    "cabinet": ["W", "D", "H", "t", "open_fraction", "open_shelves"],
    "chair": ["seat_h", "seat_w", "seat_d", "back_top", "back_w", "back_t", "base_r", "arm_h"],
    "stool": ["W", "D", "H", "top_t", "leg"],
    "easel": ["mast_h", "canvas_w", "canvas_h", "canvas_z", "tilt"],
    "monitor": ["W", "H", "bottom_z", "stand_z", "t"],
    "radiator": ["W", "H", "D", "z0"],
}
DEFAULTS = {"W": 0.5, "D": 0.5, "H": 0.75, "z0": 0.0, "top_t": 0.03, "t": 0.02, "cols": 2, "rows": 4,
            "open_fraction": 0.5, "open_shelves": 1, "seat_h": 0.5, "seat_w": 0.5, "seat_d": 0.48,
            "back_top": 1.25, "back_w": 0.48, "back_t": 0.08, "base_r": 0.33, "arm_h": 0.68, "leg": 0.035,
            "mast_h": 1.9, "canvas_w": 0.6, "canvas_h": 0.8, "canvas_z": 0.9, "tilt": 10, "bottom_z": 0.9,
            "stand_z": 0.75, "legs": [], "drawer_units": []}
FITS_FOOTPRINT = {"box", "desk", "open_shelf", "cabinet", "stool", "radiator"}

SYSTEM = """You turn photos of a real room plus measured boxes from a Quest 3 scan into a furniture specification
for a LiDAR simulation. Positions and outer sizes come from the measured boxes; your job is what the objects ARE
(type, facing direction, inner structure such as legs, drawer units and shelf compartments) and which measured
boxes belong to which real object. Prefer measured values over guesses. Estimate only what the scan cannot give,
say so in each object's note, and never invent objects you cannot see in the photos or the measured data.
`name` is a short CamelCase identifier without spaces (e.g. "Desk", "OfficeChair")."""

CATALOGUE = """Object types. Local frame: origin = centre of the footprint on the floor, the FRONT faces local -y,
local +x is right when looking at the front, z up. yaw (degrees) rotates the object about Z:
0 = front faces -y, 90 = faces +x, -90 = faces -x, 180 = faces +y. Furniture against a wall faces away from it.
- box: W (local x), D (local y), H, z0 (bottom height; 0 = on the floor). Any solid object.
- desk: W length, D depth, H = top surface height, top_t, legs [{x, y, size}] leg centres in local coords,
  drawer_units [{x, y, W, D, H}] units standing on the floor under the top (local coords of their centre).
- open_shelf: open cubby shelf (e.g. IKEA KALLAX): W, D, H, board thickness t, cols, rows.
- cabinet: W, D, H, t, open_fraction (left part open, right part has a door), open_shelves.
- chair: office chair: seat_h, seat_w, seat_d, back_top, back_w, back_t, base_r (star base radius), arm_h.
- stool: W, D, H, top_t, leg.
- easel: mast_h, canvas_w, canvas_h, canvas_z (canvas bottom height), tilt (lean back, degrees).
- monitor: panel W, H, bottom_z (panel bottom height), stand_z (surface it stands on), t.
- radiator: W, H, D, z0.
Set every field the type does not use to null.

Rules:
1. Put the names of the measured boxes an object occupies in `sources` (e.g. a desk made of Table_00 and
   Table_02). For axis-aligned objects (yaw a multiple of 90) the code fits position, W, D and height to the
   union of those boxes, so get yaw right. For a chair or easel the code only takes the position.
2. Every furniture anchor and every cluster must appear in exactly one object's `sources` or in
   `ignored_sources` with a reason (e.g. scan noise, part of another object).
3. Do NOT add walls, floor, ceiling, windows, door frames or wall art: they are built from the anchors.
   Add a door leaf only if a door is visible as an object (e.g. a closed door leaf in front of the opening).
4. `recesses`: for openings that are recessed into the wall in the photos (a window niche, a wall niche),
   give the opening name and the depth you estimate from the photos.
5. Things standing on furniture (monitors, printer, book stacks) are separate objects; use z0 / stand_z."""


def load_extra(path):
    if not path or not os.path.exists(path):
        return []
    with open(path) as f:
        return json.load(f)["boxes"]


def fmt_box(b):
    lo, hi = b["min"], b["max"]
    return (f"x {lo[0]:.2f}..{hi[0]:.2f}, y {lo[1]:.2f}..{hi[1]:.2f}, z {lo[2]:.2f}..{hi[2]:.2f} "
            f"(size {hi[0] - lo[0]:.2f} x {hi[1] - lo[1]:.2f} x {hi[2] - lo[2]:.2f} m)")


def build_prompt(anchor_boxes, extra):
    floor = next(b for b in anchor_boxes if b["category"] == "Floor")
    lines = [f"Room frame: metres, Z up. Floor spans x {floor['min'][0]:.2f}..{floor['max'][0]:.2f}, "
             f"y {floor['min'][1]:.2f}..{floor['max'][1]:.2f}; ceiling height "
             f"{next(b for b in anchor_boxes if b['category'] == 'Ceiling')['min'][2]:.2f} m.", "",
             "Walls (inner face on the room side of the slab):"]
    lines += [f"- {b['name']}: {fmt_box(b)}" for b in anchor_boxes if b["category"] == "Wall"]
    lines += ["", "Openings / wall panels (built automatically):"]
    lines += [f"- {b['name']} ({b['label']}): {fmt_box(b)}" for b in anchor_boxes
              if b["category"] in ("Door", "Window", "Art")]
    lines += ["", "Measured furniture boxes from Quest Space Setup (anchors, may be a few cm loose):"]
    lines += [f"- {b['name']} ({b['label']}): {fmt_box(b)}" for b in anchor_boxes
              if b["category"] in ("Furniture", "Screen")]
    lines += ["", "Measured scan clusters (scan geometry no anchor explains):"]
    lines += [f"- {e['name']} ({e.get('label', 'UNLABELLED')}{': ' + e['note'] if e.get('note') else ''}): {fmt_box(e)}"
              for e in extra if e.get("label", "").upper() != "IGNORE"]
    lines += ["", CATALOGUE, "", "Produce the furniture specification for this room."]
    return "\n".join(lines)


def tagged(v, src):
    return {"v": round(v, 3) if isinstance(v, float) else v, "src": src}


def to_spec(result, boxes_by_name, floor, meta, photos):
    """Claude's answer -> furniture.json dict; position/outer size fitted to the measured boxes."""
    objects, warnings = [], []
    for o in result.objects:
        found = [boxes_by_name[s] for s in o.sources if s in boxes_by_name]
        missing = [s for s in o.sources if s not in boxes_by_name]
        if missing:
            warnings.append(f"{o.name}: unknown sources {missing}")
        params, pos = {}, [tagged(o.pos_x, "claude"), tagged(o.pos_y, "claude")]
        for key in TYPE_PARAMS[o.type]:
            val = getattr(o, key)
            if key in ("legs", "drawer_units"):
                params[key] = [m.model_dump() for m in val] if val else []
            elif val is None:
                params[key] = tagged(DEFAULTS[key], "default")
            else:
                params[key] = tagged(val, "claude")

        if found:
            lo = [min(b["min"][i] for b in found) for i in range(3)]
            hi = [max(b["max"][i] for b in found) for i in range(3)]
            lo[0], lo[1] = max(lo[0], floor["min"][0]), max(lo[1], floor["min"][1])   # clamp to the room
            hi[0], hi[1] = min(hi[0], floor["max"][0]), min(hi[1], floor["max"][1])
            pos = [tagged((lo[0] + hi[0]) / 2, "scan"), tagged((lo[1] + hi[1]) / 2, "scan")]
            yaw = o.yaw % 360
            axis_aligned = min(yaw % 90, 90 - yaw % 90) < 1.0
            if o.type in FITS_FOOTPRINT and axis_aligned:
                dx, dy = hi[0] - lo[0], hi[1] - lo[1]
                w, d = (dx, dy) if round(yaw / 90) % 2 == 0 else (dy, dx)
                params["W"], params["D"] = tagged(w, "scan"), tagged(d, "scan")
            if o.type in ("box", "radiator"):
                z0 = 0.0 if lo[2] < 0.05 else lo[2]
                params["z0"], params["H"] = tagged(z0, "scan"), tagged(hi[2] - z0, "scan")
            elif o.type in ("desk", "open_shelf", "cabinet", "stool"):
                params["H"] = tagged(hi[2], "scan")
            elif o.type == "chair":
                params["back_top"] = tagged(hi[2], "scan")
        elif o.sources:
            warnings.append(f"{o.name}: none of its sources were found, using Claude's position")

        objects.append({"name": camel_name(o.name), "type": o.type, "material": o.material, "label": o.label,
                        "note": o.note, "sources": o.sources, "pos": pos, "yaw": tagged(o.yaw, "claude"),
                        "params": params})

    covered = {s for o in result.objects for s in o.sources} | {i.source for i in result.ignored_sources}
    uncovered = [n for n, b in boxes_by_name.items() if b.get("kind") == "furniture" and n not in covered]
    if uncovered:
        warnings.append(f"measured boxes not used by any object: {uncovered}")

    spec = {
        "generated_by": f"sim2real room furnish ({meta['model']} via {meta.get('backend', 'api')}, id {meta['request_id']})",
        "photos": photos,
        "conventions": "pos = footprint centre on the floor; yaw 0 front faces -y, 90 +x, -90 -x, 180 +y.",
        "src_legend": {"scan": "fitted to measured Quest boxes (anchors / scan clusters)",
                       "claude": "estimated by Claude from photos: REPLACE WITH TAPE",
                       "default": "builder default, not estimated", "tape": "tape measure"},
        "recesses": [{"opening": r.opening, "depth": tagged(r.depth, "claude"), "back_label": r.back_label,
                      "note": r.note} for r in result.recesses],
        "objects": objects,
        "ignored_sources": [i.model_dump() for i in result.ignored_sources],
        "notes": result.notes,
        "warnings": warnings,
    }
    return spec, warnings


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--anchors", required=True, help="room_anchors_roomframe.json")
    p.add_argument("--extra", help="extra_boxes.json (named clusters) or extra_boxes_draft.json")
    p.add_argument("--photos", required=True, help="folder with room photos")
    p.add_argument("--out", required=True, help="furniture.json to write")
    p.add_argument("--max-photos", type=int, default=8)
    p.add_argument("--dry-run", action="store_true", help="print the prompt; no API call")
    p.add_argument("--context", default="", help="facts Claude can't see in the photos, e.g. "
                   "\"the door was closed during the scan; the blind was down\"")
    add_backend_arg(p)
    args = p.parse_args(argv)

    with open(args.anchors) as f:
        anchor_boxes = named_boxes(json.load(f)["anchors"])
    extra = load_extra(args.extra)
    boxes_by_name = {b["name"]: {**b, "kind": "furniture" if b["category"] in ("Furniture", "Screen") else "room"}
                     for b in anchor_boxes}
    boxes_by_name.update({e["name"]: {**e, "kind": "furniture"} for e in extra
                          if e.get("label", "").upper() != "IGNORE"})
    floor = next(b for b in anchor_boxes if b["category"] == "Floor")

    photos = list_photos(args.photos, args.max_photos)
    prompt = build_prompt(anchor_boxes, extra)
    if args.context:
        prompt += f"\n\nFacts from the person who scanned the room (trust these): {args.context}"
    if args.dry_run:
        print(SYSTEM + "\n\n" + prompt)
        return 0

    content = photo_blocks(photos, "furnish") + [{"type": "text", "text": prompt}]
    result, meta = ask(SYSTEM, content, FurnitureSpec, max_tokens=32000, backend=args.backend)
    spec, warnings = to_spec(result, boxes_by_name, floor, meta, [os.path.basename(x) for x in photos])

    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w") as f:
        json.dump(spec, f, indent=2)
    with open(os.path.splitext(args.out)[0] + ".claude.json", "w") as f:
        json.dump({**meta, "result": result.model_dump()}, f, indent=2)

    for o in spec["objects"]:
        print(f"[furnish] {o['name']:<18} {o['type']:<10} sources {o['sources']}")
    for w in warnings:
        print(f"[furnish] warning: {w}")
    print(f"[furnish] wrote {args.out}  ({len(spec['objects'])} objects, {len(spec['recesses'])} recesses)")
    return 0
