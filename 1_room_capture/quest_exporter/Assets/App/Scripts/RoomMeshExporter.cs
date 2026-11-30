// RoomMeshExporter.cs
// Exports the Quest 3 room scan (MRUK global mesh) to .obj and the scene anchors to .json.
//
// Target: Unity 6000.3, Meta XR Core SDK 209.0.0 + MR Utility Kit (MRUK) 209.0.0.
// MRUK API names (GlobalMeshAnchor, Anchor.GlobalMesh, Anchor.Label) changed across releases;
// if this does not compile, check the MRUK version you installed.
//
// Output frame (both files): metres, right-handed, Z-up (ROS / Isaac Sim convention).
//   Unity (left-handed, Y-up): x = right, y = up, z = forward
//   Output (right-handed, Z-up): X = forward, Y = left, Z = up
//   X =  z_unity
//   Y = -x_unity
//   Z =  y_unity
// This is a reflection (det = -1), so triangle winding is flipped to keep normals pointing outward.
// The origin is the Quest tracking-space origin at app start (arbitrary per session);
// the floor anchor pose in the JSON can be used to re-level / re-origin later.

using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Text;
using Meta.XR.MRUtilityKit;
using UnityEngine;

namespace SpaceOrigin.XRMeshExporter
{
    public class RoomMeshExporter : MonoBehaviour
    {
        [Tooltip("Export automatically once MRUK has loaded the room.")]
        [SerializeField] private bool exportOnSceneLoaded = true;

        [Tooltip("Request the scene permission and load the room from this script. " +
                 "Turn OFF 'Load Scene On Startup' on MRUK and the Scene permission request on OVRManager when using this.")]
        [SerializeField] private bool requestPermissionAndLoad = true;

        [Tooltip("Optional: press this controller button to export again.")]
        [SerializeField] private OVRInput.Button exportButton = OVRInput.Button.One;

        [Tooltip("Optional: press this controller button to (re)run Space Setup and reload the room.")]
        [SerializeField] private OVRInput.Button spaceSetupButton = OVRInput.Button.Two;

        private const string ScenePermission = "com.oculus.permission.USE_SCENE";
        private static readonly CultureInfo Inv = CultureInfo.InvariantCulture;
        private bool busy;

        // Unity -> Z-up right-handed change of basis.
        private static readonly Matrix4x4 UnityToZUp = new Matrix4x4(
            new Vector4(0f, -1f, 0f, 0f),  // column 0: image of unity x
            new Vector4(0f, 0f, 1f, 0f),   // column 1: image of unity y
            new Vector4(1f, 0f, 0f, 0f),   // column 2: image of unity z
            new Vector4(0f, 0f, 0f, 1f));

        private void Awake()
        {
            // If the scene has no MRUK (the "MR Utility Kit" building block), create one.
            // The GameObject starts inactive so MRUK.Awake doesn't run before its settings are set:
            // this script requests the permission and loads the room itself.
            if (FindFirstObjectByType<MRUK>(FindObjectsInactive.Include) != null) return;

            var go = new GameObject("MRUK (auto)");
            go.SetActive(false);
            var mruk = go.AddComponent<MRUK>();
            mruk.SceneSettings = new MRUK.MRUKSettings
            {
                DataSource = MRUK.SceneDataSource.Device,
                LoadSceneOnStartup = !requestPermissionAndLoad
            };
            go.SetActive(true);
            Debug.Log("[RoomMeshExporter] No MRUK in scene, created one.");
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
                RequestPermissionThenLoad();
        }

        private void Update()
        {
            if (OVRInput.GetDown(exportButton))
                Export();
            if (OVRInput.GetDown(spaceSetupButton))
                RunSpaceSetupThenLoad();
        }

        // ---------- permission + loading ----------

        /// <summary>Asks for the "spatial data" (USE_SCENE) permission, then loads the room.</summary>
        public void RequestPermissionThenLoad()
        {
#if UNITY_ANDROID && !UNITY_EDITOR
            if (UnityEngine.Android.Permission.HasUserAuthorizedPermission(ScenePermission))
            {
                LoadRoom();
                return;
            }

            Debug.Log("[RoomMeshExporter] Requesting scene permission...");
            var callbacks = new UnityEngine.Android.PermissionCallbacks();
            callbacks.PermissionGranted += _ => LoadRoom();
            callbacks.PermissionDenied += _ => Debug.LogError(
                "[RoomMeshExporter] Scene permission denied. Enable it in Settings > Privacy & Safety > App Permissions > Spatial data, then restart.");
            UnityEngine.Android.Permission.RequestUserPermission(ScenePermission, callbacks);
#else
            // Editor / Quest Link: no Android permission dialog.
            LoadRoom();
#endif
        }

        /// <summary>Loads the room from the headset. If none exists, MRUK starts Space Setup.</summary>
        public async void LoadRoom()
        {
            if (busy || MRUK.Instance == null) return;
            busy = true;
            try
            {
                var result = await MRUK.Instance.LoadSceneFromDevice(requestSceneCaptureIfNoDataFound: true);
                Debug.Log($"[RoomMeshExporter] LoadSceneFromDevice: {result}");
                if (result == MRUK.LoadDeviceResult.NoRoomsFound)
                    Debug.LogError("[RoomMeshExporter] No room found. Complete Space Setup (press B to start it).");
            }
            finally { busy = false; }
        }

        /// <summary>Opens the system Space Setup flow, then reloads the room (which triggers an export).</summary>
        public async void RunSpaceSetupThenLoad()
        {
            if (busy) return;
            busy = true;
            bool ok;
            try { ok = await OVRScene.RequestSpaceSetup(); }
            finally { busy = false; }
            Debug.Log($"[RoomMeshExporter] Space Setup finished: {ok}");
            LoadRoom();
        }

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

            string stamp = DateTime.Now.ToString("yyyyMMdd_HHmmss", Inv);
            string dir = Path.Combine(Application.persistentDataPath, "room_" + stamp);
            Directory.CreateDirectory(dir);

            string objPath = Path.Combine(dir, "room_mesh.obj");
            string jsonPath = Path.Combine(dir, "room_anchors.json");

            bool meshOk = WriteGlobalMeshObj(room, objPath);
            WriteAnchorsJson(room, jsonPath, meshOk ? "room_mesh.obj" : null);

            Debug.Log($"[RoomMeshExporter] Exported to {dir} (global mesh: {(meshOk ? "yes" : "MISSING")})");
        }

        // ---------- OBJ ----------

        private static bool WriteGlobalMeshObj(MRUKRoom room, string path)
        {
            MRUKAnchor meshAnchor = room.GlobalMeshAnchor;
            // GlobalMesh returns null (no anchor label) or an empty Mesh if the triangles are unavailable.
            Mesh mesh = meshAnchor != null ? meshAnchor.GlobalMesh : null;
            if (mesh == null || mesh.vertexCount == 0)
            {
                Debug.LogWarning("[RoomMeshExporter] No global mesh found. Check Space Setup and scene permission.");
                return false;
            }

            Matrix4x4 localToWorld = meshAnchor.transform.localToWorldMatrix;
            Vector3[] verts = mesh.vertices;
            int[] tris = mesh.triangles;

            var sb = new StringBuilder(verts.Length * 40 + tris.Length * 12);
            sb.AppendLine("# Quest 3 MRUK global mesh");
            sb.AppendLine("# Units: metres. Frame: right-handed, Z-up (X fwd, Y left, Z up), origin = Quest tracking origin.");
            sb.AppendLine($"# Vertices: {verts.Length}  Triangles: {tris.Length / 3}");
            sb.AppendLine("o room_mesh");

            foreach (Vector3 v in verts)
            {
                Vector3 p = ToZUp(localToWorld.MultiplyPoint3x4(v));
                sb.Append("v ").Append(F(p.x)).Append(' ').Append(F(p.y)).Append(' ').Append(F(p.z)).Append('\n');
            }

            // OBJ indices are 1-based; swap two indices to flip winding (handedness change).
            for (int i = 0; i < tris.Length; i += 3)
            {
                sb.Append("f ")
                  .Append(tris[i] + 1).Append(' ')
                  .Append(tris[i + 2] + 1).Append(' ')
                  .Append(tris[i + 1] + 1).Append('\n');
            }

            File.WriteAllText(path, sb.ToString());
            return true;
        }

        // ---------- JSON ----------

        [Serializable]
        private class AnchorRecord
        {
            public string name;
            public string labels;            // MRUK semantic labels, e.g. "FLOOR", "WALL_FACE", "TABLE"
            public float[] position;         // Z-up frame, metres
            public float[] rotation;         // Z-up frame, 3x3 row-major rotation matrix
            public float[] unityPosition;    // raw Unity world position (for debugging)
            public float[] unityRotation;    // raw Unity quaternion x,y,z,w
            public bool hasPlane;
            public float[] planeRect;        // anchor-local (Unity) x,y,width,height; plane lies in local XY, normal = local +Z
            public bool hasVolume;
            public float[] volumeCenter;     // anchor-local (Unity) bounds center
            public float[] volumeSize;       // anchor-local (Unity) bounds size
        }

        [Serializable]
        private class RoomRecord
        {
            public string exportedAt;
            public string unityVersion;
            public string frame = "metres, right-handed, Z-up: X=z_unity, Y=-x_unity, Z=y_unity";
            public string meshFile;
            public List<AnchorRecord> anchors = new List<AnchorRecord>();
        }

        private static void WriteAnchorsJson(MRUKRoom room, string path, string meshFile)
        {
            var rec = new RoomRecord
            {
                exportedAt = DateTime.Now.ToString("o", Inv),
                unityVersion = Application.unityVersion,
                meshFile = meshFile
            };

            foreach (MRUKAnchor a in room.Anchors)
            {
                Transform t = a.transform;
                Vector3 pos = ToZUp(t.position);
                Matrix4x4 r = UnityToZUp * Matrix4x4.Rotate(t.rotation) * UnityToZUp.transpose;

                var ar = new AnchorRecord
                {
                    name = a.name,
                    labels = a.Label.ToString(),
                    position = new[] { pos.x, pos.y, pos.z },
                    rotation = new[]
                    {
                        r.m00, r.m01, r.m02,
                        r.m10, r.m11, r.m12,
                        r.m20, r.m21, r.m22
                    },
                    unityPosition = new[] { t.position.x, t.position.y, t.position.z },
                    unityRotation = new[] { t.rotation.x, t.rotation.y, t.rotation.z, t.rotation.w },
                };

                if (a.PlaneRect.HasValue)
                {
                    Rect pr = a.PlaneRect.Value;
                    ar.hasPlane = true;
                    ar.planeRect = new[] { pr.x, pr.y, pr.width, pr.height };
                }
                if (a.VolumeBounds.HasValue)
                {
                    Bounds b = a.VolumeBounds.Value;
                    ar.hasVolume = true;
                    ar.volumeCenter = new[] { b.center.x, b.center.y, b.center.z };
                    ar.volumeSize = new[] { b.size.x, b.size.y, b.size.z };
                }

                rec.anchors.Add(ar);
            }

            File.WriteAllText(path, JsonUtility.ToJson(rec, true));
        }

        // ---------- helpers ----------

        private static Vector3 ToZUp(Vector3 u) => new Vector3(u.z, -u.x, u.y);

        private static string F(float f) => f.ToString("0.######", Inv);
    }
}
