// RoomMeshExporter.cs
// Exports the Quest 3 room scan (MRUK global mesh) to .obj and the scene anchors to .json.
//
// Target: Unity 6000.3, Meta XR Core SDK 209.0.0 + MR Utility Kit (MRUK) 209.0.0.
// MRUK API names (GlobalMeshAnchor, Anchor.GlobalMesh, Anchor.Label) changed across releases;
// if this does not compile, check the MRUK version you installed.
//
// This MonoBehaviour only wires input and MRUK callbacks to the helpers:
//   MrukRoomLoader   - MRUK bootstrap, scene permission, room loading, Space Setup
//   ObjMeshWriter    - global mesh -> .obj
//   AnchorJsonWriter - scene anchors -> .json
//   ZUpFrame         - Unity (Y-up, left-handed) -> Z-up right-handed conversion (frame documented there)
// The origin is the Quest tracking-space origin at app start (arbitrary per session);
// the floor anchor pose in the JSON can be used to re-level / re-origin later.

using System;
using System.IO;
using Meta.XR.MRUtilityKit;
using UnityEngine;

namespace SpaceOrigin.XRMeshExporter
{
    public class RoomMeshExporter : MonoBehaviour
    {
        private const string MeshFileName = "room_mesh.obj";
        private const string AnchorsFileName = "room_anchors.json";

        [Tooltip("Export automatically once MRUK has loaded the room.")]
        [SerializeField] private bool exportOnSceneLoaded = true;

        [Tooltip("Request the scene permission and load the room from this script. " +
                 "Turn OFF 'Load Scene On Startup' on MRUK and the Scene permission request on OVRManager when using this.")]
        [SerializeField] private bool requestPermissionAndLoad = true;

        [Tooltip("Optional: press this controller button to export again.")]
        [SerializeField] private OVRInput.Button exportButton = OVRInput.Button.One;

        [Tooltip("Optional: press this controller button to (re)run Space Setup and reload the room.")]
        [SerializeField] private OVRInput.Button spaceSetupButton = OVRInput.Button.Two;

        private readonly MrukRoomLoader loader = new MrukRoomLoader();

        private void Awake()
        {
            // When this script loads the room itself, the auto-created MRUK must not load on startup.
            MrukRoomLoader.EnsureMruk(loadSceneOnStartup: !requestPermissionAndLoad);
        }

        private void Start()
        {
            if (MRUK.Instance == null)
            {
                Debug.LogError("[RoomMeshExporter] No MRUK in scene. Add the MRUK prefab.");
                return;
            }
            if (exportOnSceneLoaded)
                MRUK.Instance.RegisterSceneLoadedCallback(Export);
            if (requestPermissionAndLoad)
                loader.RequestPermissionThenLoad();
        }

        private void Update()
        {
            if (OVRInput.GetDown(exportButton))
                Export();
            if (OVRInput.GetDown(spaceSetupButton))
                loader.RunSpaceSetupThenLoad();
        }

        // Public entry points kept so they can still be hooked up from UnityEvents / other scripts.
        public void RequestPermissionThenLoad() => loader.RequestPermissionThenLoad();
        public void LoadRoom() => loader.LoadRoom();
        public void RunSpaceSetupThenLoad() => loader.RunSpaceSetupThenLoad();

        [ContextMenu("Export Now")]
        public void Export()
        {
            if (MRUK.Instance == null)
            {
                Debug.LogError("[RoomMeshExporter] No MRUK in scene. Add the MRUK prefab (Building Blocks > MR Utility Kit).");
                return;
            }
            MRUKRoom room = MRUK.Instance.GetCurrentRoom();
            if (room == null)
            {
                Debug.LogError("[RoomMeshExporter] No room loaded. Run Space Setup on the headset first.");
                return;
            }

            string dir = CreateExportDirectory();
            bool meshOk = ObjMeshWriter.WriteGlobalMesh(room, Path.Combine(dir, MeshFileName));
            AnchorJsonWriter.Write(room, Path.Combine(dir, AnchorsFileName), meshOk ? MeshFileName : null);

            Debug.Log($"[RoomMeshExporter] Exported to {dir} (global mesh: {(meshOk ? "yes" : "MISSING")})");
        }

        private static string CreateExportDirectory()
        {
            string stamp = DateTime.Now.ToString("yyyyMMdd_HHmmss", ZUpFrame.Inv);
            string dir = Path.Combine(Application.persistentDataPath, "room_" + stamp);
            Directory.CreateDirectory(dir);
            return dir;
        }
    }
}
