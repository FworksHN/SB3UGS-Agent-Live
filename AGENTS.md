# Agent 构建与验收指南

适用于本目录的非官方 SB3UGS 26.3 扩展。先确定用户要构建本地应用、检查现有实例，还是准备源码发布。已有窗口操作见 [Live Skill](skills/sb3u-live/SKILL.md)，不要通过重建来重连。

## 工作边界

- 本仓库只含可分发的扩展源码和文档。上游、样本、虚拟环境、输出和验收记录放在仓库外。启动前用 `Get-Location` 和 `Get-ChildItem -Force` 确认当前层级。若要进行 Git 操作，先核对 `git rev-parse --show-toplevel` 与目标仓库根一致，防止在父仓库误操作。
- 只用用户指定或已确认的可信 26.3 源码和运行包。不要自行下载、上传、安装到游戏或修改其他客户端。解析用户输入的绝对路径；多份安装并存时根据版本、实际目录结构和用户指定的实例选择。不能确定时先询问。
- 不注册全局服务，不改管理员权限、系统环境或已有窗口。打包时不要使用整个工作区作为源，不把上游的文件、二进制补丁、缓存、个人路径、样本、凭据或本地构建记录加入提交。

## 依赖和输入

1. 用 PowerShell 在发行源码根目录执行。检查 64 位 Python 3.11+、.NET Framework 4.8.1、Framework64 的 csc、Visual Studio 2022 桌面 MSBuild。安装依赖需按用户授权操作，已有环境优先用 `python -m pip check` 与预检确认。若需新环境，按 [README.zh-CN.md](README.zh-CN.md) 在仓库外创建。
2. 源码根目录应有 `SB3UtilityGUI/SB3UtilityGUI.csproj`，运行包根应有版本标记、原版 GUI、插件和 FX。选择正确的解压层级。构建脚本仅使用运行包清单中的文件，不整目录复制其他桥接插件。不要混用 23.3、26.3.1 或仅含部分源码的标签包。
3. 使用新输出名，目录不得已经存在，也不得位于本仓库或输入目录中。避免长路径。先记下路径和用户提供的校验信息。首次构建的本地哈希只能证明输入前后一致，不能证明来源可信。

## 预检、构建和回读

以下使用同级目录举例。替换实际目录后按顺序执行。每个外部程序退出码都要检查。

```powershell
$py = (Get-Command python -CommandType Application | Select-Object -First 1).Source
$src = (Resolve-Path -LiteralPath '../upstream-source').Path
$run = (Resolve-Path -LiteralPath '../upstream-runtime').Path
$out = Join-Path (Split-Path -Parent (Get-Location).Path) ('sb3-test-' + [guid]::NewGuid().ToString('N').Substring(0,8))
$opts = @('--source',$src,'--runtime',$run,'--out',$out)
& $py -B -X utf8 -m unittest discover -s tests -p 'test_*.py'
if ($LASTEXITCODE) { throw 'Source tests failed' }
& $py -B -X utf8 build.py @opts --check
if ($LASTEXITCODE) { throw 'Dependency check failed' }
& $py -B -X utf8 build.py @opts
if ($LASTEXITCODE) { throw 'Build failed' }
& $py -B -X utf8 tests/smoke.py $out
if ($LASTEXITCODE) { throw 'Smoke test failed' }
```

- 预检失败时核对报错的具体文件名、架构、版本和 Python 环境。MSBuild 找不到时给 `$opts` 追加 `--msbuild` 和绝对路径，不改写用户的 Visual Studio 配置。没有上游文件时仍可完成源码检查，报告未验证构建。
- 正常输出包含六个新增程序和本地原版 GUI。检查 `build-info.json`、可执行文件哈希、两组各 8 个 MCP 工具、无效操作拒绝与非空方法目录。未启动 GUI 时 `online=false` 正常。复现同一组输入可追加 `--lock` 和先前的本地构建记录。
- 构建器把 GUI 代码和资源复制到专用临时目录，生成新的 MSBuild 项目，不执行上游工程的生成事件。遇到权限或路径问题换用新的可写短路径，保留现有安装和未保存的 GUI。
- 若要确认隔离性，先从白名单源码包解压到另一个空目录，用相同输入和全新输出重跑完整流程。原研发目录、其他 SB3U 安装和模板库不应出现在构建参数中。

## 可选集成验收

- 用户允许启动 GUI 时，在独立测试目录运行启动器，查 instance、PID、paused、modal 和 documents。只用获准样本的副本。打开容器，选择已确认名称的网格，停止首个客户端，换客户端查同一窗口。再次启动应复用实例、文档和选中项。只关闭本轮创建且无人操作、无弹窗、无未保存修改的窗口，避免按进程名批量关闭。
- 离线核验按授权输入分别执行 `sb3_inspect`、`sb3_validate`、`sb3_gui`、`sb3_fbx` 和 `sb3_save_copy`。用 `sb3_chains` 选取可调组件，按用户要求在新 job 中执行 `sb3_tune`，核对仅一个目标字段变化、其余对象相同、原始文件哈希不变。路径 ID 作为十进制字符串传递。
- 无相应样本时标为未测。分开记录环境、实际通过项、失败和未覆盖项目。离线检查不证明游戏内显示或实时物理。

## 公开源码包

先运行 `python -B package_source.py --check`，再使用 `--out` 指向仓库外的新 ZIP。核对文件清单、SHA-256 和源码包重建结果。发现未知文件时先查来源，不自动删除或扩大白名单。保留 MIT 与第三方说明。用户未明确同意远端操作时，到本地交付为止。
