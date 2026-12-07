// ObjMeshWriter.cs
// Writes the MRUK global mesh to a Wavefront .obj in the Z-up frame (see ZUpFrame.cs).

using System.IO;
using System.Text;
using Meta.XR.MRUtilityKit;
using UnityEngine;

namespace SpaceOrigin.XRMeshExporter
{
    public static class ObjMeshWriter
    {
        /// <summary>Writes the room's global mesh to <paramref name="path"/>. Returns false if no mesh is available.</summary>
        public static bool WriteGlobalMesh(MRUKRoom room, string path)
        {
            MRUKAnchor meshAnchor = room.GlobalMeshAnchor;
            // GlobalMesh returns null (no anchor label) or an empty Mesh if the triangles are unavailable.
            Mesh mesh = meshAnchor != null ? meshAnchor.GlobalMesh : null;
            if (mesh == null || mesh.vertexCount == 0)
            {
                Debug.LogWarning("[RoomMeshExporter] No global mesh found. Check Space Setup and scene permission.");
                return false;
            }

            File.WriteAllText(path, BuildObj(mesh, meshAnchor.transform.localToWorldMatrix));
            return true;
        }

        /// <summary>Builds OBJ text for a mesh, transformed to world space and then to the Z-up frame.</summary>
        public static string BuildObj(Mesh mesh, Matrix4x4 localToWorld, string objectName = "room_mesh")
        {
            Vector3[] verts = mesh.vertices;
            int[] tris = mesh.triangles;

            var sb = new StringBuilder(verts.Length * 40 + tris.Length * 12);
            sb.AppendLine("# Quest 3 MRUK global mesh");
            sb.AppendLine("# Units: metres. Frame: right-handed, Z-up (X fwd, Y left, Z up), origin = Quest tracking origin.");
            sb.AppendLine($"# Vertices: {verts.Length}  Triangles: {tris.Length / 3}");
            sb.Append("o ").Append(objectName).Append('\n');

            foreach (Vector3 v in verts)
            {
                Vector3 p = ZUpFrame.ToZUp(localToWorld.MultiplyPoint3x4(v));
                sb.Append("v ")
                  .Append(ZUpFrame.F(p.x)).Append(' ')
                  .Append(ZUpFrame.F(p.y)).Append(' ')
                  .Append(ZUpFrame.F(p.z)).Append('\n');
            }

            // OBJ indices are 1-based; swap two indices to flip winding (handedness change).
            for (int i = 0; i < tris.Length; i += 3)
            {
                sb.Append("f ")
                  .Append(tris[i] + 1).Append(' ')
                  .Append(tris[i + 2] + 1).Append(' ')
                  .Append(tris[i + 1] + 1).Append('\n');
            }

            return sb.ToString();
        }
    }
}
