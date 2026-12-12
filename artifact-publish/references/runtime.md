# 运行与发布

## 环境

主入口使用 Python 3.12。优先复用现有环境，检查 `CADQUERY_PYTHON` 及 Codex 主目录下的 `toolchains/artifact-publish`。Windows 解释器位置为 `Scripts/python.exe`，macOS 和 Linux 为 `bin/python`。Blender 独立环境可放在同级的 `artifact-publish-bpy`，将其解释器路径传给 `BLENDER_PYTHON`。只给当前进程设置变量。

新环境可用以下方式准备。在技能目录运行，按平台替换解释器路径。

```bash
python3.12 -m venv <env>
<env>/bin/python -m pip install -r scripts/requirements.txt
<env>/bin/python -m playwright install chromium
```

- 静态站点和路由预检仅需标准库。CAD 依赖 OCP、trimesh、NumPy、Numba 等。执行受信任的 CadQuery 脚本时另装 `cadquery>=2.5,<2.7`。Windows 建议设置进程级 `PYTHONUTF8=1`。
- `BLENDER` 指向 Blender 可执行文件，或 `BLENDER_PYTHON` 指向装有 `bpy` 的解释器，后者优先。已适配 Blender 4.5，可用独立 Python 3.11 安装 `bpy==4.5.*`。`FFMPEG` 和 `FFPROBE` 可指定视频工具绝对路径。ffmpeg 还可使用 imageio-ffmpeg 自带版本。
- `CHROME` 可指定浏览器。检查脚本支持本地站点目录或已发布 URL，默认启用 SwiftShader。本地检查仅允许请求该回环站点。`--game --delay 45` 等待游戏画布，结合 `--screenshot` 检查首屏和控制台。画布出现后仍需根据游戏目标核对画面与操作。
- 站点自带 `@google/model-viewer` 4.2.0 的 `dist/model-viewer.min.js` 和 Three.js 0.182.0 所带 glTF Draco 解码器。保留 `assets/vendor` 中的上游许可证。仅含真实模型的页面引入查看器，Draco 资源按 GLB 扩展打包。

## 游戏导出

Unity 通过 `UNITY` 指定装好 WebGL 模块且已激活的编辑器。`python scripts/compile_unity_webgl.py <project> <dir>` 复制 Assets、Packages、ProjectSettings，注入编辑器脚本，优先选用启用的场景。已有桌面构建需包含 `.x86_64` 或 `.exe` 和同名 `_Data/`。验证截图与视频可放在 `screenshots/`、`gameplay/`、`verification/`。发布已有 WebGL 时传构建根目录。

Godot 通过 `GODOT` 或 `--godot` 指向 Godot 4 standard，使用同版本官方导出模板。工作副本启用兼容渲染、Web 单线程或本地未签名 macOS 包。Web 导出检查 HTML、JS、WASM、PCK，macOS 检查包内可执行文件与 Info.plist。签名、公证及真机启动单独验证。

```bash
python scripts/web_export.py <project> <dir> --godot <engine>
python scripts/native_export.py macos <dir> my_game=<project> --godot <engine>
```

## 线上交付

只对获准上传的成品目录发布。静态模式会复制目录中的常规文件，跳过隐藏文件、链接、`node_modules`、`inspection` 和常见密钥文件。站点源目录须事先整理，确认没有无关文档、密钥及私有数据。先以 `--no-deploy` 构建，复核后用单独输出目录对已验收的 `site` 运行 `python scripts/publish_artifact.py <site> --out <release> --name <slug> --deploy`。`--deploy` 在缺少凭据时会明确失败。凭据由环境注入。

`deployment.py` 根据照片重建 DeploymentService v1 协议。将 `site/` 内容压缩到 ZIP 根部，调用 PrepareCodeUpload，按预签名地址和返回头 PUT 文件，再以 codeRef 和 requestId 调用 Deploy。凭据仅随两个控制面请求发送。验活使用 GET，Unity 额外检查 wasm。成功后读取 `deployment.json` 和 `LIVE` 输出。若部署返回地址但验活失败，先复查同一地址，避免重发创建请求。验活只能证明当前网络可达，VPC 域名可能要求办公网或 VPN。原内部镜像、verifier 与批量服务需要原平台环境。
