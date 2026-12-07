// AnchorJsonWriter.cs
// Writes MRUK scene anchors (labels, poses, plane/volume extents) to JSON.
// Poses are given both in the Z-up frame (see ZUpFrame.cs) and raw Unity world space.

using System;
using System.Collections.Generic;
using System.IO;
using Meta.XR.MRUtilityKit;
using UnityEngine;

namespace SpaceOrigin.XRMeshExporter
{
    public static class AnchorJsonWriter
    {
        [Serializable]
        public class AnchorRecord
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
        public class RoomRecord
        {
            public string exportedAt;
            public string unityVersion;
            public string frame = ZUpFrame.Description;
            public string meshFile;
            public List<AnchorRecord> anchors = new List<AnchorRecord>();
        }

        /// <summary>Writes all anchors of <paramref name="room"/> to <paramref name="path"/>.
        /// <paramref name="meshFile"/> is the relative OBJ file name, or null if the mesh was not exported.</summary>
        public static void Write(MRUKRoom room, string path, string meshFile)
        {
            var rec = new RoomRecord
            {
                exportedAt = DateTime.Now.ToString("o", ZUpFrame.Inv),
                unityVersion = Application.unityVersion,
                meshFile = meshFile
            };

            foreach (MRUKAnchor a in room.Anchors)
                rec.anchors.Add(ToRecord(a));

            File.WriteAllText(path, JsonUtility.ToJson(rec, true));
        }

        public static AnchorRecord ToRecord(MRUKAnchor a)
        {
            Transform t = a.transform;
            Vector3 pos = ZUpFrame.ToZUp(t.position);

            var ar = new AnchorRecord
            {
                name = a.name,
                labels = a.Label.ToString(),
                position = new[] { pos.x, pos.y, pos.z },
                rotation = ZUpFrame.ToZUpRotationRowMajor(t.rotation),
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

            return ar;
        }
    }
}
