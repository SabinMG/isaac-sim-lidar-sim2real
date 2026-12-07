// MrukRoomLoader.cs
// MRUK bootstrap, scene permission request, room loading and Space Setup.
// Plain C# class (not a MonoBehaviour); RoomExportModel owns and drives it.

using System;
using Meta.XR.MRUtilityKit;
using UnityEngine;
using Object = UnityEngine.Object;

namespace SpaceOrigin.XRMeshExporter
{
    public class MrukRoomLoader
    {
        private const string ScenePermission = "com.oculus.permission.USE_SCENE";
        private bool busy;

        /// <summary>Human-readable progress messages (also logged).</summary>
        public event Action<string> StatusChanged;

        /// <summary>Raised when a load / Space Setup starts (true) or ends (false).</summary>
        public event Action<bool> BusyChanged;

        public bool IsBusy => busy;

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

            Report("Requesting scene permission...");
            var callbacks = new UnityEngine.Android.PermissionCallbacks();
            callbacks.PermissionGranted += _ => LoadRoom();
            callbacks.PermissionDenied += _ => ReportError(
                "Scene permission denied. Enable it in Settings > Privacy & Safety > App Permissions > Spatial data, then restart.");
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
            SetBusy(true);
            try
            {
                Report("Loading room...");
                var result = await MRUK.Instance.LoadSceneFromDevice(requestSceneCaptureIfNoDataFound: true);
                if (result == MRUK.LoadDeviceResult.NoRoomsFound)
                    ReportError("No room found. Run Space Setup first.");
                else
                    Report($"Room load: {result}");
            }
            finally { SetBusy(false); }
        }

        /// <summary>Opens the system Space Setup flow, then reloads the room (which triggers an export).</summary>
        public async void RunSpaceSetupThenLoad()
        {
            if (busy) return;
            SetBusy(true);
            bool ok;
            try
            {
                Report("Running Space Setup...");
                ok = await OVRScene.RequestSpaceSetup();
            }
            finally { SetBusy(false); }
            Report($"Space Setup finished: {ok}");
            LoadRoom();
        }

        private void SetBusy(bool value)
        {
            busy = value;
            BusyChanged?.Invoke(value);
        }

        private void Report(string msg)
        {
            Debug.Log("[RoomMeshExporter] " + msg);
            StatusChanged?.Invoke(msg);
        }

        private void ReportError(string msg)
        {
            Debug.LogError("[RoomMeshExporter] " + msg);
            StatusChanged?.Invoke(msg);
        }
    }
}
