"""Build the Windows extension locally, without downloading or modifying SB3UGS."""
from pathlib import Path
import argparse
import hashlib
import importlib.metadata
import json
import os
import platform
import shutil
import struct
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parent
SRC = ROOT / 'src'
WIN = Path(os.environ.get('WINDIR', 'Windows'))
FX = WIN / 'Microsoft.NET/Framework64/v4.0.30319'
DLLS = """
DesignerClasses_AnyCPU DX11TutCore SB3Utility SlimDX SyntaxHighlightingTextBox
WeifenLuo.WinFormsUI.Docking Jolt Jolt.Testing.GeneratedTypes LZ4 MessagePack
System.Threading.Tasks.Extensions System.ValueTuple msvcp100 msvcr100 msvcp140
vcruntime140_1 fmod64 mikktspace_managed plugins/Brotli.Core plugins/brolib_x64
plugins/niflib_x64 plugins/libfbxsdk plugins/SB3UtilityFBX plugins/SB3UtilityNIF
plugins/NIFPlugin plugins/SB3UtilityPlugins plugins/SB3UtilityPP plugins/UnityBase
plugins/UnityPlugin
""".split()
RUNTIME = [x+'.dll' for x in DLLS] + [
    'FX/color.fxo', 'FX/NormalMap.fxo', 'plugins/UnityPlugin.dll.config',
    'plugins/BackTrans-Grey.png', 'plugins/BackTrans-Spiral.png',
    'SB3UtilityScript.exe.config', 'SB3UtilityGUI.exe', 'ChangeLog.txt']
OPTIONAL = ['SB3Utility.chm','p_cf_body_00-Constraints.txt',
            'p_cf_jm_body_00-Constraints.txt','p_cf_sv_body_bone_00-Constraints.txt']
GUI_LIBS = ['DesignerClasses_AnyCPU','DX11TutCore','SB3Utility','SlimDX',
            'WeifenLuo.WinFormsUI.Docking','plugins/SB3UtilityPlugins']
AGENT_LIBS = ['SB3Utility','SlimDX','plugins/SB3UtilityPP','plugins/UnityBase',
              'plugins/UnityPlugin','plugins/SB3UtilityPlugins']
SYSTEM = ['System','System.Configuration','System.Core','Microsoft.CSharp','System.Data',
          'System.Drawing','System.Windows.Forms','System.Xml','System.Web.Extensions']

def require(ok, msg):
    if not ok:
        raise ValueError(msg)

def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

def find_msbuild(given):
    if given:
        return given.resolve()
    exe = shutil.which('MSBuild.exe')
    if exe:
        return Path(exe)
    for env in ('ProgramFiles', 'ProgramFiles(x86)'):
        vs = Path(os.environ.get(env,'')) / 'Microsoft Visual Studio/2022'
        for edition in ('BuildTools','Community','Professional','Enterprise'):
            path = vs / edition / 'MSBuild/Current/Bin/MSBuild.exe'
            if path.is_file():
                return path
    raise ValueError('Provide --msbuild pointing to MSBuild.exe (Visual Studio 2022)')

def check(a):
    require(os.name == 'nt' and struct.calcsize('P') == 8 and sys.version_info >= (3,11),
            'Windows x64 and 64-bit Python 3.11+ required')
    import winreg
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
            r'SOFTWARE\Microsoft\NET Framework Setup\NDP\v4\Full') as k:
        require(winreg.QueryValueEx(k, 'Release')[0] >= 533320, '.NET Framework 4.8.1 required')
    ms = find_msbuild(a.msbuild)
    require(ms.is_file() and (FX/'csc.exe').is_file(), 'MSBuild.exe or Framework csc.exe missing')
    source, runtime = a.source.resolve(strict=True), a.runtime.resolve(strict=True)
    gui = source / 'SB3UtilityGUI'
    require((gui/'SB3UtilityGUI.csproj').is_file(), 'Use the extracted source root containing SB3UtilityGUI')
    require((runtime/'ChangeLog.txt').is_file() and
            (runtime/'ChangeLog.txt').read_bytes().decode('utf-8-sig','replace').splitlines()[0].strip()=='[26.3]',
            'Expected an extracted SB3UGS 26.3 runtime and its ChangeLog.txt')
    input_files = {k:runtime/k for k in RUNTIME + [k for k in OPTIONAL if (runtime/k).is_file()]}
    dependencies = {}
    for line in (ROOT/'requirements.txt').read_text(encoding='utf8').splitlines():
        name, tested = line.split('==')
        try:
            version = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            raise ValueError('Missing '+name+'. Use python -m pip install -r requirements.txt')
        dependencies[name] = version
        if version != tested:
            print('Note:',name,version,'tested with',tested)
    for n in ('jsonschema','UnityPy','PIL.Image'):
        __import__(n)
    missing = [key for key,p in input_files.items() if not p.is_file()]
    require(not missing, 'Missing runtime files: '+', '.join(missing))
    guifiles = {f.relative_to(gui).as_posix():f for f in gui.rglob('*')
                if f.is_file() and f.suffix.lower() in {'.cs','.resx','.ico','.png','.config','.settings','.csproj'}
                and not set(f.relative_to(gui).parts) & {'.vs','bin','obj','.git'}}
    for k in ('MDIParent.cs','MDIParent.resx','Properties/Resources.resx','app.config','LOGO.png','SB3UGS21.ico'):
        require(k in guifiles, 'Missing GUI input: '+k)
    for p in [*guifiles.values(),*input_files.values()]:
        require(p.resolve()==p.absolute(), 'Refusing redirected input: '+str(p))
    dest=a.out.absolute()
    require(dest.resolve()==dest, 'Output must not be redirected')
    for protected in [ROOT, source, runtime]:
        require(not dest.is_relative_to(protected), 'Choose a new output outside the repository and both inputs')
    require(not dest.exists(), 'Output already exists. Choose a NEW directory.')
    inventory={**{'runtime/'+k:p for k,p in input_files.items()},**{'gui/'+k:p for k,p in guifiles.items()}}
    hashes={k:sha(p) for k,p in inventory.items()}
    if a.lock:
        require(json.loads(a.lock.read_text(encoding='utf-8-sig'))['inputs']==hashes,
                'Local input hashes differ from --lock')
    print('PASS preflight:',len(guifiles),'GUI inputs,',len(input_files),'runtime files,',dependencies,flush=True)
    return ms, guifiles, input_files, inventory, hashes, dependencies

def run(args, work):
    result=subprocess.run([str(x) for x in args], cwd=work, capture_output=True,
                          stdin=subprocess.DEVNULL,timeout=180,
                          creationflags=subprocess.CREATE_NO_WINDOW)
    if result.returncode:
        msg=(result.stdout+result.stderr).decode('utf-8',errors='replace')
        raise ValueError('Compilation failed: '+msg[-3400:])

def copy(src, dest):
    dest.parent.mkdir(parents=True,exist_ok=True)
    shutil.copyfile(src,dest)

def build_gui(ms, scratch, dest, inputs, live):
    # Construct a new local project. Do not execute upstream build events.
    name='SB3ULive' if live else 'SB3AgentUI'
    work=scratch/name
    for key,p in inputs.items():
        if p.suffix!='.csproj':
            copy(p,work/key)
    ns='http://schemas.microsoft.com/developer/msbuild/2003'
    project=ET.Element('Project',ToolsVersion='Current',DefaultTargets='Build',xmlns=ns)
    prop=ET.SubElement(project,'PropertyGroup')
    settings=dict(AssemblyName=name,OutputType='WinExe' if live else 'Exe',
                  StartupObject='OpenKK.AgentUi',RootNamespace='SB3Utility',
                  TargetFrameworkVersion='v4.8.1',Configuration='Release',
                  PlatformTarget='x64',Platform='x64',Optimize='true',
                  AppConfig='app.config',AutoGenerateBindingRedirects='true',
                  DefineConstants='LIVE_HOST' if live else 'TRACE',
                  OutputPath=str(dest)+os.sep,GenerateSerializationAssemblies='Off')
    for k,v in settings.items():
        ET.SubElement(prop,k).text=v
    group=ET.SubElement(project,'ItemGroup')
    for dep in SYSTEM:
        ET.SubElement(group,'Reference',Include=dep)
    for key in GUI_LIBS:
        ref=ET.SubElement(group,'Reference',Include=Path(key).name)
        ET.SubElement(ref,'HintPath').text=str(dest/(key+'.dll'))
        ET.SubElement(ref,'Private').text='false'
    for key in sorted(inputs):
        if key.endswith('.cs'):
            ET.SubElement(group,'Compile',Include=str(Path(key)))
        elif key.endswith('.resx'):
            res=ET.SubElement(group,'EmbeddedResource',Include=str(Path(key)))
            if key[:-5]+'.cs' in inputs:
                ET.SubElement(res,'DependentUpon').text=Path(key).stem+'.cs'
    for f in ['GuiCore.cs']+(['LiveHost.cs','Wire.cs'] if live else ['AgentUi.cs']):
        ET.SubElement(group,'Compile',Include=str(SRC/f))
    ET.SubElement(project,'Import',Project=r'$(MSBuildToolsPath)\Microsoft.CSharp.targets')
    file=work/(name+'.csproj')
    ET.ElementTree(project).write(file,encoding='utf-8',xml_declaration=True)
    run([ms,file,'/nologo','/verbosity:minimal','/nr:false','/p:UseSharedCompilation=false',
         '/p:GenerateResourceMSBuildArchitecture=CurrentArchitecture',
         '/p:ImportDirectoryBuildProps=false','/p:ImportDirectoryBuildTargets=false',
         '/p:TargetFrameworkRootPath='+str(FX.parent)+os.sep,
         '/p:FrameworkPathOverride='+str(FX)],work)
    require((dest/(name+'.exe.config')).is_file(),name+' missing config')
    print('PASS',name,flush=True)

def compile_tools(stage):
    bin=stage/'build/bin'
    common=[FX/'csc.exe','/nologo','/codepage:65001','/utf8output','/platform:x64',
            '/optimize+','/reference:System.Web.Extensions.dll','/reference:System.Windows.Forms.dll']
    for name,src in [('SB3Agent','Agent.cs'),('SB3Motion','SB3Motion.cs')]:
        run(common+['/target:exe','/reference:System.Runtime.Serialization.dll','/reference:Microsoft.CSharp.dll',
                    *['/reference:'+str(bin/(k+'.dll')) for k in AGENT_LIBS],
                    '/out:'+str(bin/(name+'.exe')),SRC/src],bin)
        copy(bin/'SB3UtilityScript.exe.config',bin/(name+'.exe.config'))
        print('PASS',name,flush=True)
    for name,kind,define in [('Start SB3U Live','winexe','LAUNCH'),('LiveCtl','exe','CLI')]:
        run(common+['/target:'+kind,'/define:'+define,'/out:'+str(stage/'Live'/(name+'.exe')),
                    SRC/'Wire.cs',SRC/'LiveClient.cs'],stage)
        print('PASS',name,flush=True)

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    for k in ['source','runtime','out']:
        ap.add_argument('--'+k,required=True,type=Path)
    ap.add_argument('--msbuild',type=Path)
    ap.add_argument('--check',action='store_true',help='Validate dependencies without compiling')
    ap.add_argument('--lock',type=Path,help='Require the inputs recorded in a previous local build-info.json')
    a=ap.parse_args()
    ms,gui,runtime,inputs,hashes,dependencies=check(a)
    if a.check:return
    target=a.out.absolute()
    target.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='sb3-',dir=target.parent) as folder:
        work=Path(folder)
        stage=work/'local'
        for name,p in runtime.items():
            copy(p,stage/'build/bin'/name)
            if name not in ['SB3UtilityGUI.exe','SB3UtilityScript.exe.config']:
                copy(p,stage/'Live/runtime'/name)
        build_gui(ms,work,stage/'Live/runtime',gui,True)
        build_gui(ms,work,stage/'build/bin',gui,False)
        compile_tools(stage)
        for p in (ROOT/'python').rglob('*.py'):
            copy(p,stage/p.relative_to(ROOT/'python'))
        for name in ['Input','jobs','Live/Work','cache']:
            (stage/name).mkdir(parents=True,exist_ok=True)
        (stage/'release-id.txt').write_text('SB3UGS-Agent-Live local 26.3\n',encoding='utf8')
        require(all(sha(p)==hashes[k] for k,p in inputs.items()),'Input changed while building')
        record=dict(upstream='26.3',python=platform.python_version(),packages=dependencies,inputs=hashes,
                    compiled={str(p.relative_to(stage)):sha(p) for p in stage.rglob('*.exe')})
        (stage/'build-info.json').write_text(json.dumps(record,indent=2),encoding='utf8')
        stage.rename(target)
    print('Local build only:',target)

if __name__=='__main__':
    try:main()
    except (OSError,ValueError,ImportError,subprocess.SubprocessError) as e:
        sys.exit(str(e))
