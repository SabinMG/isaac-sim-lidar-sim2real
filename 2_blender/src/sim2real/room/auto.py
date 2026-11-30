"""
sim2real room auto: a new room, end to end, no manual steps.

    sim2real room auto --room bedroom --capture latest --photos data/photos/bedroom

  1. convert   Quest mesh -> aligned, cleaned room.usd                              (Blender)
  2. box       Quest anchors -> boxes; 3. missing: scan clusters no anchor explains
  4. identify  Claude names the clusters from the photos -> extra_boxes.json         (Claude API)
  5. box       box_room.usda with the named clusters
  6. furnish   Claude drafts the furniture spec; positions/sizes fitted to the scan  (Claude API)
  7. detailed  detailed_room.usda from the spec
  8. check     every model vs the scan -> check.json

Outputs go to data/room_model/<room>/; the furniture spec to 2_blender/rooms/<room>/furniture.json.
Re-running reuses existing Claude results (no extra cost) and never overwrites a furniture spec, so you can
edit it (tape measurements!) and re-run. --redo-claude asks Claude again (the new spec is written next to
yours as furniture.generated.json). --backend api|claude-code|auto picks how Claude is reached (API key or local Claude Code login).
--no-claude skips steps 4 and 6 (unnamed boxes, detailed room only
if a spec already exists).
"""

import argparse
import glob
import os
import shutil
import sys

from ..claude import add_backend_arg
from . import box_room, check, convert, detailed, furnish, missing


def latest_capture(root="data/room_capture"):
    caps = sorted(glob.glob(os.path.join(root, "room_*")))
    if not caps:
        sys.exit(f"No captures in {root}. Run `sim2real quest pull` first.")
    return caps[-1]


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--room", required=True, help="room name, e.g. home_office (used for folders)")
    p.add_argument("--capture", default="latest", help="Quest export folder, or 'latest' (default)")
    p.add_argument("--photos", help="folder of room photos (needed for the Claude steps)")
    p.add_argument("--out", help="output folder (default data/room_model/<room>)")
    p.add_argument("--spec-dir", default="2_blender/rooms", help="where furniture specs live (default 2_blender/rooms)")
    p.add_argument("--no-claude", action="store_true", help="skip the Claude API steps")
    p.add_argument("--redo-claude", action="store_true", help="ask Claude again even if results exist")
    p.add_argument("--blender", help="path to Blender")
    p.add_argument("--context", default="", help="facts for Claude, e.g. \"door closed during the scan\"")
    add_backend_arg(p)
    args = p.parse_args(argv)

    capture = latest_capture() if args.capture == "latest" else args.capture
    out = args.out or os.path.join("data", "room_model", args.room)
    spec_dir = os.path.join(args.spec_dir, args.room)
    spec = os.path.join(spec_dir, "furniture.json")
    use_claude = not args.no_claude
    if use_claude and not args.photos:
        sys.exit("--photos is required for the Claude steps (or pass --no-claude)")
    os.makedirs(out, exist_ok=True)
    f = lambda name: os.path.join(out, name)          # noqa: E731
    print(f"[auto] room '{args.room}', capture {capture}, output {out}/")

    print("== 1/8 convert: Quest mesh -> room.usd")
    if convert.run(["--obj", os.path.join(capture, "room_mesh.obj"), "--out", f("room.usd")], args.blender):
        return 1
    anchors = f("room_anchors_roomframe.json")

    print("== 2/8 box room from anchors only")
    box_room.main(["--anchors", anchors, "--out", f("box_room_anchors_only.usda")])
    print("== 3/8 missing: scan clusters no anchor explains")
    missing.main(["--mesh", f("room.usd"), "--boxes", f("box_room_anchors_only.usda"),
                  "--out", f("extra_boxes_draft.json")])

    extra = f("extra_boxes.json")
    print("== 4/8 identify: Claude names the clusters")
    if not use_claude:
        shutil.copy(f("extra_boxes_draft.json"), extra)
        print("[auto] --no-claude: using the unnamed draft boxes")
    elif os.path.exists(extra) and not args.redo_claude:
        print(f"[auto] reusing {extra} (use --redo-claude to ask again)")
    else:
        from ..photos import identify                      # imported here: only needed with Claude
        identify.main(["--photos", args.photos, "--anchors", anchors, "--draft", f("extra_boxes_draft.json"),
                       "--out", extra, "--backend", args.backend, "--context", args.context])

    print("== 5/8 box room with the extra boxes")
    box_room.main(["--anchors", anchors, "--extra", extra, "--out", f("box_room.usda")])

    print("== 6/8 furnish: Claude drafts the furniture spec")
    if not use_claude:
        print("[auto] --no-claude: skipped")
    elif os.path.exists(spec) and not args.redo_claude:
        print(f"[auto] using existing {spec} (your edits are kept; --redo-claude writes furniture.generated.json)")
    else:
        target = spec if not os.path.exists(spec) else os.path.join(spec_dir, "furniture.generated.json")
        furnish.main(["--anchors", anchors, "--extra", extra, "--photos", args.photos, "--out", target,
                      "--backend", args.backend, "--context", args.context])

    models = [f("box_room.usda")]
    print("== 7/8 detailed room")
    if os.path.exists(spec):
        detailed.main(["--anchors", anchors, "--spec", spec, "--out", f("detailed_room.usda")])
        models.append(f("detailed_room.usda"))
    else:
        print(f"[auto] no {spec}: skipped")

    print("== 8/8 check: models vs scan")
    check.main(["--scan", f("room.usd"), "--models", *models, "--out", f("check.json")])
    print(f"\n[auto] done. Review/edit by hand: sim2real room edit --room {args.room}   "
          f"(Cmd+S in Blender -> {f('room_final.usd')})")
    return 0
