"""Inspect local DynamicBone references and adjust exactly one field in a verified native copy."""
import json,subprocess,sys
from pathlib import Path
import motion_reader as L
from motion_reader import D,ID,go,comps
from sb3_mcp import W as root,digest
cache=root/'cache'
def dump(path,data):path.write_text(json.dumps(data,ensure_ascii=False,indent=2,allow_nan=False),encoding='utf8')
def require(condition,message):
 if not condition:raise ValueError(message)

from pathlib import Path
from tempfile import TemporaryDirectory
def native(exe,*args):
 proc=subprocess.run([str(exe),*map(str,args)],cwd=exe.parent,capture_output=True,timeout=110,stdin=subprocess.DEVNULL,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
 try:data=json.loads(proc.stdout)
 except ValueError:raise RuntimeError((proc.stderr or proc.stdout).decode('utf-8',errors='replace')[:500] or 'SB3U process failed without a reply')
 require(proc.returncode==0 and data['ok'],str(data.get('errors'))[:750])
 return data

import re,math,struct,hashlib,shutil
FIELDS=['m_Damping','m_Elasticity','m_Stiffness','m_Inert','m_Radius']
layout='00416cf1a58971e932705dc0e6073b8c'
def path_at(t):
 names=[];seen=set()
 while t:
  require(t not in seen and len(seen)<512,'Invalid transform hierarchy')
  seen.add(t);names.append(D(go(t))['m_Name'])
  q=D(t)['m_Father'];require(not q['m_FileID'],'Expected a local parent');t=ID(q)
 require(len(names)>0,'Empty chain root')
 return names[-1],'/'.join(names[:-1][::-1]) or '.'
def inventory(src,container=None,offset=0,limit=20):
 before=digest(src)
 L.load(src);require(len(L.bundle.files)==1,'Requires a single self-contained CAB')
 rows=[]
 for i,o in L.objs.items():
  if o.type.name!='MonoBehaviour' or L.sk(i)!='DynamicBone':continue
  mb=D(i)
  if not ID(mb['m_Root']):continue
  name,path=path_at(ID(mb['m_Root']))
  if container and name.casefold()!=container.casefold():continue
  owner_id=ID(mb['m_GameObject']);nm,owner=path_at(comps(owner_id)[0])
  require(name==nm and i in comps(owner_id),'Foreign or detached dynamic owner')
  parameters={field:mb[field] for field in FIELDS}
  require(all(math.isfinite(x)for x in parameters.values()),'Non-finite base parameter')
  rows.append(dict(component=str(i),container=name,owner=owner,root=path,enabled=bool(mb['m_Enabled']),
    parameters=parameters,keys={field:len(mb[field+'Distrib']['m_Curve']) for field in FIELDS},
    colliders=sum(ID(x)!=0 for x in mb.get('m_Colliders',[])),exclusions=sum(ID(x)!=0 for x in mb.get('m_Exclusions',[])),
    can_tune=o.serialized_type.old_type_hash.hex()==layout))
 require(not container or rows,'No DynamicBone with a local root found for this container')
 require(digest(src)==before,'Source file changed during inspection')
 rows.sort(key=lambda q:(q['container'],int(q['component'])))
 return dict(sha256=before,total=len(rows),offset=offset,items=rows[offset:offset+limit],scope='Components with a non-null local root. Curves are not evaluated by this command.')
def capture(path,component):
 L.load(path)
 require(len(L.bundle.files)==1 and L.sf.header.version==17 and str(L.sf.unity_version)=='5.6.2f1','Expected known self-contained Unity 5.6.2f1 assets')
 require(component in L.objs and L.objs[component].type.name=='MonoBehaviour' and L.sk(component)=='DynamicBone','Wrong target type')
 require(L.objs[component].serialized_type.old_type_hash.hex()==layout,'Unknown DynamicBone layout')
 data=D(component)
 require(ID(data['m_Root']) and component in comps(ID(data['m_GameObject'])),'Unresolved or detached component')
 name,path=path_at(ID(data['m_Root']))
 require(name==path_at(comps(ID(data['m_GameObject']))[0])[0],'Foreign chain')
 sha={i:hashlib.sha256(o.get_raw_data()).hexdigest()for i,o in L.objs.items()}
 return next(iter(L.bundle.files)),sha,data,name,path
def edit(src,component,field,value,expected_sha256,job):
 require(field in FIELDS and 0<=value<=1 and math.isfinite(value),'Invalid single scalar')
 require(bool(re.fullmatch('[A-Za-z][A-Za-z0-9_-]{0,39}',job)),'Invalid job name')
 folder=root/'jobs'/job
 require(not folder.exists() and folder.resolve()==folder.absolute() and folder.resolve().is_relative_to(root),'Existing or redirected job')
 before=digest(src)
 require(expected_sha256.lower()==before,'Input digest changed. Inspect again.')
 i=int(component)
 cab,prior,data,container,chain=capture(src,i)
 new=struct.unpack('<f',struct.pack('<f',value))[0]
 require(data[field]!=new,'No change')
 with TemporaryDirectory(prefix='db-edit-',dir=cache) as temp:
  tmp=Path(temp);clone=tmp/'source.unity3d';shutil.copyfile(src,clone)
  r=native(root/'build/bin/SB3Motion.exe',tmp,before,str(i),field,str(float(value)))
  result=tmp/'abdata/chara/trial.unity3d'
  cab2,after,data2,cn2,chain2=capture(result,i)
  require(cab!=cab2 and (cn2,chain2)==(container,chain),'Unexpected CAB or root identity')
  require(set(prior)==set(after) and [k for k in prior if prior[k]!=after[k]]==[i],'Other objects changed during SB3U save')
  require(data2==dict(data,**{field:new}),'Other component fields changed')
  require(digest(result)==r['result']['sha256'],'SB3U write failed')
  for v,exe in [('build','SB3Agent.exe')]:
   tool=root/v/'bin'/exe
   inspected=native(tool,'inspect',result,'--details','--container',container)['result']
   require(not inspected['warnings'] and inspected['assetCount']==len(prior),'SB3U inspector flagged the new copy')
   require(any(m['id']==i and m['type']=='DynamicBone' for m in inspected['monos']),'Saved component was not found')
  require(digest(src)==digest(clone)==before,'Source changed')
  folder.mkdir(parents=True,exist_ok=False)
  dest=folder/'abdata/chara'/src.name;dest.parent.mkdir(parents=True)
  shutil.copyfile(result,dest);require(digest(dest)==digest(result),'Copy hash mismatch')
  rec=dict(status='PASS_SINGLE_SCALAR_COPY',file=str(dest.relative_to(root)),sha256=digest(dest),source_sha256=before,container=container,
    component=str(i),root=chain,field=field,before=data[field],after=data2[field],unchanged_objects=len(prior)-1,
    verified=['SB3U v26.3','UnityPy per-object bytes and field comparison'],source_unchanged=True,
    note='Trial copy only. The CAB changed but the internal bundle name and references remain. Do not install alongside the original.')
  dump(folder/'edit.json',rec)
  return rec
