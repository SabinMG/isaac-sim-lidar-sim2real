"""sim2real command line: `sim2real <group> <command> [options]`, `--help` on any command."""

import importlib
import sys

COMMANDS = {
    ("quest", "pull"): ("sim2real.quest.pull", "copy the newest room export from the Quest (adb)"),
    ("room", "convert"): ("sim2real.room.convert", "Quest room_mesh.obj -> aligned, cleaned room.usd (runs Blender)"),
    ("room", "box"): ("sim2real.room.box_room", "Quest anchors (+ extra boxes) -> box_room.usda"),
    ("room", "missing"): ("sim2real.room.missing", "find scan clusters missing from the box room -> draft boxes JSON"),
    ("room", "detailed"): ("sim2real.room.detailed", "anchors + furniture spec -> detailed_room.usda"),
    ("room", "furnish"): ("sim2real.room.furnish", "Claude drafts furniture.json from photos (fitted to the scan)"),
    ("room", "edit"): ("sim2real.room.edit", "hand-edit the room in Blender; Cmd+S exports room_final.usd"),
    ("room", "check"): ("sim2real.room.check", "measure how well each room model matches the scan"),
    ("room", "pipeline"): ("sim2real.room.pipeline", "run convert -> box -> missing -> detailed in one go"),
    ("room", "auto"): ("sim2real.room.auto", "NEW ROOM end to end: convert, Claude identify + furnish, build, check"),
    ("photos", "fetch"): ("sim2real.photos.fetch", "copy the newest photos from an Android phone (adb)"),
    ("photos", "identify"): ("sim2real.photos.identify", "ask Claude what the missing clusters are, using room photos"),
}


def usage():
    print("usage: sim2real <group> <command> [options]   (add --help to a command for its options)\n")
    for (group, cmd), (_, desc) in COMMANDS.items():
        print(f"  sim2real {group:<6} {cmd:<9} {desc}")


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) < 2 or (argv[0], argv[1]) not in COMMANDS:
        usage()
        return 0 if not argv or argv[0] in ("-h", "--help") else 2
    module_name, _ = COMMANDS[(argv[0], argv[1])]
    sys.argv[0] = f"sim2real {argv[0]} {argv[1]}"          # nicer argparse usage lines
    module = importlib.import_module(module_name)          # lazy: photos commands don't need pxr
    return module.main(argv[2:]) or 0


if __name__ == "__main__":
    sys.exit(main())
