// IExportMenuView.cs
// View contract (MVP) for the export menu. The presenter only talks to this interface.

using System;
using UnityEngine;

namespace SpaceOrigin.XRMeshExporter.UI
{
    public interface IExportMenuView
    {
        event Action SpaceSetupClicked;
        event Action ExportClicked;
        event Action CloseClicked;

        bool IsVisible { get; }

        void Show(Vector3 position, Quaternion rotation);
        void Hide();

        void SetStatus(string text);
        void SetBusy(bool busy);

        /// <summary>Shows the highlighted "export finished" banner. <paramref name="success"/> false = warning style.</summary>
        void ShowExportResult(string title, string detail, bool success);
        void ClearExportResult();

        /// <summary>Moves the highlighted button by <paramref name="delta"/> (controller navigation).</summary>
        void MoveSelection(int delta);

        /// <summary>Presses the highlighted button.</summary>
        void SubmitSelection();

        /// <summary>Hit-tests a world-space ray against the menu. A hovered button becomes the selection.
        /// Returns true if the ray hits the menu; <paramref name="distance"/> is the hit distance.</summary>
        bool PointAt(Ray ray, out float distance, out bool overButton);
    }
}
