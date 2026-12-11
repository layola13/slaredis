#!/usr/bin/env python3
from pathlib import Path
import argparse,os,sys,subprocess
p=argparse.ArgumentParser(description="Offline call counts on two product ASM files, never used for timing.")
for name in ('old-asm-s','new-asm-s','native-archive','module-archive','out'):
 p.add_argument('--'+name,type=Path,required=True)
args=p.parse_args();d=args.out.resolve();d.mkdir(parents=True,exist_ok=False)
caller=Path(__file__).resolve().parent/'observed-calls.c'
def run(*a):subprocess.run([str(x) for x in a],check=True)
p0=args.old_asm_s.resolve(strict=True);p1=args.new_asm_s.resolve(strict=True)
for ix,p in enumerate((p0,p1)):
 s=p.read_text()
 for fn,count in [('sla__view_hash','observed_hash'),('sla__fh_peek','observed_lookup'),('sla__view_eq_vec','observed_eq')]:
  x=fn+':\n    pushq %rbp\n';assert s.count(x)==1
  s=s.replace(x,fn+':\n    pushfq\n    incq '+count+'(%rip)\n    popfq\n    pushq %rbp\n');s+='\n.bss\n.balign 8\n.globl '+count+'\n'+count+':\n    .quad 0\n'
 asm=d/f'arm{ix}.s';asm.write_text(s);raw=d/f'arm{ix}.o';run('cc','-c',asm,'-o',raw)
 obj=d/f'arm{ix}-exposed.o';syms='sla__store_new sla__view_parse sla__view_classify sla__view_exec sla__store_sweep sla__entry_tombstone sa_vec_free sa_vec_new'.split()
 run('objcopy',*('--globalize-symbol='+n for n in syms),'--redefine-sym','main=g3_offline_original_main',raw,obj)
 exe=d/f'arm{ix}';run('cc','-O2','-Wall','-Wextra','-Werror','-no-pie','-Wl,--gc-sections,-z,noexecstack',caller,obj,'-Wl,--start-group',args.native_archive.resolve(strict=True),args.module_archive.resolve(strict=True),'-Wl,--end-group','-lpthread','-lm','-ldl','-licuuc','-licudata','-o',exe);run(exe,ix)
