// ExportMenuPresenter.cs
// Presenter (MVP): routes view events to the model and model events back to the view.
// Knows nothing about UI Toolkit or controller buttons.

using System;
using UnityEngine;

namespace SpaceOrigin.XRMeshExporter.UI
{
    public class ExportMenuPresenter : IDisposable
    {
        private readonly IExportMenuView view;
        private readonly IRoomExportModel model;

        public ExportMenuPresenter(IExportMenuView view, IRoomExportModel model)
        {
            this.view = view;
            this.model = model;

            view.SpaceSetupClicked += OnSpaceSetupClicked;
            view.ExportClicked += OnExportClicked;
            view.CloseClicked += HideMenu;
            model.StatusChanged += view.SetStatus;
            model.BusyChanged += view.SetBusy;
            model.ExportCompleted += OnExportCompleted;

            view.SetBusy(model.IsBusy);
            view.SetStatus("Ready");
            view.Hide();
        }

        public bool IsMenuVisible => view.IsVisible;

        /// <summary>Opens the menu at the given pose, or closes it if already open.</summary>
        public void ToggleMenu(Vector3 position, Quaternion rotation)
        {
            if (view.IsVisible) HideMenu();
            else view.Show(position, rotation);
        }

        /// <summary>Closing the menu also clears the "Export complete" banner, so it is seen once.</summary>
        private void HideMenu()
        {
            view.Hide();
            view.ClearExportResult();
        }

        public void Navigate(int delta)
        {
            if (view.IsVisible) view.MoveSelection(delta);
        }

        public void Submit()
        {
            if (view.IsVisible) view.SubmitSelection();
        }

        /// <summary>Controller ray hover. Returns true if the ray hits the open menu.</summary>
        public bool Point(Ray ray, out float distance, out bool overButton)
        {
            distance = 0f;
            overButton = false;
            return view.IsVisible && view.PointAt(ray, out distance, out overButton);
        }

        private void OnSpaceSetupClicked()
        {
            if (model.IsBusy) return;
            view.ClearExportResult();
            model.RunSpaceSetupThenLoad();
        }

        private void OnExportClicked()
        {
            if (!model.IsBusy) model.Export();
        }

        private void OnExportCompleted(ExportResult r)
        {
            string folder = System.IO.Path.GetFileName(r.Directory);
            if (r.MeshExported)
                view.ShowExportResult("Export complete", folder, true);
            else
                view.ShowExportResult("Exported anchors only", folder + "\nGlobal mesh missing", false);
        }

        public void Dispose()
        {
            view.SpaceSetupClicked -= OnSpaceSetupClicked;
            view.ExportClicked -= OnExportClicked;
            view.CloseClicked -= HideMenu;
            model.StatusChanged -= view.SetStatus;
            model.BusyChanged -= view.SetBusy;
            model.ExportCompleted -= OnExportCompleted;
        }
    }
}
