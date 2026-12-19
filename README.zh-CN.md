# SB3UGS Agent Live 中文说明

[English](README.md) · [Agent 构建说明](AGENTS.md) · [操作与接入](docs/OPERATIONS.md) · [第三方说明](THIRD_PARTY_NOTICES.md)

面向 Windows x64 的非官方 SB3UGS 26.3 协作扩展。用户和 Agent 可以查看同一个窗口，客户端重启后继续定位选中项。另有独立的命令行和 MCP 工具处理磁盘副本。当前版本为源码候选版 v0.1.0-rc.1。

## 准备

- 从[上游 26.3 发布页](https://github.com/enimaroah-cubic/Sb3UGS/releases/tag/26.3)自行取得有权使用的同版源码和运行包。以解压后的实际内容为准。源码根目录应包含 `SB3UtilityGUI/SB3UtilityGUI.csproj`，运行目录应包含 `SB3UtilityGUI.exe`、`ChangeLog.txt`、`plugins` 和 `FX`。不要把 GitHub 自动生成的标签压缩包直接当成完整发布附件。
- 使用 .NET Framework 4.8.1、Visual Studio 2022 或 Build Tools 的桌面 MSBuild 和 .NET Framework 开发工具、Python 3.11 以上的 64 位版本。本例用 Python 3.12。图形预览需要 Windows 交互桌面和 DirectX 支持。
- 采用短路径、本地可写目录。源码、运行包、虚拟环境和输出均放在本仓库之外。只从可信来源取用软件和模型。

## 首次构建

在仓库根目录打开 PowerShell。按实际位置替换两份输入，输出目录必须是新目录。任一步退出码非零时先查错误。

```powershell
python -m venv ../sb3-venv
$py = (Resolve-Path ../sb3-venv/Scripts/python.exe).Path
& $py -m pip install -r requirements.txt
& $py -m pip check
$opts = @('--source','../upstream-source','--runtime','../upstream-runtime','--out','../sb3-local')
& $py -B -X utf8 build.py @opts --check
& $py -B -X utf8 build.py @opts
& $py -B -X utf8 tests/smoke.py ../sb3-local
```

若 MSBuild 未被发现，在预检和编译命令末尾加 `--msbuild` 及实际的 `MSBuild.exe` 路径。只有安装 Python 包时需要包源，构建器不联网。预检会核对依赖、运行包版本标记和目录边界。首次构建后可用本地 `build-info.json` 配合 `--lock` 复核输入一致性。

## 日常使用

双击输出目录的 `Live/Start SB3U Live.exe`。重复启动复用同目录同一会话的窗口。仅使用 GUI 时无需配置 MCP。旧版窗口和其他路径下的同版程序均保持独立。需要协作时按[操作说明](docs/OPERATIONS.md)接入。

协作菜单支持暂停和单独允许工作副本材质改名。改名保留在内存中，保存由操作者完成。Agent 离线工具只读取磁盘上已保存的内容。输出目录、构建记录、模型和用户配置均不属于源码发布物。

## 交付范围

当前已验证本地构建、同一窗口重连、网格定位、离线验包、FBX 读取、另存和受支持的动骨单项修改。没有覆盖全部 GUI 控件、所有第三方插件和其他 SB3UGS 版本。游戏内效果需独立验证。

原创扩展采用 [MIT](LICENSE)。上游源码、GUI、插件、图标、SDK 和第三方库需另行取得，详见[组件边界](THIRD_PARTY_NOTICES.md)。本仓库不提供整合后的程序下载。
