# 场景、轨迹与视频

`--trajectory <path.jsonl>` 读取逐行消息、嵌套 `message` 或 `messages`，识别 text、image、tool_use、tool_result。首次真实用户文本作为需求，结合保存点和工作区修改时间选择最终场景。排除测试图、对照图、视口、输入和长帧序列，按总结提及、轨迹事件和文件时间排序，内容去重后保留至多 12 张。检查 `_work/trajectory.json`、引用图及最终渲染，确认它们符合用户希望展示的内容。

场景站点记录源文件名、大小、SHA-256，收集 README 和总结点名的 Python 文件，最多展示 4 段视频。超过 50 MiB 的视频或 MOV 转为 H.264。独立视频模式用 ffprobe 读取时长和尺寸，按 12 个区间中点抽帧，生成最长边 960 的 H.264 CRF 25、AAC 96k、faststart 预览。

## 预览与导出

- 独立 `.blend` 或 CAD `--shots-only` 默认 8 个环绕角度、1 个顶视、最多 3 个部件各 5 个特写。`ARTIFACT_RES`、`ARTIFACT_SAMPLES`、`ARTIFACT_RENDER_THREADS`、`ARTIFACT_DETAIL_COUNT` 控制开销。`ARTIFACT_STATIC_CAD=1` 使用统一材质。支持 `blender -b scene.blend -P scripts/shot_artifact.py -- NONE <dir> 8`。纯 CAD 在没有 Blender 时可用软件光栅化。
- 轨迹模式保留相机、动画与默认能量最高的 12 盏灯。`--light` 为大型场景限制面数和细分。通过 `GLB_EXTRA_ARGS` 传 `--max-lights`、`--max-triangles`、`--decimate`、`--decimate-threshold`、`--subsurf-cap`、`--curve-resolution`、`--bevel-resolution`、`--curve-point-decimate`、`--animations`、`--no-animations`、`--draco`。面数上限是按原始网格估计的目标，骨骼和形态键会影响实际简化结果。查 `_work/glb_stats.json` 的裁剪记录及实际扩展。
- `_work/render_params.json` 记录相机、引擎、灯光及颜色管理。初始曝光取 `0.12 × 2^EV`，有场景灯时额外乘 0.005。AgX、Filmic 与其他变换分别映射到 agx、aces 和 neutral。用浏览器比较参考图与截图的中位亮度，最多 5 轮，误差在 10% 内记作 matched。缺少参考或环境时查看 `_work/calibration.json` 中的 `CALIBRATE_SKIP`。实时 WebGL 预览与离线渲染存在差异，保真判断以交付渲染为准。

## 批次

用户明确要求批量时才用 `python scripts/batch_blend_deploy.py --manifest jobs.jsonl --out-root <out> --concurrency 2 --no-deploy`。每行形如 `{"id":"example","artifact_tar":"scene.tar.gz","trajectory_path":"trace.jsonl"}`，也接受 `task_id` 和 `workspace_code_tar`。路径相对清单文件，任务编号必须唯一。归档需包含可信的普通文件与目录。结果按行写入 `results.jsonl`，成功且输入指纹匹配时复用。线上批次需显式传 `--deploy`。
