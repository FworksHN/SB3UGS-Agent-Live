"""Create a deterministic, source-only archive outside this checkout."""
from pathlib import Path
import argparse
import hashlib
import os
import re
import stat
import zipfile

ROOT = Path(__file__).resolve().parent
PREFIX = 'SB3UGS-Agent-Live/'
FILES = """\
.gitattributes
.gitignore
AGENTS.md
LICENSE
README.md
README.zh-CN.md
THIRD_PARTY_NOTICES.md
build.py
docs/OPERATIONS.md
package_source.py
python/Live/sb3_live.py
python/build/probe_gui.py
python/build/validate_bundle.py
python/scripts/motion_fields.py
python/scripts/motion_reader.py
python/scripts/sb3_mcp.py
python/scripts/sb3ctl.py
requirements.txt
skills/sb3u-live/SKILL.md
skills/sb3u-live/agents/openai.yaml
src/Agent.cs
src/AgentUi.cs
src/GuiCore.cs
src/LiveClient.cs
src/LiveHost.cs
src/SB3Motion.cs
src/Wire.cs
tests/smoke.py
tests/test_source.py""".splitlines()

# Review aids only. Never print a matched credential.
SENSITIVE = re.compile(
    r'(?i)(?:\b[a-z]:[\\/](?!/)|[/\\](?:users|home)[/\\][^/\s\\]+[/\\]|'
    r'github_pat_[a-z0-9_]{24,}|gh[opusr]_[a-z0-9]{30,}|'
    r'-----BEGIN [A-Z ]*PRIVATE KEY-----|https?://[^\s/]+:[^/\s]+@)'
)

def verify(root):
    root=Path(root).resolve()
    expected=set(FILES)
    if len(expected)!=len(FILES):
        raise ValueError('Duplicate entry in source manifest')
    actual=set()
    for directory,dirs,files in os.walk(root):
        parent=Path(directory)
        if parent==root:
            dirs[:]=[d for d in dirs if d!='.git']
        for entry in dirs+files:
            p=parent/entry
            if p.is_symlink() or p.resolve()!=p or getattr(p.lstat(),'st_file_attributes',0)&stat.FILE_ATTRIBUTE_REPARSE_POINT:
                raise ValueError('Redirected path '+p.relative_to(root).as_posix())
        for f in files:
            if parent==root and f=='.git':
                continue
            actual.add((parent/f).relative_to(root).as_posix())
    if actual!=expected:
        raise ValueError('Missing or unexpected files: '+str(sorted(actual^expected)))
    for name in FILES:
        data=(root/name).read_bytes()
        if len(data)>500_000 or b'\0' in data or data[:2] in (b'MZ',b'PK'):
            raise ValueError('Unexpected binary/size: '+name)
        for line_no,line in enumerate(data.decode('utf-8').splitlines(),1):
            if SENSITIVE.search(line):
                raise ValueError('Review potential local path or credential: '+name+' line '+str(line_no))
    return len(actual)

def create(out):
    verify(ROOT)
    out=Path(out).absolute()
    checksum=Path(str(out)+'.sha256')
    if out.resolve().is_relative_to(ROOT) or out.suffix.lower()!='.zip':
        raise ValueError('Choose a new .zip outside the source repository')
    if out.exists() or checksum.exists():
        raise FileExistsError('Choose an unused output name')
    out.parent.mkdir(exist_ok=True,parents=True)
    with zipfile.ZipFile(out,'x') as z:
        for name in FILES:
            entry=zipfile.ZipInfo(PREFIX+name,(2026,1,1,0,0,0))
            entry.create_system=3
            entry.external_attr=0o100644<<16
            z.writestr(entry,(ROOT/name).read_bytes(),compress_type=zipfile.ZIP_DEFLATED,compresslevel=9)
    with zipfile.ZipFile(out) as z:
        if z.testzip() or z.namelist()!=[PREFIX+name for name in FILES]:
            raise ValueError('Archive verification failed')
    h=hashlib.sha256(out.read_bytes()).hexdigest()
    with checksum.open('x',encoding='utf8',newline='\n') as f:
        f.write(h+'  '+out.name+'\n')
    return h

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    mode=ap.add_mutually_exclusive_group(required=True)
    mode.add_argument('--check',action='store_true')
    mode.add_argument('--out',type=Path)
    args=ap.parse_args()
    if args.check:
        print('PASS source manifest:',verify(ROOT),'files')
    else:
        print('PASS',args.out,create(args.out))

if __name__=='__main__':
    main()
