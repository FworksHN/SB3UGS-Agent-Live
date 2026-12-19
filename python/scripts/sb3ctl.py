"""One-shot terminal client for the same whitelisted SB3U actions as the local MCP.
No MCP registration, active GUI or listening socket required.
"""
import json,sys,os,argparse
from pathlib import Path
import sb3_mcp as api
def main():
 if not __debug__:raise RuntimeError('Run with assertions on. Do not use -O.')
 sys.stdout.reconfigure(encoding='utf-8')
 parser=argparse.ArgumentParser(description='SB3U Agent 离线操作。按工具名称调用，写入新工作名。')
 parser.add_argument('--read-root',action='append',default=[],metavar='DIR',help='另外允许读取的文件夹，可重复传入')
 parser.add_argument('--compact',action='store_true',help='输出单行 JSON')
 commands=parser.add_subparsers(dest='tool',required=True,metavar='TOOL')
 for t in api.TOOLS:
  desc=t['description']
  group=commands.add_parser(t['name'],help=desc,description=desc)
  schema=t['inputSchema']
  for key,z in schema['properties'].items():
   opt=dict(dest=key,required=key in schema['required'],default=argparse.SUPPRESS)
   if 'enum' in z:opt['choices']=z['enum']
   if z['type']=='integer':opt['type']=int
   elif z['type']=='number':opt['type']=float
   elif z['type']=='boolean':opt['action']=argparse.BooleanOptionalAction
   elif z['type'] in ('array','object'):opt['type']=json.loads
   else:opt['type']=str
   group.add_argument('--'+key.replace('_','-'),**opt)
 args=vars(parser.parse_args())
 tool=args.pop('tool');compact=args.pop('compact')
 for f in args.pop('read_root'):
  p=Path(f).resolve(strict=True)
  if not p.is_dir():parser.error('Expected a directory for --read-root')
  api.roots.append(p)
 result=api.dispatch('tools/call',dict(name=tool,arguments=args))
 txt=result['content'][0]['text']
 try:model=json.loads(txt)
 except ValueError:model=dict(error=txt)
 print(json.dumps(dict(ok=not result['isError'],tool=tool,result=model),ensure_ascii=False,indent=None if compact else 2,allow_nan=False))
 return int(result['isError'])
if __name__=='__main__':raise SystemExit(main())
