# 1. Room capture (Meta Quest 3)

Capture the room with a Quest 3 and export:

- `room_mesh.obj`: the MRUK **global mesh**, the triangle mesh the headset builds during Space Setup
- `room_anchors.json`: the scene anchors (floor, walls, tables and so on), with semantic labels and poses

Fallback if the Quest mesh is unusable: a phone scan (Polycam / Scaniverse) exported as `.obj`.

## Project

`quest_exporter/` is a Unity 6000.3 (URP) project. Scripts live in `Assets/App/Scripts/`:

- `Exporter/`: `RoomMeshExporter` (the only MonoBehaviour; wires everything up and reads controller input),
  `RoomExportModel` (room loading + export), `MrukRoomLoader`, `ObjMeshWriter`, `AnchorJsonWriter`, `ZUpFrame`.
- `UI/`: an in-headset menu built with UI Toolkit (world-space panel, Unity 6.2+) using Model-View-Presenter:
  `ExportMenuView` (UI Toolkit, layout in `UI/Resources/ExportMenu.uxml` + `.uss`), `ExportMenuPresenter`
  (connects view and model), `IExportMenuView`.

### One-time setup

1. **Packages:** already in `Packages/manifest.json` (Meta's scoped registry `https://npm.developer.oculus.com`):
   - `com.meta.xr.sdk.core` 209.0.0 (Meta XR Core SDK)
   - `com.meta.xr.mrutilitykit` 209.0.0 (MR Utility Kit)
   - `com.unity.xr.openxr` 1.19.0 (Unity OpenXR plugin, the XR provider Meta recommends; the legacy Oculus XR plugin is not used)

   Unity downloads them when the project opens.
2. **Build target:** File > Build Profiles > Android > Switch Platform.
3. **XR provider (OpenXR):** Edit > Project Settings > XR Plug-in Management > **Android** tab:
   - Tick **OpenXR** and the **Meta XR Feature Group**.
   - Under *OpenXR > Android*, add the **Oculus Touch Controller Profile** (or Meta Quest Touch Plus) to Interaction Profiles.
   - Make sure *Oculus* (legacy plugin) is **not** ticked.
4. **Project setup:** Meta > Tools > Project Setup Tool > *Fix All* (graphics API, min API level, manifest, etc.).
5. **Scene:**
   - Delete the Main Camera and add **OVRCameraRig** (Meta > Tools > Building Blocks > Camera Rig).
   - On `OVRManager`: *Quest Features > Scene Support = Required*, enable *Passthrough* (optional).
     Leave *Permission Requests On Startup > Scene* **off**, because the exporter requests it itself.
   - Add the **MRUK** prefab with *Scene Settings > Data Source = Device* and *Load Scene On Startup* **off**.
   - Add an empty GameObject with `RoomMeshExporter` (*Request Permission And Load* on).
   - Menu: *Assets > Create > UI Toolkit > Panel Settings Asset*, set its **Render Mode = World Space** and
     **Pixels Per Unit = 1000** (the 480 px menu becomes 48 cm wide), and assign it
     to `RoomMeshExporter` > *Panel Settings*. (Unity 6000.3 only allows setting the render mode on the asset, not from code.)
     Without it the menu is disabled but export still works.

   The exporter asks for the "spatial data" permission, loads the room, and exports it.
   If the headset has no room yet, it opens Space Setup automatically.

### Capturing

1. Build & Run, then launch the app (*Library > Unknown Sources*).
2. Tap **Allow** when it asks for spatial data. If no room exists, Space Setup opens: scan the whole room
   slowly (floor, walls, furniture). This scan is the room model, so its quality limits every later result.
3. The exporter writes on room load to `/sdcard/Android/data/<package name>/files/room_<timestamp>/`.
   Controller buttons:
   - **A** or **B**: open/close the menu in front of you
   - **Right-controller ray** (shown while the menu is open) or **thumbstick up/down**: select *Space Setup*, *Export* or *Close*
   - **Index trigger**: press the selected button
   *Space Setup* re-runs the system room scan, then reloads and exports. *Export* exports again.
   The menu's status line shows progress and the export folder name.
   Check it with `adb logcat -s Unity | grep RoomMeshExporter`.
4. Pull the files to the Mac:
   ```bash
   adb shell ls /sdcard/Android/data/<package name>/files/
   adb pull /sdcard/Android/data/<package name>/files/room_<timestamp> ./data/room_capture/
   ```

## Coordinate conversion

Unity is left-handed and Y-up. The exported files use the project convention: **metres, right-handed, Z-up**
(X forward, Y left, Z up):

| Output | From Unity |
|--------|------------|
| X | `z` |
| Y | `-x` |
| Z | `y` |

This is a reflection, so the triangle winding in the OBJ is flipped to keep the normals pointing outward.
For anchors, the JSON also contains the raw Unity pose. `planeRect` / `volume*` are in the anchor's local
Unity frame (a plane lies in local XY, and its normal is local +Z).

The origin is the Quest tracking origin when the app starts, so it changes from session to session. Alignment
with the LiDAR data happens later with ICP (step 5).

**Blender import:** File > Import > Wavefront (.obj) with **Forward = Y, Up = Z**. This makes Blender keep the
axes as written instead of applying its default Y-up conversion.

## Known limitations

- The global mesh is coarse (a few cm of error, with smoothed corners). Any of that error is a **room-model**
  error and must be separated from LiDAR-simulation error in the analysis.
- Large `.obj` files are git-ignored. Keep at most a small sample in `data/samples/`.
