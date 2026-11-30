"""
sim2real photos fetch: copy the newest photos from an Android phone (USB + adb) to the Mac.

Used to collect reference photos of the room (to identify unlabelled furniture, check room state, etc.).

Requirements:
  - adb (brew install android-platform-tools), phone with USB debugging enabled and the Mac authorised
  - if several devices are connected (e.g. the Quest too), pass --serial or the first non-Quest device is used

Run:
    sim2real photos fetch --count 4 --out data/photos/
"""

import argparse
import os
import subprocess
import sys


def adb(args, serial=None):
    cmd = ["adb"] + (["-s", serial] if serial else []) + args
    return subprocess.run(cmd, check=True, capture_output=True, text=True).stdout


def pick_device(serial):
    if serial:
        return serial
    devices = []
    for line in adb(["devices", "-l"]).splitlines()[1:]:
        parts = line.split()
        if len(parts) >= 2 and parts[1] == "device":
            model = next((p.split(":", 1)[1] for p in parts if p.startswith("model:")), "?")
            devices.append((parts[0], model))
    phones = [d for d in devices if "quest" not in d[1].lower()]
    if not phones:
        sys.exit(f"No phone found via adb (devices: {devices or 'none'}). Enable USB debugging and accept the prompt.")
    if len(phones) > 1:
        print(f"[photos] several devices {phones}; using {phones[0]} (pass --serial to choose)")
    print(f"[photos] device {phones[0][0]} ({phones[0][1]})")
    return phones[0][0]


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--count", type=int, default=4, help="number of newest photos to copy (default 4)")
    p.add_argument("--out", required=True, help="output folder on the Mac")
    p.add_argument("--serial", help="adb serial of the phone (see `adb devices -l`)")
    p.add_argument("--remote-dir", default="/sdcard/DCIM/Camera", help="photo folder on the phone")
    args = p.parse_args(argv)

    serial = pick_device(args.serial)
    listing = adb(["shell", f"ls -t {args.remote_dir}"], serial).split()
    photos = [f for f in listing if f.lower().endswith((".jpg", ".jpeg", ".png", ".heic"))][: args.count]
    if not photos:
        sys.exit(f"No photos in {args.remote_dir}")

    os.makedirs(args.out, exist_ok=True)
    for name in photos:
        adb(["pull", f"{args.remote_dir}/{name}", os.path.join(args.out, name)], serial)
        print(f"[photos] {name}")
    print(f"[photos] copied {len(photos)} photo(s) to {os.path.abspath(args.out)}")


if __name__ == "__main__":
    main()
