# CAD 和工程题库

## 输入

VehicleCAD 的 `edition/index.json` 为记录数组，使用 `track` 和 `slot` 定位 `cases/<track>/<slot>/`。只收集该目录中的 `prompt.md`、参考图和可预览文件。保留题号前导零。装配题允许多个独立文件，按实际文件切换。纯文字题保留题面。用 `--case edit/034` 选择一题；也可直接把一个含 `prompt.md` 和几何文件的目录传给入口。

通用 `DATASET.INDEX.json` 或 `--catalog <index.json>` 采用以下重建约定。路径相对于工作区，各类下的 `items` 也可写成 `cases`。支持 `catalog` 代替 `categories`、`{"catalog":{"edit":["edit/034"]}}` 或含 `category`、`id`、`path` 的平铺数组。

```json
{"categories":[{"name":"edit","items":[{"id":"034","title":"面板","path":"cases/edit/034","images":["refs/034.png"]}]}]}
```

`--refs-dir` 与 `--figures-dir` 依次匹配 `<分类>/<编号>/`、`<分类>/<编号>.png` 或根目录下的同名图。类别横幅放在 `<refs-dir>/_dataset_banners/<分类>.jpg`。支持 JPEG、PNG、WebP。`--no-render` 仅构建题面和图片，`--workers` 控制转换进程数，`--cycles` 使用 Blender 棚灯主视图。默认使用正投影深度缓冲生成预览。`--max-tris` 可限制预览三角面，默认保留原网格。用相同输出目录重跑会校验并复用已有几何缓存。

## 几何范围

- STEP、STP、IGES、IGS 经 OpenCascade 读取，`--tolerance 0.1` 指定弦高公差。FCStd 直接读取归档中的 BREP，可能包含中间特征。缺少实体时尝试草图。`python scripts/step2stl.py <source> <out.stl>` 单独转换。毫米制输入在交付 GLB 中换算为米，预览坐标为 Y 向上。
- STL、OBJ、PLY、GLB 采用 trimesh，按场景变换合并。3DM 读取原生网格和带可用渲染网格的 Brep。VTK 读取 legacy PolyData 并三角化。USD、USDA、USDC 和 FBX 需要 Blender。没有可用单位的文件保留原始数值。
- URDF 展示关节零位与局部变换，网格资源放在 URDF 目录内。MuJoCo XML 展示 body、joint、fromto 及部分 equality 连杆骨架。KiCad、FCStd 草图、OpenVSP 翼段与 CPACS 点列由 `cad_render_svg.py` 提取可识别的线、孔、边界和截面。复杂曲线与材料为近似展示，源文件用于工程复核。
- 受信任的 CadQuery 脚本使用 `show_object` 或 `result` 输出，传 `--trust-code` 后在独立进程中执行。ShipD 适配约定为 `HullParameterization.py` 旁有含 45 个参数的 `design.csv`，类提供 `Hull_Parameterization(...).gen_stl(...)`。外部版本接口有差异时先核对脚本。

主视图及 GLB 位于 `site/assets/`。详查 `result.json` 和 `_work/cad-report.json`。选择器通过 `--case` 做完整匹配，找不到指定分类或题号即报错。将失败项留在报告，避免使用虚构几何作为替代。
