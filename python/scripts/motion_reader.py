from pathlib import Path
import UnityPy
def load(path):
 global env, bundle, sf, objs
 env=UnityPy.load(Path(path).read_bytes());bundle=next(iter(env.files.values()));sf=next(v for v in bundle.files.values() if hasattr(v,'objects'));objs=sf.objects
 return env
def D(i): return objs[i].read_typetree()
def ID(p):return p['m_PathID']
def P(i):return dict(m_FileID=0,m_PathID=i)
def go(t):return ID(D(t)['m_GameObject'])
def comps(g):return [ID(c['component']) for c in D(g)['m_Component']]
def sk(i):
 return D(ID(D(i)['m_Script']))['m_ClassName']
