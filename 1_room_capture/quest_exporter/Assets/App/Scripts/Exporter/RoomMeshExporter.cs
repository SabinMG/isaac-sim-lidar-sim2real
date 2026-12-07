// RoomMeshExporter.cs
// Exports the Quest 3 room scan (MRUK global mesh) to .obj and the scene anchors to .json.
//
// Target: Unity 6000.3, Meta XR Core SDK 209.0.0 + MR Utility Kit (MRUK) 209.0.0.
// MRUK API names (GlobalMeshAnchor, Anchor.GlobalMesh, Anchor.Label) changed across releases;
// if this does not compile, check the MRUK version you installed.
//
// This is the only MonoBehaviour and acts as the composition root: it builds the MVP triad
// and forwards controller input to the presenter.
//   Exporter/RoomExportModel    - Model: room loading + export (uses the helpers below)
//   Exporter/MrukRoomLoader     - MRUK bootstrap, scene permission, room loading, Space Setup
//   Exporter/ObjMeshWriter      - global mesh -> .obj
//   Exporter/AnchorJsonWriter   - scene anchors -> .json
//   Exporter/ZUpFrame           - Unity (Y-up, left-handed) -> Z-up right-handed conversion (frame documented there)
//   UI/ExportMenuView           - View: UI Toolkit world-space menu
//   UI/ExportMenuPresenter      - Presenter: view <-> model
//   UI/ControllerRay            - laser pointer line (visual only)
// The origin is the Quest tracking-space origin at app start (arbitrary per session);
// the floor anchor pose in the JSON can be used to re-level / re-origin later.
//
// Controls: A or B opens/closes the menu in front of you. Point with the right-controller ray
// (or thumbstick up/down) to select, index trigger to press.

using Meta.XR.MRUtilityKit;
using SpaceOrigin.XRMeshExporter.UI;
using UnityEngine;
using UnityEngine.UIElements;

namespace SpaceOrigin.XRMeshExporter
{
    public class RoomMeshExporter : MonoBehaviour
    {
        [Header("Export")]
        [Tooltip("Export automatically once MRUK has loaded the room.")]
        [SerializeField] private bool exportOnSceneLoaded = true;

        [Tooltip("Request the scene permission and load the room from this script. " +
                 "Turn OFF 'Load Scene On Startup' on MRUK and the Scene permission request on OVRManager when using this.")]
        [SerializeField] private bool requestPermissionAndLoad = true;

        [Header("Menu")]
        [Tooltip("Controller buttons that open/close the menu.")]
        [SerializeField] private OVRInput.Button[] menuButtons = { OVRInput.Button.One, OVRInput.Button.Two };

        [Tooltip("PanelSettings asset with Render Mode = World Space (Assets > Create > UI Toolkit > Panel Settings Asset). " +
                 "Without it the menu is disabled; export still works.")]
        [SerializeField] private PanelSettings panelSettings;

        [Tooltip("Distance of the menu in front of the head, metres.")]
        [SerializeField] private float menuDistance = 0.6f;

        [Tooltip("Vertical offset of the menu from eye height, metres.")]
        [SerializeField] private float menuHeightOffset = -0.1f;

        [Tooltip("Must equal 'Pixels Per Unit' on the Panel Settings asset (used for controller-ray hit tests).")]
        [SerializeField] private float panelPixelsPerUnit = 1000f;

        [Tooltip("Length of the controller ray when it hits nothing, metres.")]
        [SerializeField] private float rayLength = 2f;

        private IRoomExportModel model;
        private ExportMenuView view;
        private ExportMenuPresenter presenter;
        private ControllerRay ray;
        private OVRCameraRig rig;

        private void Awake()
        {
            // When this script loads the room itself, the auto-created MRUK must not load on startup.
            MrukRoomLoader.EnsureMruk(loadSceneOnStartup: !requestPermissionAndLoad);

            model = new RoomExportModel();

            if (panelSettings == null)
            {
                Debug.LogError("[RoomMeshExporter] Menu disabled: assign a PanelSettings asset with Render Mode = World Space " +
                               "(Assets > Create > UI Toolkit > Panel Settings Asset). Use the 'Export Now' context menu meanwhile.");
                return;
            }
            view = ExportMenuView.Create(panelSettings, panelPixelsPerUnit);
            presenter = new ExportMenuPresenter(view, model);
            ray = new ControllerRay();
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
                model.RequestPermissionThenLoad();
        }

        private void Update()
        {
            if (presenter == null) return;

            foreach (OVRInput.Button b in menuButtons)
            {
                if (OVRInput.GetDown(b))
                {
                    GetMenuPose(out Vector3 pos, out Quaternion rot);
                    presenter.ToggleMenu(pos, rot);
                    break;
                }
            }

            if (!presenter.IsMenuVisible)
            {
                ray.Hide();
                return;
            }

            UpdateRay();

            if (OVRInput.GetDown(OVRInput.Button.PrimaryThumbstickUp) ||
                OVRInput.GetDown(OVRInput.Button.SecondaryThumbstickUp))
                presenter.Navigate(-1);
            if (OVRInput.GetDown(OVRInput.Button.PrimaryThumbstickDown) ||
                OVRInput.GetDown(OVRInput.Button.SecondaryThumbstickDown))
                presenter.Navigate(+1);
            if (OVRInput.GetDown(OVRInput.Button.PrimaryIndexTrigger) ||
                OVRInput.GetDown(OVRInput.Button.SecondaryIndexTrigger))
                presenter.Submit();
        }

        private void OnDestroy()
        {
            presenter?.Dispose();
            view?.Destroy();
            ray?.Destroy();
        }

        /// <summary>Right-controller ray: hovering a button selects it, the trigger (below) presses it.</summary>
        private void UpdateRay()
        {
            Transform hand = GetRig()?.rightControllerAnchor;
            if (hand == null)
            {
                ray.Hide();
                return;
            }

            var r = new Ray(hand.position, hand.forward);
            bool hit = presenter.Point(r, out float distance, out bool overButton);
            ray.Draw(r.origin, r.direction, hit ? distance : rayLength, overButton);
        }

        /// <summary>A pose in front of the user's head, level with the floor, facing the user.</summary>
        private void GetMenuPose(out Vector3 position, out Quaternion rotation)
        {
            Transform head = GetHead();

            Vector3 forward = Vector3.ProjectOnPlane(head.forward, Vector3.up);
            if (forward.sqrMagnitude < 1e-4f) forward = Vector3.ProjectOnPlane(head.up, Vector3.up); // looking straight up/down
            forward.Normalize();

            position = head.position + forward * menuDistance + Vector3.up * menuHeightOffset;
            // Panel +Z points away from the viewer (same as a world-space uGUI Canvas), so it faces the head.
            Vector3 away = Vector3.ProjectOnPlane(position - head.position, Vector3.up);
            rotation = Quaternion.LookRotation(away.sqrMagnitude > 1e-4f ? away.normalized : forward, Vector3.up);
        }

        /// <summary>The tracked head: OVRCameraRig's CenterEyeAnchor. Camera.main is ambiguous here
        /// (LeftEyeAnchor is also tagged MainCamera), so it is only a fallback.</summary>
        private Transform GetHead()
        {
            OVRCameraRig r = GetRig();
            if (r != null && r.centerEyeAnchor != null) return r.centerEyeAnchor;
            Camera cam = Camera.main;
            return cam != null ? cam.transform : transform;
        }

        private OVRCameraRig GetRig()
        {
            if (rig == null) rig = FindFirstObjectByType<OVRCameraRig>();
            return rig;
        }

        // Public entry points kept so they can still be hooked up from UnityEvents / other scripts.
        public void RequestPermissionThenLoad() => model.RequestPermissionThenLoad();
        public void LoadRoom() => model.LoadRoom();
        public void RunSpaceSetupThenLoad() => model.RunSpaceSetupThenLoad();

        [ContextMenu("Export Now")]
        public void Export() => model.Export();
    }
}
