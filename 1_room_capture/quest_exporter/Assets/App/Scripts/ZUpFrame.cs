// ZUpFrame.cs
// Unity -> ROS / Isaac Sim coordinate conversion and number formatting shared by the writers.
//
// Output frame: metres, right-handed, Z-up (ROS / Isaac Sim convention).
//   Unity (left-handed, Y-up): x = right, y = up, z = forward
//   Output (right-handed, Z-up): X = forward, Y = left, Z = up
//   X =  z_unity
//   Y = -x_unity
//   Z =  y_unity
// This is a reflection (det = -1), so mesh triangle winding must be flipped to keep normals outward.

using System.Globalization;
using UnityEngine;

namespace SpaceOrigin.XRMeshExporter
{
    public static class ZUpFrame
    {
        public const string Description = "metres, right-handed, Z-up: X=z_unity, Y=-x_unity, Z=y_unity";

        public static readonly CultureInfo Inv = CultureInfo.InvariantCulture;

        // Unity -> Z-up right-handed change of basis.
        private static readonly Matrix4x4 UnityToZUp = new Matrix4x4(
            new Vector4(0f, -1f, 0f, 0f),  // column 0: image of unity x
            new Vector4(0f, 0f, 1f, 0f),   // column 1: image of unity y
            new Vector4(1f, 0f, 0f, 0f),   // column 2: image of unity z
            new Vector4(0f, 0f, 0f, 1f));

        /// <summary>Converts a Unity point/direction to the Z-up right-handed frame.</summary>
        public static Vector3 ToZUp(Vector3 u) => new Vector3(u.z, -u.x, u.y);

        /// <summary>Converts a Unity rotation to a Z-up 3x3 rotation matrix, row-major.</summary>
        public static float[] ToZUpRotationRowMajor(Quaternion q)
        {
            Matrix4x4 r = UnityToZUp * Matrix4x4.Rotate(q) * UnityToZUp.transpose;
            return new[]
            {
                r.m00, r.m01, r.m02,
                r.m10, r.m11, r.m12,
                r.m20, r.m21, r.m22
            };
        }

        /// <summary>Formats a float with invariant culture and up to 6 decimals (micrometre precision).</summary>
        public static string F(float f) => f.ToString("0.######", Inv);
    }
}
