"""
blender_obj_to_usd.py (run via `sim2real room convert`): turn a Quest room scan (.obj + anchors .json) into a clean, aligned USD for Isaac Sim.

Tested with: Blender 5.3 (headless). Input comes from 1_room_capture/quest_exporter (RoomMeshExporter.cs).

Run (no GUI):
    sim2real room convert \
        --obj data/room_capture/room_XXXX/room_mesh.obj \
        --out data/room_model/room.usd

Steps:
  1. Import the OBJ as-is (it is already metres, right-handed, Z-up).
  2. Align (uses the FLOOR anchor from room_anchors.json):
       - rotate about Z so the floor rectangle's edges lie along X / Y
       - translate so one floor corner is the origin (0,0,0) and the floor is at z = 0
  3. Clean: merge duplicate vertices, delete small floating islands, snap slightly-below-floor noise to z = 0.
  4. Scale (optional, about the origin) from tape-measure corrections.
  5. Export USD (metres, Z-up) and write <out>_transform.json with the 4x4 transform
     (Quest frame -> room frame) plus stats, and <out>_anchors_roomframe.json (anchors in the room frame).
"""

import argparse
import json
import math
import os
import sys
from collections import deque

import bmesh
import bpy
from mathutils import Matrix, Vector


# ---------------------------------------------------------------- args

def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    p = argparse.ArgumentParser(prog="obj_to_usd.py", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--obj", required=True, help="room_mesh.obj from the Quest exporter")
    p.add_argument("--anchors", help="room_anchors.json (default: next to the OBJ)")
    p.add_argument("--out", required=True, help="output .usd / .usda / .usdc")
    p.add_argument("--scale", type=float, default=1.0,
                   help="uniform scale correction, e.g. real/measured length (default 1.0)")
    p.add_argument("--no-align", action="store_true", help="keep the Quest tracking frame")
    p.add_argument("--merge-dist", type=float, default=0.001, help="merge vertices closer than this (m)")
    p.add_argument("--min-island-faces", type=int, default=50,
                   help="delete disconnected pieces with fewer faces than this")
    p.add_argument("--floor-snap", type=float, default=0.10,
                   help="vertices up to this far below the floor are snapped to z=0 (m); 0 disables")
    p.add_argument("--save-blend", help="optionally also save a .blend for inspection")
    return p.parse_args(argv)


# ---------------------------------------------------------------- alignment

def floor_alignment(anchors_path):
    """Return (4x4 Matrix Quest->room, info dict) from the FLOOR anchor."""
    with open(anchors_path) as f:
        data = json.load(f)
    floors = [a for a in data["anchors"] if "FLOOR" in a["labels"] and a.get("hasPlane")]
    if not floors:
        raise RuntimeError(f"No FLOOR plane anchor in {anchors_path}")
    a = floors[0]

    R = Matrix([a["rotation"][0:3], a["rotation"][3:6], a["rotation"][6:9]])
    p = Vector(a["position"])
    # The plane rect lives in the anchor's Unity-local XY. In the exported Z-up frame:
    #   unity local +x -> R @ (0,-1,0)   unity local +y -> R @ (0,0,1)
    ux = R @ Vector((0, -1, 0))
    uy = R @ Vector((0, 0, 1))
    rx, ry, w, h = a["planeRect"]
    corners = [p + ux * (rx + i * w) + uy * (ry + j * h) for i in (0, 1) for j in (0, 1)]

    yaw = math.atan2(ux.y, ux.x)
    rot = Matrix.Rotation(-yaw, 4, "Z")
    rc = [rot @ c for c in corners]
    t = Vector((-min(c.x for c in rc), -min(c.y for c in rc), -p.z))
    M = Matrix.Translation(t) @ rot

    info = {
        "floor_yaw_deg": math.degrees(yaw),
        "floor_size_m": [w, h],
        "floor_z_quest": p.z,
    }
    return M, info


def transform_anchors(anchors_path, T, M):
    """Anchors JSON moved into the room frame: position = T @ p (incl. scale), rotation = rot(M) @ R."""
    with open(anchors_path) as f:
        data = json.load(f)
    M3 = M.to_3x3()
    for a in data["anchors"]:
        a["position"] = list(T @ Vector(a["position"]))
        R = Matrix([a["rotation"][0:3], a["rotation"][3:6], a["rotation"][6:9]])
        Rr = M3 @ R
        a["rotation"] = [Rr[i][j] for i in range(3) for j in range(3)]
    data["frame"] = "room frame: metres, right-handed, Z-up, origin = floor corner (see *_transform.json)"
    return data


# ---------------------------------------------------------------- cleaning

def remove_small_islands(bm, min_faces):
    bm.faces.ensure_lookup_table()
    seen = set()
    to_delete = []
    for f in bm.faces:
        if f.index in seen:
            continue
        island, q = [], deque([f])
        seen.add(f.index)
        while q:
            cur = q.popleft()
            island.append(cur)
            for e in cur.edges:
                for nf in e.link_faces:
                    if nf.index not in seen:
                        seen.add(nf.index)
                        q.append(nf)
        if len(island) < min_faces:
            to_delete.extend(island)
    if to_delete:
        bmesh.ops.delete(bm, geom=to_delete, context="FACES")
    return len(to_delete)


def clean_mesh(obj, merge_dist, min_island_faces, floor_snap):
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    v0, f0 = len(bm.verts), len(bm.faces)

    merged = bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=merge_dist)
    removed_faces = remove_small_islands(bm, min_island_faces) if min_island_faces > 0 else 0
    loose = [v for v in bm.verts if not v.link_faces]
    bmesh.ops.delete(bm, geom=loose, context="VERTS")

    snapped = 0
    if floor_snap > 0:
        for v in bm.verts:
            if -floor_snap <= v.co.z < 0.0:
                v.co.z = 0.0
                snapped += 1

    bm.to_mesh(obj.data)
    bm.free()
    obj.data.update()
    return {
        "verts_before": v0, "faces_before": f0,
        "verts_after": len(obj.data.vertices), "faces_after": len(obj.data.polygons),
        "faces_removed_small_islands": removed_faces,
        "verts_snapped_to_floor": snapped,
    }


# ---------------------------------------------------------------- main

def main():
    args = parse_args()
    obj_path = os.path.abspath(args.obj)
    anchors_path = os.path.abspath(args.anchors) if args.anchors else \
        os.path.join(os.path.dirname(obj_path), "room_anchors.json")
    out_path = os.path.abspath(args.out)
    os.makedirs(os.path.dirname(out_path), exist_ok=True)

    # Empty scene, metres.
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.scene.unit_settings.system = "METRIC"
    bpy.context.scene.unit_settings.scale_length = 1.0

    # 1. Import: OBJ is already Z-up, so tell Blender forward=Y, up=Z (no axis conversion).
    bpy.ops.wm.obj_import(filepath=obj_path, forward_axis="Y", up_axis="Z")
    obj = bpy.context.selected_objects[0]
    obj.name = obj.data.name = "RoomMesh"

    # 2. Align.
    M = Matrix.Identity(4)
    align_info = {}
    if not args.no_align:
        if not os.path.exists(anchors_path):
            sys.exit(f"Anchors file not found: {anchors_path} (use --anchors or --no-align)")
        M, align_info = floor_alignment(anchors_path)
    S = Matrix.Scale(args.scale, 4)
    T = S @ M                                   # full Quest -> room transform

    obj.data.transform(M)                       # bake into vertices (scale applied after cleaning)

    # 3. Clean (in room frame so the floor is z = 0).
    clean_stats = clean_mesh(obj, args.merge_dist, args.min_island_faces,
                             args.floor_snap if not args.no_align else 0.0)

    # 4. Scale about the origin.
    if args.scale != 1.0:
        obj.data.transform(S)

    # Simple default material (replace with proper non-visual materials in Isaac Sim).
    mat = bpy.data.materials.new("RoomSurface")
    if mat.node_tree is None:          # nodes are on by default in Blender 5+
        mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    if bsdf:
        bsdf.inputs["Base Color"].default_value = (0.6, 0.6, 0.6, 1.0)
        bsdf.inputs["Roughness"].default_value = 0.8
    obj.data.materials.clear()
    obj.data.materials.append(mat)
    for poly in obj.data.polygons:
        poly.use_smooth = False

    # Stats in the final frame.
    xs = [v.co.x for v in obj.data.vertices]
    ys = [v.co.y for v in obj.data.vertices]
    zs = [v.co.z for v in obj.data.vertices]
    bbox = {"min": [min(xs), min(ys), min(zs)], "max": [max(xs), max(ys), max(zs)]}

    # 5. Export USD: keep Blender's Z-up, metres.
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    bpy.ops.wm.usd_export(
        filepath=out_path,
        selected_objects_only=True,
        export_materials=True,
        generate_preview_surface=True,
        export_normals=True,
        export_uvmaps=False,
        convert_orientation=False,
        root_prim_path="/Room",
    )

    base = os.path.splitext(out_path)[0]
    report = {
        "source_obj": os.path.relpath(obj_path, os.path.dirname(out_path)),
        "source_anchors": os.path.relpath(anchors_path, os.path.dirname(out_path))
        if os.path.exists(anchors_path) else None,
        "output_usd": os.path.basename(out_path),
        "blender_version": bpy.app.version_string,
        "quest_to_room_matrix": [list(row) for row in T],   # p_room = T @ p_quest (homogeneous)
        "scale": args.scale,
        "alignment": align_info or "none (--no-align)",
        "clean": clean_stats,
        "bbox_room_frame_m": bbox,
        "size_m": [bbox["max"][i] - bbox["min"][i] for i in range(3)],
    }
    with open(base + "_transform.json", "w") as f:
        json.dump(report, f, indent=2)

    if not args.no_align and os.path.exists(anchors_path):
        with open(base + "_anchors_roomframe.json", "w") as f:
            json.dump(transform_anchors(anchors_path, T, M), f, indent=2)

    if args.save_blend:
        bpy.ops.wm.save_as_mainfile(filepath=os.path.abspath(args.save_blend))

    print("\n[obj_to_usd] wrote", out_path)
    print(json.dumps({k: report[k] for k in ("alignment", "clean", "size_m")}, indent=2))


if __name__ == "__main__":
    main()
