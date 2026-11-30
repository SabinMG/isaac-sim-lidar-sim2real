"""
sim2real room pipeline: Quest export -> all room models in one go.

    sim2real room pipeline --capture data/room_capture/room_<timestamp> \
        [--spec 2_blender/rooms/<room>/furniture.json] [--out data/room_model]

Writes to --out:
  room.usd (+ room_transform.json, room_anchors_roomframe.json)   cleaned + aligned Quest mesh
  box_room.usda            anchors as boxes (+ extra_boxes.json if present in --out)
  extra_boxes_draft.json   objects in the scan but missing from the box room
  detailed_room.usda       parametric furniture (only with --spec)
"""

import argparse
import os
import sys

from . import box_room, convert, detailed, missing


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--capture", required=True, help="Quest export folder with room_mesh.obj + room_anchors.json")
    p.add_argument("--spec", help="furniture spec JSON for the detailed room")
    p.add_argument("--out", default="data/room_model", help="output folder (default data/room_model)")
    p.add_argument("--blender", help="path to Blender (default: $BLENDER, PATH, or /Applications)")
    args = p.parse_args(argv)

    obj = os.path.join(args.capture, "room_mesh.obj")
    if not os.path.exists(obj):
        sys.exit(f"No room_mesh.obj in {args.capture}")
    out = args.out
    os.makedirs(out, exist_ok=True)

    print("== 1/4 scanned mesh -> room.usd (aligned, cleaned)")
    if convert.run(["--obj", obj, "--out", os.path.join(out, "room.usd")], args.blender) != 0:
        return 1

    print("== 2/4 anchors -> box_room.usda")
    box_args = ["--anchors", os.path.join(out, "room_anchors_roomframe.json"),
                "--out", os.path.join(out, "box_room.usda")]
    extra = os.path.join(out, "extra_boxes.json")
    if os.path.exists(extra):
        box_args += ["--extra", extra]
    box_room.main(box_args)

    print("== 3/4 objects missing from the box room -> extra_boxes_draft.json")
    missing.main(["--mesh", os.path.join(out, "room.usd"), "--boxes", os.path.join(out, "box_room.usda"),
                  "--out", os.path.join(out, "extra_boxes_draft.json")])

    if args.spec:
        print("== 4/4 furniture spec -> detailed_room.usda")
        detailed.main(["--anchors", os.path.join(out, "room_anchors_roomframe.json"), "--spec", args.spec,
                       "--out", os.path.join(out, "detailed_room.usda")])
    else:
        print("== 4/4 skipped (no --spec)")
    print(f"done -> {out}/")
    return 0
