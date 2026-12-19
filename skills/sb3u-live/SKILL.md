---
name: sb3u-live
description: 在 Windows 上用 SB3U Live 26.3 与用户共用 GUI，重连既有窗口、定位网格和材质，或用 SB3U Agent 在副本中核查 Unity 资源、KK zipmod 和 DynamicBone。适用于 SB3U 实机协作及离线验包，不用于游戏 Maker 或 Blender 控制。
---

# SB3U Live 协作

先判断用户要看的是当前窗口还是磁盘文件。当前窗口用 Live，离线任务用 Agent。不同安装目录拥有独立实例。不要把其他安装的桥接服务、普通 GUI、隐藏探测进程误作当前 Live 窗口。

## 确认实例

- 有 MCP 时按工具名定位 `live_status`。使用命令行时，在含 `release-id.txt` 的发布根目录运行 `python -B -X utf8 Live/sb3_live.py status`。技能保存在源码目录时，请先按本仓库的 AGENTS.md 构建。从客户端注册项或用户指定位置定位本地输出目录，勿直接运行源码树中的服务入口。
- 核对 online、instance、PID、paused、modal 和 documents。记录目标窗口的 id、type、path、dirty、selectedNames。只读请求不启动、前置、切换、选择或保存。看到离线先核对所在目录、Windows 用户与会话。需要启动时用 `live_start`，已在线可复用。
- 暂停、弹窗、实例改变或超时后重新查询。操作超时可能已执行，先查结果再决定是否重试。存在未保存更改时保留现场，不用磁盘副本替代用户正在看的内容。

## 协作操作

1. 已有文档直接使用。需要新开自包含的单个 Unity 包时，使用 `live_open` 的 instance、全新 job 和 source。默认允许读取发布根目录，外部源按明确授权增加 `--read-root`。同一 job 重开时省略 source。工作名以英文字母开头，可用字母、数字、下划线、连字符，最长 40 字符。
2. 在 FormUnity3d 用 `live_items` 查 animatorsList，按精确显示名用 `live_container` 取得 FormAnimator 的新窗口 ID。再查 listViewMesh、listViewMaterial、listViewTexture 或 treeViewObjectTree。列表索引从 0 开始，树路径如 `0/1`。需要用户看到定位结果时才用 `live_activate`、`live_select`，同时传 expected 核对名称。
3. Live 唯一的资源编辑命令为 `live_rename_material`。仅在用户要求改名、GUI 已允许、目标是 Live/Work 中的工作副本且唯一选中材质时执行。核对当前实例、窗口、索引、旧名与新名。改名后重新读取列表及 dirty。内存改名不等于保存，Live 没有远程保存或强制关闭命令。

## 离线副本

用 `python -B -X utf8 scripts/sb3ctl.py --help` 确认当前包的工具集。参数示例为 `python -B -X utf8 scripts/sb3ctl.py sb3_inspect --path Input/model.unity3d`。命令行将下划线参数转为连字符。

- 优先用 `sb3_inspect` 查容器和引用，`sb3_validate` 查注册及贴图，`sb3_gui` 对副本做独立 GUI 读取。加工前确认当前文件已保存。已有 job 不复用为写入目标。
- `sb3_chains` 输出的 component 用十进制字符串保留 64 位精度。仅在用户授权且 can_tune 为真时，用当前 sha256、component、单个 field、value 和新 job 调用 `sb3_tune`。不对未知布局猜测写入。检查原件哈希不变和实际变化对象，再重读输出。
- 分开报告 GUI 现场、磁盘副本、验包和游戏表现。只读验包不代表实机通过。用户未要求时不安装模组，不修改其他客户端或游戏配置。
