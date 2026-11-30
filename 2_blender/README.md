# 2. Room model (Blender → USD)

Turns the Quest export from step 1 (`room_mesh.obj` + `room_anchors.json`), plus a few phone photos, into
simulation-ready USD room models for Isaac Sim. The tools are the `sim2real` Python package in `src/`.

## In short

1. **Quest:** run Space Setup, then the exporter app.
2. **Photos:** take 4–8 photos of the room with your phone.
3. **Mac** (Quest and phone connected by USB):
   ```bash
   source .venv/bin/activate
   sim2real quest pull
   sim2real photos fetch --count 6 --out data/photos/myroom
   sim2real room auto --room myroom --photos data/photos/myroom --context "door closed"
   ```
4. **Edit (optional):** `sim2real room edit --room myroom`, change things in Blender, then press Cmd+S.
5. **Result:** `data/room_model/myroom/room_final.usd` is ready for Isaac Sim.

## New room: the whole flow, no manual steps

```bash
source .venv/bin/activate
# 1. On the Quest: Space Setup (scan slowly, label furniture), then run the exporter app.
sim2real quest pull                                          # newest export -> data/room_capture/room_<ts>/
# 2. Take 4-8 photos of the room (corners + furniture) with the phone, then:
sim2real photos fetch --count 6 --out data/photos/bedroom
# 3. Everything else:
sim2real room auto --room bedroom --capture latest --photos data/photos/bedroom
# 4. Hand-edit in Blender (optional): move/resize/add/delete objects, then Cmd+S
sim2real room edit --room bedroom
```

**Manual editing (`sim2real room edit`)** opens the generated `detailed_room.usda` in Blender. Every Cmd+S
saves your editable copy `room_edit.blend` **and** exports `data/room_model/<room>/room_final.usd`, the file to
use in Isaac Sim (Z-up, metres, same frame). `room auto` never touches these two files, so re-running it is
safe. Running `room edit` again reopens your edits. `--reset` starts over from a newly generated model (the old
`.blend` is kept as a backup), `--source box_room.usda` starts from the box room, and `--export` re-exports
without opening Blender. Note what you changed by hand for the write-up: hand edits have no `src` tags.

`room auto` converts the scan, builds the box room, finds objects the anchors miss, asks **Claude** to name them
and to draft a furniture spec, builds the detailed room and checks every model against the scan:

| Output | Where |
|---|---|
| `room.usd`, `box_room.usda`, `detailed_room.usda`, `check.json` | `data/room_model/<room>/` |
| `extra_boxes.json` (named clusters) + `.claude.json` | `data/room_model/<room>/` |
| `furniture.json` (**edit this**) + `.claude.json` | `2_blender/rooms/<room>/` |

**Who decides what in the furniture spec:** Claude picks each object's type, which way it faces, and its inner
structure (legs, drawer units, shelf compartments) from the photos. The code then **fits position and outer
size to the measured boxes** (Quest anchors and scan clusters). Every value is tagged `scan`, `claude` (a photo
estimate: replace it with a tape measurement), `default` or `tape`.

**Re-running is free and safe:** Claude results are reused and your edited `furniture.json` is never
overwritten. Use `--redo-claude` to ask again (the new draft goes to `furniture.generated.json`). Use
`--no-claude` to run without an API key (the clusters stay unnamed, and the detailed room is built only if a
spec exists).

**Two ways to reach Claude** (`--backend`, or set `SIM2REAL_CLAUDE`):

| Backend | Uses | Setup |
|---|---|---|
| `claude-code` | your local **Claude Code** login (e.g. your Claude subscription), via `claude -p` headless, no tools | Claude Code installed and logged in (`claude` works in a terminal) |
| `api` | an **Anthropic API key**, billed per request (two Claude Opus 5.5 requests per new room) | `export ANTHROPIC_API_KEY=...` from console.anthropic.com |
| `auto` (default) | `api` if `ANTHROPIC_API_KEY` is set, otherwise `claude-code` | – |

Both backends get the same photos and prompt and return the same structured answer.

**Tell Claude what the photos can't show** with `--context`, for example
`--context "the door was closed during the scan; the roller blind was down"`.

**First real run (this room, `--backend claude-code`, no `--context`, 2026-11-30):** identify took 37 s and
furnish took 152 s. Claude named all 8 clusters (high confidence for the chair, easel and cardboard boxes; low
for the two door fragments and the under-desk item). It recognised the second "door" anchor as the radiator
niche. It left out the door leaf because it couldn't tell from the photos whether the door was open, so that
case needs `--context`. Its draft has 90 values (39 `scan`, 51 `claude`) and scored **84.5% within 10 cm**,
versus 89.2% for the hand-written spec in `rooms/home_office/` and 84.1% for the box room. It is a reasonable
starting point, not a finished model.

Always review the result in Blender. The furniture is a *draft*. It is good enough to start with, but the
`claude` values are estimates.

## Quick start

The tools are a Python package, `sim2real` (`2_blender/src/sim2real/`, defined in the root `pyproject.toml`). One-time setup from
the repo root:

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt     # installs sim2real (editable) + numpy, usd-core, anthropic, pillow
source .venv/bin/activate                     # puts the `sim2real` command on PATH
sim2real                                      # lists all commands; add --help to any command
```

Build every room model from a Quest export:

```bash
sim2real room pipeline --capture data/room_capture/room_<timestamp> --spec 2_blender/rooms/home_office/furniture.json
```

Get photos and let Claude name the objects the scan found but Space Setup didn't label:

```bash
sim2real photos fetch --count 6 --out data/photos/          # newest phone photos (USB, adb); the Quest is skipped
sim2real photos identify --photos data/photos --anchors data/room_model/room_anchors_roomframe.json \
    --draft data/room_model/extra_boxes_draft.json --out data/room_model/extra_boxes.json
sim2real room box --anchors data/room_model/room_anchors_roomframe.json \
    --extra data/room_model/extra_boxes.json --out data/room_model/box_room.usda
```

`identify` sends the photos and the cluster list to Claude (via the API or local Claude Code, see `--backend`) and gets back a name, label,
description and confidence for each cluster. **Claude only names the boxes. Positions and sizes stay exactly as
measured by the scan.** Review the output before using it. Low-confidence entries are marked in their `note`, and
the full answer is saved next to it as `extra_boxes.claude.json`. It uses the backend chosen by `--backend` (see above). Use `--dry-run` to see what would be sent without
calling Claude.

| Command | Does |
|---|---|
| `sim2real room convert` | Quest OBJ → aligned, cleaned `room.usd` (runs Blender headless) |
| `sim2real room box` | anchors (+ `--extra` boxes) → `box_room.usda` |
| `sim2real room missing` | scan clusters not covered by the box room → `extra_boxes_draft.json` |
| `sim2real room detailed` | anchors + furniture spec → `detailed_room.usda` |
| `sim2real room furnish` | Claude drafts `furniture.json` from photos, fitted to the scan |
| `sim2real room edit` | hand-edit in Blender; Cmd+S exports `room_final.usd` |
| `sim2real room check` | how well each model matches the scan |
| `sim2real room pipeline` | convert → box → missing → detailed (no Claude) |
| `sim2real room auto` | **new room end to end**, including Claude |
| `sim2real quest pull` | copy the newest export from the Quest |
| `sim2real photos fetch` | copy the newest photos from an Android phone |
| `sim2real photos identify` | Claude names the clusters from photos → `extra_boxes.json` |

## Run

Requires Blender 5.x (tested with 5.3). `sim2real room convert` finds it via `--blender`, `$BLENDER`, `PATH`, or `/Applications/Blender.app`. The Blender-side script is `2_blender/src/sim2real/room/blender_obj_to_usd.py`.

```bash
sim2real room convert \
    --obj data/room_capture/room_<timestamp>/room_mesh.obj \
    --out data/room_model/room.usd
```

| Option | Default | Meaning |
|---|---|---|
| `--anchors` | next to the OBJ | `room_anchors.json` from the Quest exporter |
| `--scale` | `1.0` | uniform scale correction (real length / model length) |
| `--no-align` | off | keep the Quest tracking frame instead of the room frame |
| `--merge-dist` | `0.001` | merge vertices closer than this (m) |
| `--min-island-faces` | `50` | delete floating pieces smaller than this |
| `--floor-snap` | `0.10` | snap vertices up to this far below the floor to z = 0 (m); `0` disables it |
| `--save-blend` | – | also save a `.blend` for inspection |

## What it does

1. **Import** the OBJ without any axis change. It is already in metres, right-handed and Z-up
   (see `1_room_capture/README.md`).
2. **Align** using the `FLOOR` anchor: rotate about Z so the floor rectangle lines up with X/Y, then move a floor
   corner to the origin with the floor at z = 0. The walls then face exactly ±X / ±Y.
3. **Clean:** merge duplicate vertices, delete small islands and loose vertices, and snap scan noise just below
   the floor onto z = 0.
4. **Scale** (optional) about the origin.
5. **Export** a USD file (upAxis Z, metersPerUnit 1, default prim `/Room`) with one grey placeholder material.

## Outputs

| File | Contents |
|---|---|
| `room.usd` | `/Room/RoomMesh` mesh, ready to reference in Isaac Sim |
| `room_transform.json` | `quest_to_room_matrix` (4×4, `p_room = T · p_quest`), scale, clean stats, bounding box |
| `room_anchors_roomframe.json` | Quest anchors (walls, furniture, …) moved into the room frame |

Keep the transform: step 5 needs it to put real and simulated point clouds in the same frame.

## First run (scan `room_20261130_180509`)

These values come from the script output and the Quest data only. They **have not been checked against tape
measurements yet**.

- Floor rectangle from the Quest's Space Setup: 2.63 × 3.53 m; ceiling at 2.66 m
- Mesh after alignment: 2.66 × 3.54 × 2.67 m (about 1–3 cm beyond the floor rectangle)
- Cleaning: 10,080 → 10,057 vertices and 20,372 → 20,325 faces (merge + loose cleanup), 0 islands removed, 741 vertices snapped onto the floor
- Wall anchors after alignment: all normals within 0.001 of ±X / ±Y

**Next:** measure the real room (length, width, height). Then set `--scale` if needed and record the
room-model error.

## Box room (rebuilt from anchors)

`sim2real room box` rebuilds the room from the Space Setup anchors as clean boxes, without the
noisy scan:

- floor, ceiling and walls become 10 cm slabs whose inner face lies exactly on the anchor plane
- tables, storage units and screens become boxes from their volume bounds
- doors, windows and wall art become thin panels, as separate prims so they can have their own materials

It needs only `pxr` (installed with the package via `usd-core`). The module also runs in Isaac Sim's Python:

```bash
sim2real room box \
    --anchors data/room_model/room_anchors_roomframe.json \
    --out data/room_model/box_room.usda
# or straight from a raw Quest export:
#   --anchors data/room_capture/room_<ts>/room_anchors.json --transform data/room_model/room_transform.json
```

Output: `/Room/{Structure,Furniture,Openings}/<Label>_NN` meshes with a placeholder material per category and a
`mruk:label` attribute. It uses the same frame as `room.usd`, so the two can be overlaid.

### Objects not labelled in Space Setup

Space Setup only stores what you labelled. To find what's missing, compare the scanned mesh with the box room,
then add the missing objects as extra boxes:

```bash
# 1. find clusters of scan vertices that are outside every box (needs pxr + numpy)
sim2real room missing \
    --mesh data/room_model/room.usd --boxes data/room_model/box_room.usda \
    --out data/room_model/extra_boxes_draft.json
# 2. copy to extra_boxes.json; rename/label/trim each box using photos of the room
#    (label "IGNORE" drops a box)
# 3. rebuild with the extra boxes
sim2real room box \
    --anchors data/room_model/room_anchors_roomframe.json \
    --extra data/room_model/extra_boxes.json --out data/room_model/box_room.usda
```

Extra boxes go under `/Room/Extra/`. Their sizes come from the scan (the 2nd–98th percentile of each cluster),
not from tape measurements.

**First run (scan `room_20261130_180509`):**

| | Anchors only | + 7 extra boxes |
|---|---|---|
| Scan vertices outside all boxes by > 8 cm | 25.3% | 1.7% |
| Distance to nearest box surface (median) | 4.6 cm | 3.1 cm |
| Within 10 cm of a box surface | 72.0% | 83.7% |

The extra boxes, identified from 4 phone photos, are a cardboard box, an easel with canvas, the office chair,
items on the desk, a stool, a small unidentified object under the desk, and the closed door leaf (confirmed: the door was
closed during the scan).

Still unexplained: the 16% of vertices more than 10 cm from a box surface. They are mostly *inside* boxes,
because real furniture has open shelves and empty space under desks while the boxes are solid. This is a known
limit of the box model and should be reported as room-model error.

**Room state matters:** the chair, the door and loose items must be in the same place for the Quest scan, the
real L2 scan and the simulated scene. Otherwise the differences show up as false "LiDAR error".

## Detailed room (parametric furniture)

`sim2real room detailed` builds the most detailed model:

- **structure** (walls, floor, ceiling) from the Quest anchors, as in the box room
- **recesses**: the window niche and radiator niche are cut into the walls, with reveals and a back surface
- **furniture** built from parts: a desk is a top + legs + drawer unit, the shelf has open compartments,
  the chair has a 5-star base, column, seat, backrest and armrests, and so on

The furniture is described per room in `2_blender/rooms/<room>/furniture.json` (git-tracked). Every number has
a `src` tag: `scan` (Quest mesh, ±3 cm), `anchor` (Space Setup), `photo` (estimate, **replace with tape**) or
`tape`. Edit the numbers and rebuild:

```bash
sim2real room detailed \
    --anchors data/room_model/room_anchors_roomframe.json \
    --spec 2_blender/rooms/home_office/furniture.json \
    --out data/room_model/detailed_room.usda
```

Builders: `box`, `desk`, `open_shelf`, `cabinet`, `chair`, `stool`, `easel`, `monitor`, `radiator`.
Object frame: `pos` = footprint centre on the floor, `yaw` 0 = front faces −y (90 → +x, −90 → −x).

**Comparison with the scanned mesh (first run, before tape measurements):**

| Room model | Median distance | Within 5 cm | Within 10 cm |
|---|---|---|---|
| `box_room.usda` (anchors + 7 extra boxes) | 3.2 cm | 64.2% | 83.5% |
| `detailed_room.usda` (parametric furniture) | 2.8 cm | 68.6% | 89.2% |

The detailed room leaves **12.7%** of scan vertices outside every part by more than 8 cm (the box room: 1.7%).
This is expected, not a regression: the Quest global mesh is an occupancy boundary that "drapes" over furniture
and fills gaps (under the desk, between chair parts), while the detailed model leaves those gaps open. **The
Quest scan is too coarse to validate detail below ~5–10 cm.** The real check for the detailed model is the
L2 scan (step 4/5).

The niche depths (window 0.25 m, radiator 0.12 m) are photo estimates: the Quest global mesh stops at the wall
planes, so it has no data behind them.

## Notes

- RTX LiDAR in Isaac Sim ray-traces render geometry, so the room needs no physics collider for LiDAR. Materials
  affect the returned intensity; assign non-visual material types in Isaac Sim (step 3).
- Generated files in `data/room_capture/` and `data/room_model/` are git-ignored.
