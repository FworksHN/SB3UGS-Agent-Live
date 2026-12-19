# Scope and third-party components

The MIT license in this repository covers the original collaboration extension, supporting scripts and documentation only. The maintainers of the upstream projects have not endorsed this build. Local assembly does not grant rights to distribute the resulting application.

| Component | Source and local use |
|---|---|
| [SB3UGS 26.3](https://github.com/enimaroah-cubic/Sb3UGS/releases/tag/26.3) | User-supplied source and matching release. The builder compiles the GUI in temporary directories and references upstream assemblies. No upstream project tree, patch containing upstream code, resource, executable or DLL is included in the source archive. |
| .NET Framework, C# compiler, Visual Studio Build Tools | Installed independently on Windows. Used by local build commands. |
| FBX SDK runtime, FMOD runtime, SlimDX, DockPanel Suite, NIF, Brotli, LZ4, MessagePack, Microsoft runtimes, other SB3UGS runtime files | Supplied by the user as part of the compatible application. See the input inventory in build.py. Native modules are used locally, not rebuilt or provided here. |
| [jsonschema](https://pypi.org/project/jsonschema/), [Pillow](https://pypi.org/project/Pillow/), [UnityPy](https://pypi.org/project/UnityPy/) | Installed separately by the user. Tested top-level versions are in requirements.txt. Transitive packages are resolved by pip. Review each installed distribution and its notices. |
| Test inputs | Optional local files provided by the operator. No game content, artwork, templates, configuration or generated binaries are needed for the source tests. |

Check the terms accompanying the exact versions you obtain. Keep their notices intact. Ask the respective rights holders about ambiguous permissions before distributing any combined build. This project makes no claim to grant an upstream license.
