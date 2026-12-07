// MrukRoomLoader.cs
// MRUK bootstrap, scene permission request, room loading and Space Setup.
// Plain C# class (not a MonoBehaviour); RoomMeshExporter owns and drives it.

using Meta.XR.MRUtilityKit;
using UnityEngine;

namespace SpaceOrigin.XRMeshExporter
{
    public class MrukRoomLoader
    {
        private const string ScenePermission = "com.oculus.permission.USE_SCENE";
        private bool busy;

        /// <summary>
        /// If the scene has no MRUK (the "MR Utility Kit" building block), create one.
        /// The GameObject starts inactive so MRUK.Awake doesn't run before its settings are set.
        /// Call from Awake.
        /// </summary>
        public static void EnsureMruk(bool loadSceneOnStartup)
        {
            if (Object.FindFirstObjectByType<MRUK>(FindObjectsInactive.Include) != null) return;

            var go = new GameObject("MRUK (auto)");
            go.SetActive(false);
            var mruk = go.AddComponent<MRUK>();
            mruk.SceneSettings = new MRUK.MRUKSettings
            {
                DataSource = MRUK.SceneDataSource.Device,
                LoadSceneOnStartup = loadSceneOnStartup
            };
            go.SetActive(true);
            Debug.Log("[RoomMeshExporter] No MRUK in scene, created one.");
        }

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
    }
}
