"""
sim2real room edit: hand-edit a generated room in Blender, safely.

    sim2real room edit --room myroom            # open Blender with the room (first time: from detailed_room.usda)
    # move / resize / add / delete objects, then press Cmd+S
    #   -> saves data/room_model/myroom/room_edit.blend  (your editable copy)
    #   -> exports data/room_model/myroom/room_final.usd (use this in Isaac Sim)

Your edits live in room_edit.blend and room_final.usd. `sim2real room auto` never touches either file, so
re-running it is safe. To start over from a newly generated model, use --reset (the old .blend is kept as a
backup). --export re-creates room_final.usd from room_edit.blend without opening the GUI.

Keep in mind: hand edits are not tagged like furniture.json values. Note what you changed for the write-up.
"""

import argparse
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

from .convert import find_blender

SCRIPT = Path(__file__).with_name("blender_room_edit.py")


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--room", required=True, help="room name (as used with `sim2real room auto`)")
    p.add_argument("--dir", help="room model folder (default data/room_model/<room>)")
    p.add_argument("--source", default="detailed_room.usda",
                   help="generated model to start from (default detailed_room.usda; or box_room.usda, room.usd)")
    p.add_argument("--reset", action="store_true", help="start again from --source (old .blend kept as backup)")
    p.add_argument("--export", action="store_true", help="only re-export room_final.usd from room_edit.blend")
    p.add_argument("--blender", help="path to Blender")
    args = p.parse_args(argv)

    folder = args.dir or os.path.join("data", "room_model", args.room)
    blend = os.path.abspath(os.path.join(folder, "room_edit.blend"))
    final = os.path.abspath(os.path.join(folder, "room_final.usd"))
    source = os.path.abspath(os.path.join(folder, args.source))
    blender = find_blender(args.blender)

    if args.reset and os.path.exists(blend):
        backup = blend.replace(".blend", f"_backup_{time.strftime('%Y%m%d_%H%M%S')}.blend")
        shutil.move(blend, backup)
        print(f"[edit] old edits kept as {backup}")

    if args.export:
        if not os.path.exists(blend):
            sys.exit(f"No {blend} yet: run `sim2real room edit --room {args.room}` first.")
        cmd = [blender, "-b", blend, "-P", str(SCRIPT), "--", "--mode", "export", "--blend", blend, "--final", final]
        proc = subprocess.run(cmd, capture_output=True, text=True)
        print("\n".join(l for l in proc.stdout.splitlines() if l.startswith("[edit]")) or proc.stderr[-1500:])
        return proc.returncode

    if os.path.exists(blend):
        print(f"[edit] opening your edits: {blend}")
        cmd = [blender, blend, "-P", str(SCRIPT), "--", "--mode", "open", "--blend", blend, "--final", final]
    else:
        if not os.path.exists(source):
            sys.exit(f"No {source}: run `sim2real room auto --room {args.room} ...` first.")
        print(f"[edit] first edit: importing {source}")
        cmd = [blender, "-P", str(SCRIPT), "--", "--mode", "import", "--usd", source, "--blend", blend,
               "--final", final]
    print("[edit] in Blender: edit, then Cmd+S -> saves room_edit.blend and exports room_final.usd")
    subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    return 0
