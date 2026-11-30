"""
sim2real room convert: run blender_obj_to_usd.py inside headless Blender.

The conversion needs Blender's own Python (bpy), so this command just finds Blender and runs the script.
All options after the Blender options are passed through, e.g.:

    sim2real room convert --obj data/room_capture/room_XXXX/room_mesh.obj --out data/room_model/room.usd
    sim2real room convert --blender /path/to/blender --obj ... --out ... --scale 1.012
"""

import os
import shutil
import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).with_name("blender_obj_to_usd.py")
MAC_DEFAULT = "/Applications/Blender.app/Contents/MacOS/Blender"


def find_blender(explicit=None):
    for cand in (explicit, os.environ.get("BLENDER"), shutil.which("blender"), MAC_DEFAULT):
        if cand and Path(cand).exists():
            return cand
    sys.exit("Blender not found: pass --blender PATH or set BLENDER=/path/to/blender")


def run(script_args, blender=None):
    """Run the Blender conversion; returns the process exit code."""
    cmd = [find_blender(blender), "-b", "-P", str(SCRIPT), "--", *script_args]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    for line in proc.stdout.splitlines() + proc.stderr.splitlines():
        if line.startswith(("[obj_to_usd]", "Traceback", "Error", "  File", "RuntimeError", "{", "}", "  \"")) \
                or "Error:" in line:
            print(line)
    if proc.returncode != 0 or "Traceback" in proc.stdout + proc.stderr:
        print(proc.stderr[-2000:], file=sys.stderr)
        return proc.returncode or 1
    return 0


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    blender = None
    if "--blender" in argv:
        i = argv.index("--blender")
        blender = argv[i + 1]
        del argv[i:i + 2]
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        argv = ["--help"]
    return run(argv, blender)
