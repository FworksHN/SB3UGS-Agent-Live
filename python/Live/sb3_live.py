"""Local visible SB3U session. Each request connects to the live GUI afresh.
No socket, session file, client-specific PID or automatically launched MCP child host.
"""
from pathlib import Path
import sys,os,json,argparse,subprocess,hashlib,shutil,re,uuid,contextlib
base=Path(__file__).resolve().parent
root=base.parent
sys.path.insert(0,str(root/'scripts'))
import sb3_mcp as api
api.TOOLS.clear();api.ops.clear()
tool=api.tool;param=api.param
home=base
Job=param('string',pattern=r'^[a-zA-Z][a-zA-Z0-9_-]{0,39}$')
Inst=param('string',pattern=r'^[a-f0-9]{32}$')
Id=param('integer',minimum=1,maximum=2147483647)
Idx=param('integer',minimum=0,maximum=10000000)
Str=param('string',minLength=1,maxLength=512)
Menu=param('string',enum=['animatorsList','listViewMesh','listViewMaterial','listViewTexture','treeViewObjectTree','tabControlAssets','tabControlLists'])
def client(command='request',**payload):
 cmd=[str(home/'LiveCtl.exe'),command]
 p=subprocess.run(cmd,cwd=home,input=(json.dumps(payload,ensure_ascii=False)+'\n').encode('utf-8'),capture_output=True,timeout=115 if command in ('ensure','show') else 48,creationflags=subprocess.CREATE_NO_WINDOW)
 if not p.stdout:raise RuntimeError('SB3U Live client did not respond')
 obj=json.loads(p.stdout)
 if p.returncode or not obj.get('ok'):raise RuntimeError(obj.get('error','Unknown Live transport error'))
 return obj
def rpc(operation,instance,**kwargs):
 res=client('request',op=operation,instance=instance,**{k:v for k,v in kwargs.items() if v is not None})
 if res['instance']!=instance:raise RuntimeError('Instance changed. Query live status again.')
 return res['result']
@tool('live_status','只读发现 SB3U Live。重连先调用此项，查看当前 instance、pid、窗口 ID、未保存标记和选中项。不会启动或关闭程序。',{})
def status():
 r=client('status')
 return r.get('result',{'online':False})
@tool('live_start','启动可见 SB3U 或连接已有实例。保留现有文档。show=true 时尝试将窗口置前。',dict(show=param('boolean')),(),True)
def start(show=True):
 r=client('show' if show else 'ensure')
 return dict(r['result'],started=r['started'])
def current(instance):
 s=status()
 if not s.get('online') or s['instance']!=instance:raise ValueError('Instance changed or offline. Call live_status.')
 if s['paused'] or s['modal']:raise ValueError('GUI paused or a dialog needs attention')
 return s
def jobpath(job):
 api.safe_job(job)
 path=home/'Work'/job
 if path.resolve()!=path.absolute() or path.parent.is_symlink() or path.is_symlink():raise ValueError('Redirected job path')
 return path
def record(job):
 p=jobpath(job)
 data=api.read(p/'origin.json')
 f=p/'abdata/chara'/data['file']
 if f.resolve()!=f.absolute() or f.parent!=p/'abdata/chara' or not f.is_file():raise ValueError('Invalid work file')
 return f,data
@tool('live_open','在 Live/Work 建立独立的单文件 .unity3d 副本并打开。首开传 source 和新 job，已有 job 省略 source，可复用窗口，绝不覆盖。仅限本地可信的自包含资源。',dict(instance=Inst,job=Job,source=Str),('instance','job'),True)
def open_job(instance,job,source=None):
 current(instance)
 folder=jobpath(job)
 if source:
  p=api.resolve(source,{'.unity3d'})
  if p.stat().st_size>1024**3 or not p.stat().st_size:raise ValueError('Expected a nonempty single CAB up to 1 GiB')
  sig=p.open('rb')
  with sig:
   if not sig.read(8).startswith((b'UnityFS\0',b'UnityRaw',b'UnityWeb')):raise ValueError('Expected a Unity asset bundle')
  file=p.name if re.fullmatch(r'[A-Za-z0-9_.-]{1,100}\.unity3d',p.name,re.I) else 'Model.unity3d'
  if folder.exists():raise ValueError('Job exists. Omit source to reuse it or choose a fresh job.')
  folder.mkdir(exist_ok=False,parents=True)
  target=folder/'abdata/chara'/file;target.parent.mkdir(parents=True)
  before=api.digest(p)
  with p.open('rb') as inp,target.open('xb') as dst:shutil.copyfileobj(inp,dst)
  if before!=api.digest(target) or before!=api.digest(p):raise ValueError('Source changed during copy')
  (folder/'origin.json').write_text(json.dumps(dict(file=file,source=str(p),sha256=before),ensure_ascii=False,indent=2),encoding='utf-8')
 f,data=record(job)
 obj=rpc('open',instance,path=str(f))
 return dict(obj,job=job,initial_sha256=data['sha256'],disk_sha256=api.digest(f))
@tool('live_container','在已有 FormUnity3d 文档按 animatorsList 显示名打开一个容器，返回 FormAnimator 的窗口 ID。',dict(instance=Inst,window=Id,key=Str),('instance','window','key'),True)
def container(instance,window,key):return rpc('container',instance,window=window,key=key)
@tool('live_items','分页读取网格、材质、贴图、容器或树节点。窗口 ID 用 live_status 取得，树路径使用 0/1 形式。',dict(instance=Inst,window=Id,name=Menu,first=Idx,limit=param('integer',minimum=1,maximum=200),path=param('string',pattern=r'^\d+(?:/\d+)*$',maxLength=255)),('instance','window','name'))
def items(instance,window,name,first=0,limit=50,path=None):return rpc('items',instance,window=window,name=name,first=first,limit=limit,path=path)
@tool('live_select','在同一窗口选择列表项或树节点。index 从零开始，列表可传 expected 做名称校验。',dict(instance=Inst,window=Id,name=Menu,index=Idx,expected=Str,path=param('string',pattern=r'^\d+(?:/\d+)*$',maxLength=255)),('instance','window','name'),True)
def select(instance,window,name,index=None,expected=None,path=None):
 if name=='treeViewObjectTree' and not path or name!='treeViewObjectTree' and index is None:raise ValueError('Supply a tree path or list index')
 return rpc('select',instance,window=window,name=name,index=index,expected=expected,path=path)
@tool('live_activate','切换到指定的已有文档，不重新加载资源。',dict(instance=Inst,window=Id),('instance','window'),True)
def activate(instance,window):return rpc('activate',instance,window=window)
@tool('live_rename_material','仅在用户通过协作菜单开启改名后，修改当前工作副本唯一选中的材质名称。需原名和索引匹配。不保存文件。',dict(instance=Inst,window=Id,index=Idx,expected=Str,value=param('string',minLength=1,maxLength=64)),('instance','window','index','expected','value'),True)
def rename_material(instance,window,index,expected,value):return rpc('rename-material',instance,window=window,index=index,expected=expected,value=value)
def dispatch(method,params):
 r=api.dispatch(method,params)
 if method=='initialize':
  r['serverInfo']=dict(name='sb3u-live',version='1.0.0')
  r['instructions']='Query live_status after connecting. Only live_start opens or focuses SB3U. Work on trusted copies. Do not replay timed-out actions or discard unsaved state.'
 return r
def serve():
 for line in sys.stdin.buffer:
  request={}
  try:
   request=json.loads(line)
   if not isinstance(request,dict) or request.get('jsonrpc')!='2.0':raise ValueError('Invalid JSON RPC')
   if 'id' not in request:continue
   result=dispatch(request['method'],request.get('params') or {})
   body=dict(result=result)
  except Exception as e:body={'error':dict(code=-32601 if isinstance(e,KeyError) else -32600,message=str(e)[:500])}
  reply=dict(jsonrpc='2.0',id=request.get('id') if isinstance(request,dict) else None,**body)
  sys.stdout.buffer.write((json.dumps(reply,ensure_ascii=False)+'\n').encode('utf8'));sys.stdout.buffer.flush()
def main():
 global home
 if not __debug__:raise RuntimeError('Run without -O')
 sys.stdout.reconfigure(encoding='utf-8')
 ap=argparse.ArgumentParser(description=__doc__)
 ap.add_argument('--read-root',type=Path,action='append',default=[])
 sub=ap.add_subparsers(dest='tool')
 for t in api.TOOLS:
  s=t['inputSchema'];c=sub.add_parser(t['name'][5:],help=t['description'])
  for k,v in s['properties'].items():
   opt=dict(required=k in s['required'],default=argparse.SUPPRESS)
   if v['type']=='integer':opt['type']=int
   if v['type']=='boolean':opt['action']=argparse.BooleanOptionalAction
   if 'enum' in v:opt['choices']=v['enum']
   c.add_argument('--'+k.replace('_','-'),**opt)
 args=vars(ap.parse_args())
 for d in args.pop('read_root'):
  if not d.is_dir():ap.error('Missing input directory')
  api.roots.append(d.resolve(strict=True))
 action=args.pop('tool')
 if action is None:return serve()
 result=dispatch('tools/call',dict(name='live_'+action,arguments=args))
 print(result['content'][0]['text']);return int(result['isError'])
if __name__=='__main__':sys.exit(main())
