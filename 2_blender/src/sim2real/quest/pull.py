"""
sim2real quest pull: copy the newest room export (room_<timestamp>/) from the Quest to the Mac.

The Quest app (1_room_capture/quest_exporter, RoomMeshExporter) writes each export to
/sdcard/Android/data/<package>/files/room_<timestamp>/ (room_mesh.obj + room_anchors.json).

    sim2real quest pull                       # newest export -> data/room_capture/room_<timestamp>/
    sim2real quest pull --all                 # every export
Requires adb, the Quest connected over USB with developer mode on. Other adb devices (phones) are ignored.
"""

import argparse
import os
import subprocess
import sys

DEFAULT_PACKAGE = "com.SpaceOrigin.quest_exporter"


def adb(args, serial=None):
    cmd = ["adb"] + (["-s", serial] if serial else []) + args
    return subprocess.run(cmd, check=True, capture_output=True, text=True).stdout


def find_quest(serial=None):
    if serial:
        return serial
    for line in adb(["devices", "-l"]).splitlines()[1:]:
        parts = line.split()
        if len(parts) >= 2 and parts[1] == "device" and any("quest" in p.lower() for p in parts[2:]):
            return parts[0]
    sys.exit("No Quest found via adb. Connect it by USB, put it on, and allow USB debugging.")


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--out", default="data/room_capture", help="destination folder (default data/room_capture)")
    p.add_argument("--package", default=DEFAULT_PACKAGE, help=f"Quest app package (default {DEFAULT_PACKAGE})")
    p.add_argument("--serial", help="adb serial of the Quest")
    p.add_argument("--all", action="store_true", help="pull every export, not only the newest")
    args = p.parse_args(argv)

    serial = find_quest(args.serial)
    remote = f"/sdcard/Android/data/{args.package}/files"
    exports = sorted(d for d in adb(["shell", f"ls {remote}"], serial).split() if d.startswith("room_"))
    if not exports:
        sys.exit(f"No room_* exports in {remote}. Run the Quest app first.")
    os.makedirs(args.out, exist_ok=True)
    for name in exports if args.all else exports[-1:]:
        dest = os.path.join(args.out, name)
        if os.path.exists(os.path.join(dest, "room_mesh.obj")):
            print(f"[quest] {name} already on the Mac")
        else:
            adb(["pull", f"{remote}/{name}", args.out], serial)
            print(f"[quest] pulled {name} -> {dest}")
    print(os.path.join(args.out, exports[-1]))
    return 0
