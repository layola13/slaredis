#!/usr/bin/env python3
"""Compare ordinary compacted journal snapshots after slot reuse; no failing I/O."""
import argparse,hashlib,json,os,socket,sys
from pathlib import Path
p=argparse.ArgumentParser(description=__doc__)
for name in ("old-asm","new-asm","old-llvm","new-llvm","sci","out"):
 p.add_argument("--"+name,type=Path,required=True)
args=p.parse_args();out=args.out.resolve();out.mkdir(parents=True,exist_ok=False)
bins={k:getattr(args,k).resolve(strict=True) for k in ("old_asm","new_asm","old_llvm","new_llvm")}
sys.path.insert(0,str(args.sci.resolve(strict=True)/"scripts"))
from check_slaredis_hosted_aof import server
cases=[]; snapshots=[]
for b in ('asm','llvm'):
 for model in ('default','poll'):
  for label,exe in [(k,bins[k+'_'+b]) for k in ('old','new')]:
   home=out/f'{model}-{b}-{label}';home.mkdir();journal=home/'owned.aof'
   env={k:v for k,v in os.environ.items() if not k.startswith(('SLAREDIS_','SA_TASK_'))};env.update(SLAREDIS_HOST='127.0.0.1',SLAREDIS_AOF_PATH=str(journal),SLAREDIS_AOF_FSYNC='always',SA_POLICY_ALLOW_ALL='1')
   if model=='poll':env['SLAREDIS_LOOP_MODEL']='poll'
   def start():
    with socket.socket() as s:s.bind(('127.0.0.1',0));port=s.getsockname()[1]
    env['SLAREDIS_PORT']=str(port);return server(exe,home,env,port)
   with start() as q:
    for i in range(24):assert q('SET',f'owned:{i:02d}',str(100+i))==b'OK'
    for i in [2,9,4,17,8,11]:assert q('DEL',f'owned:{i:02d}')==1
    for i in range(6):assert q('INCR',f'added:{i:02d}')==1
    for i in [3,10,14]:assert q('SET',f'owned:{i:02d}',f'v{i}')==b'OK'
    assert q('BGREWRITEAOF')==b'AOF rewrite completed'
   data=journal.read_bytes();assert len(data)>500;snapshots.append(data)
   with start() as q:
    for i in set(range(24))-{2,9,4,17,8,11}:
     assert q('GET',f'owned:{i:02d}')==(f'v{i}' if i in [3,10,14] else str(100+i)).encode()
    for i in range(6):assert q('GET',f'added:{i:02d}')==b'1'
   cases.append(dict(backend=b,model=model,version=label,bytes=len(data),sha256=hashlib.sha256(data).hexdigest(),verified_live_values=24))
assert len(set(snapshots))==1,[(z['version'],z['sha256']) for z in cases]
(out/'results.json').write_text(json.dumps(cases,indent=2)+'\n');print('PASS 8 freshly rewritten journals byte-identical plus 8 cold restarts:',cases[0]['bytes'],cases[0]['sha256'])
