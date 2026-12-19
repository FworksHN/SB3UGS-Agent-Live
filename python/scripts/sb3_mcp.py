"""Local SB3U Agent MCP. JSON-RPC on stdio only. No desktop installation or network access."""
from pathlib import Path
import os,re,sys,argparse,json,csv,subprocess,hashlib,shutil,tempfile,io,contextlib,traceback
from collections import Counter,defaultdict
from jsonschema import Draft202012Validator
W=Path(__file__).resolve().parents[1]
B=W/'build'; exe=B/'bin/SB3Agent.exe'; export=W/'jobs'
roots=[W]
(W/'cache').mkdir(exist_ok=True)
def read(p):return json.loads(p.read_bytes().decode('utf-8-sig'))
def digest(p):
 with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def csvread(p):
 with p.open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
def resolve(arg,ext):
 p=Path(arg)
 if not p.is_absolute():p=W/p
 p=p.resolve(strict=True)
 if not p.is_file() or p.suffix.lower() not in ext or not any(p.is_relative_to(z) for z in roots):
  raise ValueError('Unsupported input or outside configured read roots')
 return p
def safe_job(s):
 if not re.fullmatch('[a-zA-Z][a-zA-Z0-9_-]{0,39}',s) or s.upper() in {'CON','AUX','NUL','PRN',*('COM'+str(i) for i in range(10)),*('LPT'+str(i) for i in range(10))}:raise ValueError('Invalid job name')
 return s
def newjob(s,under=export):
 folder=under/safe_job(s)
 if not folder.resolve().is_relative_to(W) or folder.resolve()!=folder.absolute() or folder.exists():raise ValueError('Existing job or redirected destination refused')
 if under==export:folder.mkdir(parents=True,exist_ok=False)
 return folder
def call(cmd,timeout=120,folder=None,accept_fail=False):
 folder=folder or W/'cache'
 env={**os.environ,'TEMP':str(folder),'TMP':str(folder),'PYTHONIOENCODING':'utf-8','PYTHONDONTWRITEBYTECODE':'1'}
 proc=subprocess.run([str(x)for x in cmd],stdin=subprocess.DEVNULL,capture_output=True,timeout=timeout,cwd=W,env=env,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
 if proc.returncode and not accept_fail:
  try:details=json.loads(proc.stdout);reason=' / '.join(map(str,details.get('errors',[]))) or details.get('exception') or 'Command failed'
  except (ValueError,AttributeError):reason=(proc.stderr or proc.stdout).decode('utf-8',errors='replace')[-1200:]
  raise ValueError(str(reason)[:1200])
 return proc
def agent(*args):
 rep=json.loads(call([exe,*args]).stdout)
 if not rep['ok']:raise ValueError(str(rep.get('errors'))[:900])
 return rep['result']
def param(typ,**flags):return dict(type=typ,**flags)
S=param('string',minLength=1,maxLength=512);J=param('string',pattern='^[a-zA-Z][a-zA-Z0-9_-]{0,39}$')
N=param('integer',minimum=1,maximum=999);ver=param('string',enum=['v26'])
TOOLS=[];ops={}
def tool(name,desc,props,req=(),write=False):
 def wrapper(fn):
  schema={'type':'object','properties':props,'required':list(req),'additionalProperties':False}
  TOOLS.append(dict(name=name,description=desc,inputSchema=schema,annotations=dict(readOnlyHint=not write,destructiveHint=False,openWorldHint=False,idempotentHint=not write)))
  ops[name]=(fn,Draft202012Validator(schema));return fn
 return wrapper
@tool('sb3_catalog','查找已编译 SB3U 的实际方法、参数、类型和调用限制，分页返回。',dict(query=S,offset=param('integer',minimum=0),limit=param('integer',minimum=1,maximum=30)))
def catalog(query='',offset=0,limit=12):
 ca=agent('catalog');matched=[m for m in ca['methods'] if query.lower() in (m['type']+'.'+m['method']).lower()]
 return dict(count=len(matched),total=ca['methodCount'],offset=offset,items=matched[offset:offset+limit],scope='Signature discovery only. Registered does not mean GUI-independent.')
@tool('sb3_inspect','读取一个 Unity 包。返回对象、脚本、容器、网格校验统计，可指定容器。',dict(path=S,container=S,version=ver),('path',))
def inspect(path,container=None,version='v26'):
 p=resolve(path,{'.unity3d'})
 program=exe
 cmd=[program,'inspect',p]
 if container:cmd+=['--container',container]
 r=json.loads(call(cmd).stdout)['result']
 return dict(sha256=r['sha256'],cabinet=r['cabinet'],assets=r['assetCount'],types=r['types'],containers=[x for x in r['containers'] if not container or container.casefold() in (x['key'].casefold(),x.get('name','').casefold())][:80],total=len(r['containers']),
  scripts=dict(Counter(t['type'] for t in r['monos'])),mesh_count=len(r['meshes']),triangles=sum(m['faces'] for m in r['meshes']),invalid_indices=sum(m['invalidIndices'] for m in r['meshes']),warnings=r['warnings'][:8])
@tool('sb3_validate','读包校验 manifest、作者、资源链，以及引用的散装 PNG。',dict(path=S,author=S,version=ver),('path',))
def validate(path,author=None,version='v26'):
 p=resolve(path,{'.zipmod','.zip','.unity3d'})
 cmd=[sys.executable,'-B',B/'validate_bundle.py',p]
 if author:cmd+=['--author',author]
 r=json.loads(call(cmd,timeout=180,accept_fail=True).stdout)
 return dict(ok=r['ok'],sha256=r.get('sha256') or digest(p),errors=r.get('errors',[])[:12],warnings=r.get('warnings',[])[:12],manifest=r.get('manifest'),rows=len(r.get('rows',[])),bundles=len(r.get('bundles',[])),thumbnails_or_png=len(r.get('loosePNGs',[])))
@tool('sb3_gui','在独立隐藏窗口打开资源副本并返回选定容器的网格、材质和贴图列表。运行后关闭专属测试窗口。',dict(path=S,container=S),('path','container'))
def gui(path,container):
 p=resolve(path,{'.unity3d'});r=json.loads(call([sys.executable,'-B',B/'probe_gui.py',p,'--container',container],timeout=120).stdout)
 if not r['ok'] or not r['unchanged']:raise ValueError(r.get('errors'))
 trial=r['tests'][0]
 return dict(ok=r['ok'],unchanged=r['unchanged'],opened=trial['opened'],mesh=trial['mesh'],materials=trial['materials'],textures=trial['textures'],exitCode=r['exitCode'])
@tool('sb3_save_copy','使用 SB3U 写入隔离的新副本，验证原件未变，返回新路径和哈希。',dict(path=S,job=J),('path','job'),True)
def savecopy(path,job):
 p=resolve(path,{'.unity3d'});prev=digest(p)
 folder=newjob(job);dest=folder/'abdata/chara'/p.name;dest.parent.mkdir(parents=True)
 agent('copy-save',p,dest)
 if digest(p)!=prev:raise RuntimeError('Source changed during save')
 x=inspect(str(dest));return dict(path=str(dest.relative_to(W)),source_unchanged=True,source_sha256=prev,sha256=x['sha256'],assets=x['assets'],new_cab=x['cabinet'])
@tool('sb3_fbx','用本机 FBX SDK 在独立副本读取 FBX 的网格、骨架和贴图。',dict(path=S),('path',))
def fbx(path):
 p=resolve(path,{'.fbx'});prev=digest(p);fbm=p.with_suffix('.fbm')
 with tempfile.TemporaryDirectory(dir=W/'cache') as temp:
  goal=Path(temp)/p.name;shutil.copyfile(p,goal)
  if fbm.is_dir():
   if not fbm.resolve().is_relative_to(p.parent):raise ValueError('FBM folder outside input directory')
   goal.with_suffix('.fbm').mkdir()
   for t in fbm.iterdir():
    if t.is_file() and t.suffix.lower() in {'.png','.jpg','.jpeg','.bmp','.tga','.dds'} and t.resolve().is_relative_to(fbm):shutil.copyfile(t,goal.with_suffix('.fbm')/t.name)
  r=agent('fbx-info',goal)['model']
  assert digest(p)==prev
  meshes=[dict(name=m['name'],bones=m['bones'],parts=len(m['submeshes']))for m in r['meshes']]
  return dict(sha256=prev,frames=r['frameCount'],meshCount=len(meshes),meshes=meshes[:75],materials=r['materials'],textures=r['textures'],morphs=r['morphs'],animations=r['animations'])
@tool('sb3_chains','读取 Unity 5.6 本地动骨的实际容器、宿主、根路径、曲线键数、基础值及文件 SHA-256。',dict(path=S,container=S,offset=param('integer',minimum=0),limit=param('integer',minimum=1,maximum=80)),('path',))
def chains(path,container=None,offset=0,limit=20):
 from motion_fields import inventory
 return inventory(resolve(path,{'.unity3d'}),container,offset,limit)
@tool('sb3_tune','核对文件哈希，使用原生 SB3U 调整一条已有 DynamicBone 的一个基础数值。仅另存新副本，检查其余对象字节与全部其他字段。',dict(
 path=S,component=param('string',pattern='^-?[0-9]{1,19}$'),expected_sha256=param('string',pattern='^[a-fA-F0-9]{64}$'),
 field=param('string',enum=['m_Damping','m_Elasticity','m_Stiffness','m_Inert','m_Radius']),value=param('number',minimum=0,maximum=1),job=J),
 ('path','component','expected_sha256','field','value','job'),True)
def tune(path,component,expected_sha256,field,value,job):
 from motion_fields import edit
 safe_job(job)
 return edit(resolve(path,{'.unity3d'}),component,field,value,expected_sha256,job)
def dispatch(method,p):
 if method=='initialize':
  version=p.get('protocolVersion')
  if version not in {'2024-11-05','2025-03-26','2025-06-18','2025-11-25'}:version='2025-06-18'
  return dict(protocolVersion=version,capabilities={'tools':{'listChanged':False}},serverInfo=dict(name='openkk-sb3u-local',version='1.3.1'),instructions='Local copies only. No writes to installed game files. Verify returned ok and hashes before using outputs.')
 if method=='ping':return {}
 if method=='tools/list':return dict(tools=TOOLS)
 if method=='tools/call':
  try:
   func,schema=ops[p['name']];params=p.get('arguments',{});schema.validate(params)
   with contextlib.redirect_stdout(sys.stderr):result=func(**params)
   return dict(content=[dict(type='text',text=json.dumps(result,ensure_ascii=False,allow_nan=False))],isError=result.get('ok') is False)
  except Exception as e:
   return dict(content=[dict(type='text',text=(type(e).__name__+': '+str(e))[:1300])],isError=True)
 raise KeyError(method)
def serve():
 if not __debug__:raise RuntimeError("Run Python without -O for verification")
 ap=argparse.ArgumentParser();ap.add_argument('--read-root',action='append',type=Path,default=[])
 args=ap.parse_args()
 for v in args.read_root:
  if v.is_dir():roots.append(v.resolve())
 for line in sys.stdin.buffer:
  obj={};reply={'jsonrpc':'2.0'}
  try:
   obj=json.loads(line)
   if not isinstance(obj,dict) or obj.get('jsonrpc')!='2.0' or not isinstance(obj.get('method'),str):raise ValueError('Invalid Request')
   if 'id' not in obj:continue
   reply['id']=obj['id']
   try:reply['result']=dispatch(obj['method'],obj.get('params') or {})
   except KeyError:reply['error']={'code':-32601,'message':'Method not found'}
   except Exception as e:reply['error']={'code':-32602,'message':str(e)[:500]}
  except Exception as e:
   reply.update(id=None,error=dict(code=-32700 if isinstance(e,json.JSONDecodeError) else -32600,message=str(e)[:200]))
  sys.stdout.buffer.write((json.dumps(reply,ensure_ascii=False)+'\n').encode('utf-8'));sys.stdout.buffer.flush()
if __name__=='__main__':serve()
