# 协作与离线操作

所有示例从**本地构建输出根目录**运行。这里应有 `release-id.txt`、Live、build 和 scripts。Python 用构建时经过依赖预检的解释器。GUI、MCP、离线命令行可以分别使用。

## 接入客户端

每个服务各用一个 stdio 进程，不传子命令。使用绝对路径，避免工作目录变化影响重连。两组服务各有 8 个工具。

| 服务 | 可执行文件 | 参数，按顺序分为四项 |
|---|---|---|
| sb3u_live | 构建时的 Python | `-B`、`-X`、`utf8`、输出目录内 `Live/sb3_live.py` 的绝对路径 |
| sb3u_agent | 同上 | `-B`、`-X`、`utf8`、输出目录内 `scripts/sb3_mcp.py` 的绝对路径 |

可选的 Codex 注册命令如下。先确认服务名没有占用。若要使用独立虚拟环境，把 `$py` 改为相应的 Python 绝对路径。以下命令由用户按需执行，构建器不会注册服务。

```powershell
$py = (Get-Command python -CommandType Application | Select-Object -First 1).Source
$live = (Resolve-Path -LiteralPath 'Live/sb3_live.py').Path
$agent = (Resolve-Path -LiteralPath 'scripts/sb3_mcp.py').Path
codex mcp add sb3u_live -- $py -B -X utf8 $live
codex mcp add sb3u_agent -- $py -B -X utf8 $agent
```

其他支持 stdio MCP 的客户端可用同样参数。技能位于源码仓库的 [skills/sb3u-live](../skills/sb3u-live/SKILL.md)，可按需复制到用户技能目录。技能不负责安装、编译或注册服务。

## 同一窗口协作

```powershell
.\Live\LiveCtl.exe status
python -B -X utf8 Live/sb3_live.py start
$s = python -B -X utf8 Live/sb3_live.py status | ConvertFrom-Json
$s.documents | Format-Table id,type,text,dirty
```

默认允许读取本地输出目录。若需其他目录，在子命令前添加 `--read-root` 和明确的授权目录，文件指定绝对路径。只接受可信、自包含的单文件 Unity 包。临时副本位于 `Live/Work`。示例文件须自行准备。

```powershell
$doc = python -B -X utf8 Live/sb3_live.py open --instance $s.instance --job Review01 --source Input/model.unity3d | ConvertFrom-Json
python -B -X utf8 Live/sb3_live.py items --instance $s.instance --window $doc.window --name animatorsList
```

| 工具 | 用途 |
|---|---|
| live_status / live_start | 只读探测，或启动、复用本目录的可见窗口 |
| live_open / live_container | 首次创建独立工作副本，或进入指定容器。重开已有 job 省略 source |
| live_items / live_select | 分页查看或按名称及零基索引定位。树路径格式为 `0/1` |
| live_activate / live_rename_material | 激活文档，或按原名核对并改名。改名只针对工作副本唯一选中材质，需在 GUI 单独开启权限 |

手动操作前可在「协作」菜单暂停。恢复浏览后改名需重新授权。未保存的 GUI 状态只存在于窗口进程内。连接超时先查状态，实例变化后重新取窗口 ID。保留目录和登录会话，重启客户端无需重启 GUI。关闭窗口前手动保存。

## 离线工作

```powershell
python -B -X utf8 scripts/sb3ctl.py sb3_catalog --limit 3
python -B -X utf8 scripts/sb3ctl.py sb3_inspect --path Input/model.unity3d
python -B -X utf8 scripts/sb3ctl.py sb3_validate --path Input/outfit.zipmod
python -B -X utf8 scripts/sb3ctl.py sb3_gui --path Input/model.unity3d --container ExampleRoot
python -B -X utf8 scripts/sb3ctl.py sb3_fbx --path Input/model.fbx
python -B -X utf8 scripts/sb3ctl.py sb3_save_copy --path Input/model.unity3d --job Copy01
python -B -X utf8 scripts/sb3ctl.py sb3_chains --path Input/model.unity3d
python -B -X utf8 scripts/sb3ctl.py sb3_tune --help
```

示例文件、容器和 job 需按实际情况替换。隐藏 GUI 探测会独立打开测试副本，无法读出可见窗口的未保存内容。另存和动骨调整写到新的 `jobs` 目录。修改前核对输入哈希和 can_tune。仅支持已知 5.6.2f1 布局的 Damping、Elasticity、Stiffness、Inert、Radius，使用命令帮助中的字段全名。请检查 JSON 的 ok、错误和警告。

## 本地信任范围

只在可信 Windows 账户和可控目录下使用。Live 通过命名管道识别当前用户、会话和安装目录，同账户下其他进程也可能连接。不要向不可信客户端开放文件范围或改名权限。工具不会检查模型是否具有合法来源，也不会隔离不可信插件。不要在公共仓库附上用户路径、工作副本和完整日志。
