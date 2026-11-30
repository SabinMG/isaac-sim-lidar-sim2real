"""
sim2real photos identify: ask Claude what the "missing" scan clusters are, using photos of the room.

Input:
  --photos   folder of room photos (e.g. from `sim2real photos fetch`)
  --anchors  room_anchors_roomframe.json (walls, windows, doors, labelled furniture; room frame)
  --draft    extra_boxes_draft.json from `sim2real room missing` (unlabelled clusters with positions/sizes)
Output:
  --out      extra_boxes.json for `sim2real room box --extra` (same boxes, now named + labelled)
             plus <out>.claude.json with Claude's full answer (descriptions, confidence, notes)

Claude only NAMES the clusters. Positions and sizes stay exactly as measured by the scan.
Review the output before using it: low-confidence entries are marked in their "note".

Claude backend (--backend): `api` = Anthropic API key (ANTHROPIC_API_KEY, billed per request),
`claude-code` = the local Claude Code CLI login, `auto` (default) = api if a key is set, else claude-code.
--dry-run shows what would be sent without calling Claude.
"""

import argparse
import json
import os
import sys
from typing import List, Literal

from pydantic import BaseModel

from ..claude import add_backend_arg, ask, camel_name, list_photos, photo_blocks

Label = Literal["TABLE", "CHAIR", "STORAGE", "SCREEN", "BED", "COUCH", "LAMP", "PLANT",
                "DOOR_LEAF", "RADIATOR", "OTHER", "IGNORE"]


class ClusterIdentification(BaseModel):
    cluster: str                                    # cluster name from the draft, e.g. "Cluster_00"
    name: str                                       # short CamelCase identifier, e.g. "OfficeChair" (no spaces)
    label: Label                                    # IGNORE = scan noise / not a real object
    description: str                                # what it is and where it is in the photos
    confidence: Literal["high", "medium", "low"]


class RoomIdentification(BaseModel):
    clusters: List[ClusterIdentification]
    unmodelled_objects: List[str]                   # objects visible in photos but in no cluster/anchor
    notes: str                                      # uncertainties, contradictions between photos and data


SYSTEM = """You help build a digital twin of a real room for a LiDAR simulation.
A Quest 3 headset scanned the room. Labelled furniture comes from the headset's Space Setup; the remaining
"clusters" are parts of the scanned mesh that no labelled object explains. Using the photos, say what real
object each cluster is. Be honest about uncertainty: use confidence "low" when the photos don't clearly show
it, and label IGNORE only for clusters that look like scan noise. Never invent measurements: positions and
sizes come from the scan and are given to you. `name` is a short CamelCase identifier without spaces
(e.g. "OfficeChair", "CardboardBox"); put details in `description`."""


def describe_room(anchors_json):
    """Short text description of the room frame from the anchors (room-frame JSON)."""
    with open(anchors_json) as f:
        anchors = json.load(f)["anchors"]
    lines = ["Room frame: metres, Z up, x/y on the floor. Origin = one floor corner."]
    for a in anchors:
        label = a["labels"]
        if "GLOBAL_MESH" in label:
            continue
        x, y, z = (round(v, 2) for v in a["position"])
        size = ""
        if a.get("hasVolume"):
            size = "volume " + " x ".join(f"{v:.2f}" for v in a["volumeSize"]) + " m"
        elif a.get("hasPlane"):
            size = f"plane {a['planeRect'][2]:.2f} x {a['planeRect'][3]:.2f} m"
        lines.append(f"- {label}: centre ({x}, {y}, {z}), {size}")
    return "\n".join(lines)


def describe_clusters(draft_json):
    with open(draft_json) as f:
        boxes = json.load(f)["boxes"]
    lines = []
    for b in boxes:
        lo, hi = b["min"], b["max"]
        size = [round(h - l, 2) for l, h in zip(lo, hi)]
        lines.append(f"- {b['name']}: x {lo[0]:.2f}..{hi[0]:.2f}, y {lo[1]:.2f}..{hi[1]:.2f}, "
                     f"z {lo[2]:.2f}..{hi[2]:.2f} (size {size[0]} x {size[1]} x {size[2]} m, {b['points']} scan vertices)")
    return boxes, "\n".join(lines)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--photos", required=True, help="folder with room photos")
    p.add_argument("--anchors", required=True, help="room_anchors_roomframe.json")
    p.add_argument("--draft", required=True, help="extra_boxes_draft.json from `sim2real room missing`")
    p.add_argument("--out", required=True, help="extra_boxes.json to write")
    p.add_argument("--max-photos", type=int, default=8, help="send at most this many photos (default 8)")
    p.add_argument("--dry-run", action="store_true", help="show what would be sent; no API call")
    p.add_argument("--context", default="", help="facts Claude can't see in the photos, e.g. "
                   "\"the door was closed during the scan; the blind was down\"")
    add_backend_arg(p)
    args = p.parse_args(argv)

    photos = list_photos(args.photos, args.max_photos)
    boxes, cluster_text = describe_clusters(args.draft)
    if not boxes:
        sys.exit(f"No clusters in {args.draft}: nothing to identify")

    content = photo_blocks(photos, "identify")
    prompt = (f"{describe_room(args.anchors)}\n\nUnexplained scan clusters (axis-aligned bounds in the room frame):\n"
              f"{cluster_text}\n\nIdentify every cluster using the photos. Also list objects you can see in the "
              f"photos that are in no cluster and no labelled anchor.")
    if args.context:
        prompt += f"\n\nFacts from the person who scanned the room (trust these): {args.context}"
    content.append({"type": "text", "text": prompt})

    if args.dry_run:
        print("[identify] --dry-run: prompt that would be sent with the photos:\n")
        print(SYSTEM + "\n\n" + prompt)
        return 0

    result, meta = ask(SYSTEM, content, RoomIdentification, backend=args.backend)

    by_cluster = {c.cluster: c for c in result.clusters}
    out_boxes = []
    for b in boxes:
        c = by_cluster.get(b["name"])
        if c is None:
            out_boxes.append({**b, "note": "not identified by Claude, check by hand"})
            continue
        name = camel_name(c.name)
        out_boxes.append({"name": name, "label": c.label, "min": b["min"], "max": b["max"],
                          "note": f"[{c.confidence} confidence, Claude] {c.description} ({b['name']})"})
        print(f"[identify] {b['name']:<11} -> {name:<22} {c.label:<9} {c.confidence:<6} {c.description}")

    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w") as f:
        json.dump({"frame": "room frame (same as room.usd / box_room.usda)",
                   "source": f"{args.draft} + {len(photos)} photos, named by {meta['model']} ({meta['backend']})",
                   "boxes": out_boxes}, f, indent=2)
    with open(os.path.splitext(args.out)[0] + ".claude.json", "w") as f:
        json.dump({**meta, "photos": [os.path.basename(p) for p in photos],
                   "result": result.model_dump()}, f, indent=2)
    if result.unmodelled_objects:
        print("[identify] visible in photos but not modelled:", "; ".join(result.unmodelled_objects))
    if result.notes:
        print("[identify] notes:", result.notes)
    print(f"[identify] wrote {args.out}")
    return 0
