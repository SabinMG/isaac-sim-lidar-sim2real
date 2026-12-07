// ControllerRay.cs
// Minimal laser pointer visual: a LineRenderer from the controller to whatever it hits.
// Pure visual; hit testing is done by the menu view (ExportMenuView.PointAt).

using UnityEngine;
using UnityEngine.Rendering;

namespace SpaceOrigin.XRMeshExporter.UI
{
    public class ControllerRay
    {
        private static readonly Color IdleColor = new Color(1f, 1f, 1f, 0.5f);
        private static readonly Color HoverColor = new Color(0.31f, 0.67f, 1f, 1f);

        private readonly LineRenderer line;

        public ControllerRay(float width = 0.004f)
        {
            var go = new GameObject("Controller Ray");
            line = go.AddComponent<LineRenderer>();
            line.useWorldSpace = true;
            line.positionCount = 2;
            line.startWidth = width;
            line.endWidth = width * 0.5f;
            line.numCapVertices = 4;
            line.shadowCastingMode = ShadowCastingMode.Off;
            line.receiveShadows = false;
            // Sprites/Default is always included in builds and renders unlit in URP.
            Shader shader = Shader.Find("Sprites/Default") ?? Shader.Find("Universal Render Pipeline/Unlit");
            line.material = new Material(shader);
            line.enabled = false;
        }

        public void Draw(Vector3 origin, Vector3 direction, float length, bool highlight)
        {
            Color c = highlight ? HoverColor : IdleColor;
            line.startColor = c;
            line.endColor = c;
            line.SetPosition(0, origin);
            line.SetPosition(1, origin + direction * length);
            line.enabled = true;
        }

        public void Hide() => line.enabled = false;

        public void Destroy()
        {
            if (line != null) Object.Destroy(line.gameObject);
        }
    }
}
