using System;
using System.IO;
using System.Linq;
using UnityEditor;
using UnityEditor.Build.Reporting;

public static class WebGLBuildCmd
{
    public static void Build()
    {
        var scenes = EditorBuildSettings.scenes.Where(scene => scene.enabled)
            .Select(scene => scene.path).ToArray();
        if (scenes.Length == 0)
            scenes = Directory.GetFiles("Assets", "*.unity", SearchOption.AllDirectories)
                .OrderBy(path => path).Select(path => path.Replace('\\', '/')).ToArray();
        if (scenes.Length == 0) throw new InvalidOperationException("Missing scene");
        PlayerSettings.WebGL.decompressionFallback = true;
        var report = BuildPipeline.BuildPlayer(scenes, "Build/WebGL", BuildTarget.WebGL, BuildOptions.None);
        if (report.summary.result != BuildResult.Succeeded)
            throw new InvalidOperationException(report.summary.result.ToString());
    }
}
