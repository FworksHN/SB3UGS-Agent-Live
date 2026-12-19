"""Read-only smoke test. No GUI is started and no model is required."""
from pathlib import Path
import argparse
import hashlib
import json
import subprocess
import sys

TOOLS = {
    'Live/sb3_live.py': 'live_status live_start live_open live_container live_items live_select live_activate live_rename_material',
    'scripts/sb3_mcp.py': 'sb3_catalog sb3_inspect sb3_validate sb3_gui sb3_save_copy sb3_fbx sb3_chains sb3_tune',
}

def check(condition, msg):
    if not condition:
        raise SystemExit('FAIL: '+str(msg))

def rpc(base, script, name, params):
    queries = [('initialize',{'protocolVersion':'2025-06-18','capabilities':{},
                              'clientInfo':{'name':'local-smoke','version':'1'}}),
               ('tools/list',{}),('tools/call',{'name':name,'arguments':params}),
               ('tools/call',{'name':'not_a_tool','arguments':{}})]
    lines = []
    for i,(method,args) in enumerate(queries):
        lines.append(dict(jsonrpc='2.0',id=i+1,method=method,params=args))
        if i==0:
            lines.append(dict(jsonrpc='2.0',method='notifications/initialized'))
    proc = subprocess.run([sys.executable,'-B','-X','utf8',base/script], cwd=base,
                          input=b''.join((json.dumps(q)+'\n').encode() for q in lines),
                          capture_output=True, timeout=100)
    check(proc.returncode==0,proc.stderr[-350:])
    reply = [json.loads(b) for b in proc.stdout.splitlines()]
    check([r['id'] for r in reply]==[1,2,3,4], 'Missing or extra response')
    tools = reply[1]['result']['tools']
    check(sorted(t['name'] for t in tools)==sorted(TOOLS[script].split()),script)
    check(reply[3]['result']['isError'],'Unknown action was accepted')
    result = reply[2]['result']
    check(not result['isError'],result['content'][0]['text'][:240])
    return json.loads(result['content'][0]['text'])

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory',type=Path)
    base=parser.parse_args().directory.resolve(strict=True)
    info=json.loads((base/'build-info.json').read_bytes())
    check(info['upstream']=='26.3','Wrong build')
    for name,digest in info['compiled'].items():
        p=(base/name).resolve(strict=True)
        check(p.is_relative_to(base) and hashlib.sha256(p.read_bytes()).hexdigest()==digest,name)
    print('PASS executable hashes',len(info['compiled']))
    state=rpc(base,'Live/sb3_live.py','live_status',{})
    check(isinstance(state.get('online'),bool),'Invalid status')
    print('PASS Live tools=8, online =',state['online'])
    result=rpc(base,'scripts/sb3_mcp.py','sb3_catalog',{'limit':1})
    check(result['total']>0,'Method catalog empty')
    print('PASS Agent tools=8, method signatures =',result['total'])

if __name__=='__main__':
    main()
