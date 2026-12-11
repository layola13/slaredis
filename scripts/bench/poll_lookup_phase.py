#!/usr/bin/env python3
"""Offline only: change four direct application call destinations; never start a server.
Requires a previous G3 equal-wire stage run with its audited original objects."""
from pathlib import Path
import argparse,collections,csv,hashlib,itertools,json,os,re,shutil,struct,subprocess,sys
arg=argparse.ArgumentParser(description=__doc__)
for n in ('asm-s','cross-run','fixture','native-archive','module-archive','out'):
 arg.add_argument('--'+n,type=Path,required=True)
arg.add_argument('--smoke-only',action='store_true')
opts=arg.parse_args(); asm_s=opts.asm_s.resolve(strict=True);old=opts.cross_run.resolve(strict=True)
D=opts.out.resolve();D.mkdir(parents=True,exist_ok=False)
def run(*args,env=None):return subprocess.check_output([str(a) for a in args],stderr=subprocess.STDOUT,env=env,text=True)
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def guard(ok,msg):
 if not ok:raise ValueError(msg)
def section(p):
 o=D/(p.name+'.text');run('objcopy','--dump-section','.text='+str(o),p,D/'section-read.o');return o.read_bytes()
def relocs(p):
 d={}
 for l in run('objdump','-r','-j','.text',p).splitlines():
  m=re.fullmatch(r'([0-9a-f]+)\s+(R_X86_64_\w+)\s+(\S+)',l)
  if m:d[int(m[1],16)]=(m[2],m[3])
 return d
def symbols(p):return {v[-1]:int(v[0],16) for l in run('nm','-n','--defined-only',p).splitlines() if len(v:=l.split())==3}
def nmdefs(p):return {l.split()[0] for l in run('nm','-P','-g','--defined-only',p).splitlines() if l.split()}
orig_s=asm_s.read_text();source=orig_s
subs={'sla__view_hash':'g3_diag_hash_jmp','sla__store_find_slot_view__sret':'g3_diag_lookup_jmp'}
for name in ('sla__vcmd_get','sla__vcmd_incr_by'):
 starts=list(re.finditer(r'^([A-Za-z_][\w.$]*):\n    pushq %rbp\n',source,re.M));i=next(i for i,m in enumerate(starts) if m[1]==name);a=starts[i].start();b=starts[i+1].start();body=source[a:b]
 for k,v in subs.items():
  target='    call '+k+'\n';guard(body.count(target)==1,(name,target,body.count(target)));body=body.replace(target,'    call '+v+'\n')
 source=source[:a]+body+source[b:]
(D/'routing.s').write_text(source);run('cc','-c',D/'routing.s','-o',D/'routing.o')
a=section(old/'asm-input.o');p=section(D/'routing.o');guard(len(a)==len(p),'text size')
origrel=relocs(old/'asm-input.o');newrel=relocs(D/'routing.o');oldsy=symbols(old/'asm-input.o')
routes={i:v for i,v in newrel.items() if any(v[1].split('-')[0]==k for k in subs.values())};guard(len(routes)==4,'four direct calls')
allow=set();evidence=[]
for off,(kind,target) in sorted(routes.items()):
 oldname=next(k for k,v in subs.items() if v==target.split('-')[0]);guard(a[off-1]==p[off-1]==0xe8 and kind=='R_X86_64_PLT32','direct call encoding')
 if off in origrel:guard(origrel[off][1].split('-')[0]==oldname,'original relocation')
 else:guard(off+4+int.from_bytes(a[off:off+4],'little',signed=True)==oldsy[oldname],('original target',off,oldname))
 allow.update(range(off,off+4));evidence.append(dict(text_offset=off,original=oldname,routed=target.split('-')[0]))
guard(all(x==y or i in allow for i,(x,y) in enumerate(zip(a,p))),'other machine code changes')
guard({i:v for i,v in origrel.items() if i not in routes}=={i:v for i,v in newrel.items() if i not in routes},'other relocation change')
entry=['sla__store_new','sla__view_parse','sla__view_classify','sla__view_exec','sa_vec_new','sa_vec_free',*subs]
run('objcopy',*('--globalize-symbol='+k for k in entry),D/'routing.o',D/'visible.o');mapping=(old/'A-symbols.map').read_text()
for n in subs:
 if not any(l.split()[0]==n for l in mapping.splitlines()):mapping+=n+' sadiag_a_'+n+'\n'
(D/'rename.map').write_text(mapping);run('objcopy','--redefine-syms',D/'rename.map',D/'visible.o',D/'product-A.o');guard(section(D/'product-A.o')==p,'namespace altered text')
for n in subs:guard('sadiag_a_'+n in nmdefs(D/'product-A.o') and any('sadiag_l_'+n in nmdefs(x) for x in old.glob('product-L-*.o')),'missing real implementation')
stub='.text\n'
for k in ('hash','lookup'):
 stub+=f'.globl g3_diag_{k}_jmp\n.type g3_diag_{k}_jmp,@function\ng3_diag_{k}_jmp:\n#ifdef G3_COUNT\n pushfq\n incq g3_{k}_calls(%rip)\n popfq\n#endif\n jmp *g3_{k}_target(%rip)\n.size g3_diag_{k}_jmp,.-g3_diag_{k}_jmp\n'
stub+='.section .note.GNU-stack,"",@progbits\n';(D/'choice.S').write_text(stub)
fixture=opts.fixture.resolve(strict=True).read_text()
hook="""extern void sadiag_a_sla__view_hash(void),sadiag_l_sla__view_hash(void);
extern void sadiag_a_sla__store_find_slot_view__sret(void),sadiag_l_sla__store_find_slot_view__sret(void);
void (*g3_hash_target)(void),(*g3_lookup_target)(void);
uint64_t g3_hash_calls,g3_lookup_calls;
static int set_choice(void) {
 const char *v=getenv("G3_LOOKUP_CHOICES");if(!v||strlen(v)!=2||strspn(v,"AL")!=2)return 0;
 g3_hash_target=v[0]=='A'?sadiag_a_sla__view_hash:sadiag_l_sla__view_hash;
 g3_lookup_target=v[1]=='A'?sadiag_a_sla__store_find_slot_view__sret:sadiag_l_sla__store_find_slot_view__sret;
 return 1;}
"""
key='int main(int argc,char **argv){';guard(fixture.count(key)==1,'entry');fixture=fixture.replace(key,hook+key+'\n if(!set_choice())return 29;')
key='uint64_t start=clock_ns(),sum=0;';guard(fixture.count(key)==1,'timing');fixture=fixture.replace(key,'g3_hash_calls=g3_lookup_calls=0;\n '+key)
key='if(sum!=batches*B*code)return 14;';fixture=fixture.replace(key,key+'\n#ifdef G3_COUNT\n if(g3_hash_calls!=B*batches || g3_lookup_calls!=B*batches)return 30;\n#endif')
(D/'caller.c').write_text(fixture);sdk=opts.native_archive.resolve(strict=True);modules=opts.module_archive.resolve(strict=True)
exes={}
for mode in ('count','timed'):
 defs=['-DG3_COUNT'] if mode=='count' else []
 run('cc','-O2','-Wall','-Wextra',*defs,'-c',D/'caller.c','-o',D/(mode+'-caller.o'));run('cc',*defs,'-c',D/'choice.S','-o',D/(mode+'-choice.o'))
 for layout in ('asm-first','llvm-first'):
  asm=[D/'product-A.o'];llvm=sorted(old.glob('product-L-*.o'));objects=asm+llvm if layout=='asm-first' else llvm+asm
  dest=D/(mode+'-'+layout);run('cc','-no-pie','-Wl,--gc-sections,-z,noexecstack',D/(mode+'-caller.o'),D/(mode+'-choice.o'),*objects,'-Wl,--start-group',sdk,modules,'-Wl,--end-group','-lpthread','-lm','-ldl','-licuuc','-licudata','-o',dest);exes[(mode,layout)]=dest
def timed(exe,cmd,choice,batches,orig=False):
 env=dict(os.environ,G3_LOOKUP_CHOICES=choice);attr='AAA' if not orig else choice
 row=run('taskset','-c','1',exe,cmd,attr,batches,env=env).strip().split(',');guard(len(row)==4 and row[:3]==[cmd,attr,str(batches*16)],('bad reply',row));return float(row[3])
choices=['AA','AL','LA','LL'];layouts=['asm-first','llvm-first']
for layout,cmd,choice in itertools.product(layouts,('GET','INCR'),choices):timed(exes['count',layout],cmd,choice,1024)
print('PASS 16 counted cells: each command exactly one target hash and one lookup per timed operation; all replies checked',flush=True)
proof=dict(asm_source_sha256=sha(asm_s),original_text_sha256=hashlib.sha256(a).hexdigest(),routed_text_sha256=hashlib.sha256(p).hexdigest(),same_text_bytes_excluding_four_call_operands=len(a)-len(allow),four_routes=evidence,verified_other_relocations=len([i for i in origrel if i not in routes]),objects={p.name:sha(p) for p in sorted(old.glob('product-L-*.o'))},diagnostic_elfs={k[0]+'-'+k[1]:sha(p) for k,p in exes.items()})
(D/'proof.json').write_text(json.dumps(proof,indent=2)+'\n')
if opts.smoke_only:sys.exit(0)
base=['AA','LL','origA','LA','AL','origL']
with (D/'raw.csv').open('x',newline='') as f:
 w=csv.writer(f,lineterminator='\n');w.writerow(['cycle','layout','command','order','choice_hash_lookup','validated_requests','cpu_ns_req'])
 for i in range(4):
  for j,layout in enumerate(layouts if i%2==0 else list(reversed(layouts))):
   for ci,cmd in enumerate(('GET','INCR') if (i+j)%2==0 else ('INCR','GET')):
    k=(i*2+j+ci)%len(base);seq=base[k:]+base[:k]
    if (i+j+ci)%2:seq.reverse()
    for order,choice in enumerate(seq,1):
     if choice.startswith('orig'):ns=timed(old/(layout+'-offline'),cmd,'AAA' if choice=='origA' else 'LLL',24000,True)
     else:ns=timed(exes['timed',layout],cmd,choice,24000)
     w.writerow([i+1,layout,cmd,order,choice,384000,ns]);f.flush()
print('PASS 96 complete paired cells, including untouched all-ASM/all-LLVM diagnostic controls',flush=True)
