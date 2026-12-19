# SB3UGS Agent Live

[中文说明](README.zh-CN.md) · [Agent 构建指南](AGENTS.md) · [Operations](docs/OPERATIONS.md) · [Dependencies](THIRD_PARTY_NOTICES.md)

An unofficial, source-only collaboration extension for **SB3UGS 26.3 on Windows x64**. A person and an agent can inspect the same visible window, reconnect after a client restart, and validate saved copies offline. The two stdio MCP servers are optional.

**Source candidate v0.1.0-rc.1.** This repository contains extension code, a local builder, tests and documentation. Obtain the matching [upstream source and runtime](https://github.com/enimaroah-cubic/Sb3UGS/releases/tag/26.3) independently. Use the actual 26.3 release assets containing the GUI project and runtime. Check the contents of generic tag archives before using them. You must have permission to use and build your inputs.

| Mode | Entry point in the local build | Scope |
|---|---|---|
| Visible GUI | `Live/Start SB3U Live.exe` | Reuses this directory's window in the same Windows session |
| Live MCP / CLI | `Live/sb3_live.py` | Inspect and select items, open staged copies, rename a selected material with menu permission |
| Offline MCP / CLI | `scripts/sb3_mcp.py` / `scripts/sb3ctl.py` | Inspect, validate and save copies, inspect FBX and supported DynamicBone data |

## Local build

Use a trusted, user-writable directory. Install .NET Framework 4.8.1, Visual Studio 2022 or Build Tools with desktop MSBuild and .NET Framework development tools, and 64-bit Python 3.11+ (tested on 3.12). The GUI needs an interactive Windows desktop and DirectX support. The builder uses the supplied release DLLs and compiles two GUI hosts, the client, launcher and two offline tools. It does not fetch upstream files or change your installed application.

In PowerShell, start in the repository root. Keep the virtual environment, both inputs and the new output **outside** the repository. Example layout:

```text
workspace/
  SB3UGS-Agent-Live/     this repository
  upstream-source/       contains SB3UtilityGUI/SB3UtilityGUI.csproj
  upstream-runtime/      contains ChangeLog.txt, SB3UtilityGUI.exe, plugins/ and FX/
```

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

Stop if any command fails. Pass `--msbuild` with the full executable path for a nonstandard installation. An existing output path is refused. A later build can use `--lock ../sb3-local/build-info.json` with a fresh output to match the earlier inputs. The inventory records local hashes, without authenticating upstream releases.

### Start and connect

Double-click the new launcher, or run the following from the repository root. No game, model, administrator access or MCP registration is needed to test status.

```powershell
& $py -B -X utf8 ../sb3-local/Live/sb3_live.py status
& $py -B -X utf8 ../sb3-local/Live/sb3_live.py start
```

Use the menu **协作** to pause access. Save edits manually before closing. The [operations guide](docs/OPERATIONS.md) covers all 16 tools, local trust, optional skill and MCP configuration.

## Tests and publication

Run `python -B -m unittest discover -s tests -p "test_*.py"` for source checks and follow [AGENTS.md](AGENTS.md) for local acceptance. The smoke test reads status without opening a GUI. No models, private data or game files are included. The tool does not automate every GUI operation, install mods or verify in-game behavior.

Run `python -B package_source.py --out ../SB3UGS-Agent-Live-v0.1.0-rc.1-source.zip` for the source-only archive and checksum. The script uses an explicit file list, rejects unexpected files and never pushes to a remote.

[MIT](LICENSE) applies to the original extension. Upstream SB3UGS, its GUI, SDKs, native libraries, icons and user assets remain subject to their own terms. Keep locally assembled binaries private unless you have checked the relevant permissions. This project is independent of the upstream maintainers.
