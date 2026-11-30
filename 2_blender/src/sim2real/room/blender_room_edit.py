"""
blender_room_edit.py: runs INSIDE Blender (started by `sim2real room edit`).

  --mode import   empty the scene, import the generated room USD, save room_edit.blend, export room_final.usd
  --mode open     (Blender was started with room_edit.blend) just install the save hook
  --mode export   (headless) export room_final.usd from the open room_edit.blend

In the GUI modes a save hook is installed: every Cmd+S also exports room_final.usd
(metres, Z-up, same frame as all other sim2real room models).
"""

import argparse
import sys

import bpy


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    p = argparse.ArgumentParser()
    p.add_argument("--mode", choices=("import", "open", "export"), required=True)
    p.add_argument("--usd", help="generated room USD to import (mode import)")
    p.add_argument("--blend", required=True)
    p.add_argument("--final", required=True)
    return p.parse_args(argv)


ARGS = parse_args()


def export_final():
    bpy.ops.wm.usd_export(
        filepath=ARGS.final,
        selected_objects_only=False,
        export_materials=True,
        generate_preview_surface=True,
        export_normals=True,
        export_uvmaps=False,
        convert_orientation=False,      # keep Z-up, same frame as the other models
        export_cameras=False,
        export_lights=False,
        root_prim_path="",              # the imported "Room" object stays the root prim
    )
    print(f"[edit] exported {ARGS.final}")


@bpy.app.handlers.persistent
def on_save(*_):
    export_final()


def view_room():
    """Hide the ceiling in the viewport (still exported) and frame the room."""
    for obj in bpy.data.objects:
        if "Ceiling" in obj.name:
            obj.hide_set(True)
    if bpy.context.screen is None:
        return
    for area in bpy.context.screen.areas:
        if area.type == "VIEW_3D":
            area.spaces[0].shading.type = "SOLID"
            area.spaces[0].shading.color_type = "MATERIAL"
            region = next(r for r in area.regions if r.type == "WINDOW")
            with bpy.context.temp_override(area=area, region=region):
                bpy.ops.view3d.view_all()


if ARGS.mode == "import":
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    bpy.context.scene.unit_settings.system = "METRIC"
    bpy.context.scene.unit_settings.scale_length = 1.0
    bpy.ops.wm.usd_import(filepath=ARGS.usd)
    bpy.ops.wm.save_as_mainfile(filepath=ARGS.blend)
    export_final()
elif ARGS.mode == "export":
    export_final()

if ARGS.mode in ("import", "open") and not bpy.app.background:
    bpy.app.handlers.save_post.append(on_save)
    view_room()
    print("[edit] edit the room, then press Cmd+S (Ctrl+S): saves room_edit.blend AND exports room_final.usd")
