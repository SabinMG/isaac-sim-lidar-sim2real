// RoomExportModel.cs
// Model (MVP): room loading + export. No UI, no input; reports progress through events.

using System;
using System.IO;
using Meta.XR.MRUtilityKit;
using UnityEngine;

namespace SpaceOrigin.XRMeshExporter
{
    public readonly struct ExportResult
    {
        public readonly string Directory;
        public readonly bool MeshExported;

        public ExportResult(string directory, bool meshExported)
        {
            Directory = directory;
            MeshExported = meshExported;
        }
    }

    public interface IRoomExportModel
    {
        event Action<string> StatusChanged;
        event Action<bool> BusyChanged;
        /// <summary>Raised after files were written (manual or automatic export).</summary>
        event Action<ExportResult> ExportCompleted;
        bool IsBusy { get; }

        void RequestPermissionThenLoad();
        void LoadRoom();
        void RunSpaceSetupThenLoad();

        /// <summary>Exports the current room. Returns the output directory, or null on failure.</summary>
        string Export();
    }

    public class RoomExportModel : IRoomExportModel
    {
        public const string MeshFileName = "room_mesh.obj";
        public const string AnchorsFileName = "room_anchors.json";

        private readonly MrukRoomLoader loader = new MrukRoomLoader();

        public event Action<string> StatusChanged;
        public event Action<bool> BusyChanged;
        public event Action<ExportResult> ExportCompleted;

        public bool IsBusy => loader.IsBusy;

        public RoomExportModel()
        {
            loader.StatusChanged += msg => StatusChanged?.Invoke(msg);
            loader.BusyChanged += b => BusyChanged?.Invoke(b);
        }

        public void RequestPermissionThenLoad() => loader.RequestPermissionThenLoad();
        public void LoadRoom() => loader.LoadRoom();
        public void RunSpaceSetupThenLoad() => loader.RunSpaceSetupThenLoad();

        public string Export()
        {
            if (MRUK.Instance == null)
            {
                ReportError("No MRUK in scene. Add the MRUK prefab (Building Blocks > MR Utility Kit).");
                return null;
            }
            MRUKRoom room = MRUK.Instance.GetCurrentRoom();
            if (room == null)
            {
                ReportError("No room loaded. Run Space Setup first.");
                return null;
            }

            string dir = CreateExportDirectory();
            bool meshOk = ObjMeshWriter.WriteGlobalMesh(room, Path.Combine(dir, MeshFileName));
            AnchorJsonWriter.Write(room, Path.Combine(dir, AnchorsFileName), meshOk ? MeshFileName : null);

            Debug.Log($"[RoomMeshExporter] Exported to {dir} (global mesh: {(meshOk ? "yes" : "MISSING")})");
            StatusChanged?.Invoke(meshOk
                ? $"Exported {Path.GetFileName(dir)}"
                : $"Exported {Path.GetFileName(dir)} (anchors only, global mesh MISSING)");
            ExportCompleted?.Invoke(new ExportResult(dir, meshOk));
            return dir;
        }

        private static string CreateExportDirectory()
        {
            string stamp = DateTime.Now.ToString("yyyyMMdd_HHmmss", ZUpFrame.Inv);
            string dir = Path.Combine(Application.persistentDataPath, "room_" + stamp);
            Directory.CreateDirectory(dir);
            return dir;
        }

        private void ReportError(string msg)
        {
            Debug.LogError("[RoomMeshExporter] " + msg);
            StatusChanged?.Invoke(msg);
        }
    }
}
