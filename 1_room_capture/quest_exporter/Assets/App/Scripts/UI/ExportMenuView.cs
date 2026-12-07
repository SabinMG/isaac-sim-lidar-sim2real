// ExportMenuView.cs
// View (MVP): UI Toolkit world-space panel with "Space Setup", "Export" and "Close" buttons + a status line.
// Requires Unity 6.2+ (world-space UI Toolkit panels). Tested target: Unity 6000.3.
//
// Input: buttons react to pointer clicks where UI Toolkit receives them (e.g. Editor), and to
// controller navigation via MoveSelection / SubmitSelection, which the composition root drives
// from OVRInput (thumbstick + trigger). That keeps the menu usable without a UI ray setup.

using System;
using System.Collections.Generic;
using UnityEngine;
using UnityEngine.UIElements;
using Object = UnityEngine.Object;

namespace SpaceOrigin.XRMeshExporter.UI
{
    public class ExportMenuView : IExportMenuView
    {
        private const string LayoutResource = "ExportMenu"; // UI/Resources/ExportMenu.uxml
        private const string SelectedClass = "selected";
        // Panel size in UI pixels: menu width (480, see .uss) x room for the tallest menu state.
        private static readonly Vector2 PanelSize = new Vector2(480f, 600f);

        private readonly GameObject go;
        private readonly float pixelsPerUnit;
        private readonly VisualElement root;
        private readonly VisualElement menu;
        private readonly Label status;
        private readonly VisualElement result;
        private readonly Label resultTitle;
        private readonly Label resultDetail;
        private readonly Button spaceSetupButton;
        private readonly Button exportButton;
        private readonly List<Button> buttons;
        private int selected;
        private bool visible;

        public event Action SpaceSetupClicked;
        public event Action ExportClicked;
        public event Action CloseClicked;

        public bool IsVisible => visible;

        /// <param name="panelSettings">A PanelSettings asset with Render Mode = World Space.
        /// (In Unity 6000.3 the render mode is only settable on the asset, not from code.)</param>
        /// World size comes from the asset's Pixels Per Unit (1000 => the 480 px menu is 48 cm wide).
        /// <param name="pixelsPerUnit">Must equal the asset's Pixels Per Unit (not readable from code); used for ray hit tests.</param>
        public static ExportMenuView Create(PanelSettings panelSettings, float pixelsPerUnit)
        {
            if (panelSettings == null)
                throw new ArgumentNullException(nameof(panelSettings));

            var tree = Resources.Load<VisualTreeAsset>(LayoutResource);
            if (tree == null)
                throw new InvalidOperationException($"[ExportMenuView] Missing Resources/{LayoutResource}.uxml");

            // Inactive while configuring so UIDocument builds its tree once, with the right settings.
            var go = new GameObject("Export Menu (UI)");
            go.SetActive(false);
            var doc = go.AddComponent<UIDocument>();
            doc.panelSettings = panelSettings;
            doc.visualTreeAsset = tree;
            // Fixed panel size with the menu centred inside it, so the pivot (panel centre) is the
            // menu centre. Dynamic sizing measured an invisible root box and shifted the menu sideways.
            doc.worldSpaceSizeMode = UIDocument.WorldSpaceSizeMode.Fixed;
            doc.worldSpaceSize = PanelSize;
            doc.pivot = Pivot.Center;
            go.SetActive(true);

            VisualElement root = doc.rootVisualElement;
            root.style.width = PanelSize.x;
            root.style.height = PanelSize.y;
            root.style.justifyContent = Justify.Center;
            root.style.alignItems = Align.Center;

            return new ExportMenuView(go, root, pixelsPerUnit, panelSettings.themeStyleSheet == null);
        }

        private ExportMenuView(GameObject go, VisualElement root, float pixelsPerUnit, bool needsFallbackFont)
        {
            this.go = go;
            this.root = root;
            this.pixelsPerUnit = pixelsPerUnit;

            // Without a theme, UI Toolkit has no default font and text would not render.
            if (needsFallbackFont)
            {
                var font = Resources.GetBuiltinResource<Font>("LegacyRuntime.ttf");
                root.style.unityFontDefinition = new StyleFontDefinition(FontDefinition.FromFont(font));
            }

            menu = root.Q<VisualElement>("menu");
            status = root.Q<Label>("status");
            result = root.Q<VisualElement>("result");
            resultTitle = root.Q<Label>("result-title");
            resultDetail = root.Q<Label>("result-detail");
            spaceSetupButton = root.Q<Button>("space-setup");
            exportButton = root.Q<Button>("export");
            var closeButton = root.Q<Button>("close");

            spaceSetupButton.clicked += () => SpaceSetupClicked?.Invoke();
            exportButton.clicked += () => ExportClicked?.Invoke();
            closeButton.clicked += () => CloseClicked?.Invoke();

            buttons = new List<Button> { spaceSetupButton, exportButton, closeButton };
        }

        public void Show(Vector3 position, Quaternion rotation)
        {
            go.transform.SetPositionAndRotation(position, rotation);
            menu.style.display = DisplayStyle.Flex;
            visible = true;
            Select(0);
        }

        public void Hide()
        {
            menu.style.display = DisplayStyle.None;
            visible = false;
        }

        public void SetStatus(string text) => status.text = text;

        public void ShowExportResult(string title, string detail, bool success)
        {
            resultTitle.text = title;
            resultDetail.text = detail;
            result.EnableInClassList("result--ok", success);
            result.EnableInClassList("result--warn", !success);
            result.style.display = DisplayStyle.Flex;
        }

        public void ClearExportResult() => result.style.display = DisplayStyle.None;

        public void SetBusy(bool busy)
        {
            spaceSetupButton.SetEnabled(!busy);
            exportButton.SetEnabled(!busy);
        }

        public void MoveSelection(int delta)
        {
            int n = buttons.Count;
            Select(((selected + delta) % n + n) % n);
        }

        public void SubmitSelection()
        {
            Button b = buttons[selected];
            if (!b.enabledSelf) return;
            if (b == spaceSetupButton) SpaceSetupClicked?.Invoke();
            else if (b == exportButton) ExportClicked?.Invoke();
            else CloseClicked?.Invoke();
        }

        public bool PointAt(Ray ray, out float distance, out bool overButton)
        {
            overButton = false;
            distance = 0f;
            if (!visible) return false;

            // Intersect with the panel plane (the panel lies in the GameObject's local XY plane).
            Transform t = go.transform;
            if (!new Plane(t.forward, t.position).Raycast(ray, out distance)) return false;
            Vector3 local = t.InverseTransformPoint(ray.GetPoint(distance)); // metres from panel centre

            // Metres -> panel pixels: origin top-left, Y down.
            var p = new Vector2(PanelSize.x * 0.5f + local.x * pixelsPerUnit,
                                PanelSize.y * 0.5f - local.y * pixelsPerUnit);
            if (!menu.ContainsPoint(root.ChangeCoordinatesTo(menu, p))) return false;

            for (int i = 0; i < buttons.Count; i++)
            {
                Button b = buttons[i];
                if (!b.enabledInHierarchy || !b.ContainsPoint(root.ChangeCoordinatesTo(b, p))) continue;
                if (i != selected) Select(i);
                overButton = true;
                break;
            }
            return true;
        }

        private void Select(int index)
        {
            buttons[selected].RemoveFromClassList(SelectedClass);
            selected = index;
            buttons[selected].AddToClassList(SelectedClass);
        }

        public void Destroy()
        {
            if (go != null) Object.Destroy(go);
        }
    }
}
