#!/usr/bin/env python3
"""Static x86-64 disassembly of ordinary G3 products; not dynamic spill counters."""
from pathlib import Path
import argparse,csv,hashlib,json,re,subprocess,sys
p=argparse.ArgumentParser(description=__doc__)
for k in ('asm','llvm','spec','out'):p.add_argument('--'+k,required=True,type=Path)
args=p.parse_args();cfg=json.loads(args.spec.read_text())['products']
def split_ops(s):
 args=[];depth=start=0
 for i,c in enumerate(s):
  if c=='(':depth+=1
  elif c==')':depth-=1
  elif c==',' and not depth:args.append(s[start:i].strip());start=i+1
 return args+[s[start:].strip()]
def frame(o):return bool(re.search(r'\(%r(?:bp|sp)(?:,|\))',o))
series=[]
for tag in ('asm','llvm'):
 path=getattr(args,tag).resolve(strict=True);spec=cfg[tag]
 if hashlib.sha256(path.read_bytes()).hexdigest()!=spec['sha256']:raise ValueError('unexpected '+tag+' ELF; do not reuse stale function addresses')
 rr={o['symbol']:(int(o['start'],16),int(o['start'],16)+o['bytes']) for o in spec['functions']}
 targets=list(rr)
 for n in targets:
  if n not in rr:print('not recovered',tag,n);continue
  a,b=rr[n];s=subprocess.check_output(['objdump','-d','--no-show-raw-insn','--start-address='+hex(a),'--stop-address='+hex(b),path],text=True)
  ops=[];declframe=0;pres=set()
  for l in s.splitlines():
   m=re.match(r'\s*([a-f0-9]+):\s+([a-zA-Z][a-zA-Z0-9_.]*)\s*(.*)$',l)
   if not m:continue
   op=m[2];arg=m[3].split('#')[0].strip();opts=split_ops(arg);ops.append((op,opts))
   if len(ops)<=20:
    m0=re.fullmatch(r'\$(0x[0-9a-f]+|\d+),%rsp',arg.replace(' ',''))
    if op.startswith('sub') and m0:declframe+=int(m0[1],0)
    if op.startswith('push') and arg in ('%rbx','%r12','%r13','%r14','%r15'):pres.add(arg)
  nmem=sum(1 for op,opts in ops if not op.startswith('lea') and any(frame(o) for o in opts))
  src=sum(1 for op,opts in ops if op.startswith('mov') and any(frame(o) for o in opts[:-1]))
  dst=sum(1 for op,opts in ops if op.startswith('mov') and frame(opts[-1]))
  lea=sum(1 for op,opts in ops if op.startswith('lea') and any(frame(o) for o in opts))
  calls=sum(op.startswith('call') for op,opts in ops)
  scaled=sum(1 for op,opts in ops if not op.startswith('lea') and any(re.search(r',%[a-z0-9]+,(?:1|2|4|8)\)',o) for o in opts))
  series.append(dict(backend=tag,symbol=n,text_start=hex(a),text_bytes=b-a,instructions=len(ops),explicit_frame_memory_instructions=nmem,mov_from_frame=src,mov_to_frame=dst,frame_address_lea=lea,prologue_sub_rsp_bytes=declframe,prologue_callee_saved_pushes=len(pres),static_calls=calls,scaled_index_memory_instructions=scaled))
with args.out.open('x',newline='') as f:
 w=csv.DictWriter(f,fieldnames=series[0],lineterminator='\n');w.writeheader();w.writerows(series)
print("Verified pinned products; wrote",len(series),"static function records.")
