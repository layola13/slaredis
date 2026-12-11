#!/usr/bin/env python3
"""Instrument actual argument copy sites in private source copies; NEVER use these builds for timing."""
import argparse
import hashlib
import json
import os
import re
from pathlib import Path
import shutil
import subprocess
import sys

sys.dont_write_bytecode=True
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tests"))
from borrowed_command_fixtures import counters

C = """#include <stdint.h>
#include <stdatomic.h>
static _Atomic uint64_t c[10];
uint64_t slaredis_probe_note(uint64_t kind, uint64_t n) {
    if(kind < 2) {
        atomic_fetch_add_explicit(&c[2*kind],1,memory_order_relaxed);
        atomic_fetch_add_explicit(&c[2*kind+1],n,memory_order_relaxed);
    } else if(kind==2 && n>=1 && n<=4) {
        atomic_fetch_add_explicit(&c[3+n],1,memory_order_relaxed);
    } else if(kind==3) {
        atomic_fetch_add_explicit(&c[8],1,memory_order_relaxed);
        atomic_fetch_add_explicit(&c[9],n,memory_order_relaxed);
    }
    return 0;
}
uint64_t slaredis_probe_read(uint64_t i) {
    return i<10 ? atomic_load_explicit(&c[i],memory_order_relaxed) : 0;
}
"""

def once(text, key, replacement):
    if text.count(key)!=1: raise RuntimeError("instrumentation source mismatch: "+key)
    return text.replace(key,replacement)

def run(cmd,cwd,env):
    with (cwd/"build.log").open("ab") as f:
        subprocess.run(cmd,cwd=cwd,env=env,stdout=f,stderr=subprocess.STDOUT,check=True)

def source_copy(src,dst,is_trial):
    files=subprocess.check_output(["git","-C",str(src),"ls-files","-z","--","src"]).decode().strip("\0").split("\0")
    for name in files:
        dstfile=dst/name;dstfile.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(src/name,dstfile)
    ext='@import "borrow_diag.sai"\n'
    (dst/"src/borrow_diag.sai").write_text('@extern slaredis_probe_note(kind: u64, n: u64) -> u64\n@extern slaredis_probe_read(index: u64) -> u64\n')
    rp=dst/"src/resp.sla"; gp=dst/"src/gserver.sla"
    r=rp.read_text();g=gp.read_text()
    material="let arg2 = sa_vec_u8_extend_from_vec(arg, buf, n2, blen_u);"
    r=once(r,material,"let di0: u64 = slaredis_probe_note(0, blen_u);\n                "+material)
    clone="out.push(bytes_clone(&args[i]));"
    g=once(g,clone,"let di1: u64 = slaredis_probe_note(1, len(args[i]));\n        "+clone)
    if is_trial:
        borrow="let seg = view_exec(&(*ctx).store, cmd, &(*job).inbuf, &vp, now_ms, Vec::new());"
        g=once(g,borrow,"let di2: u64 = slaredis_probe_note(2, cmd);\n    "+borrow)
    g=once(g,'return resp_bulk(Vec::new(), &p4);', """let diag = bytes_push_lit(p4, STR_PTR(" diag="), STR_LEN(" diag="));
    let j: u64 = 0;
    while j < 10 {
        if j > 0 { diag.push(44); };
        let n: u64 = slaredis_probe_read(j);
        diag = append_i64(diag, n as i64);
        j = j + 1;
    }
    return resp_bulk(Vec::new(), &diag);""")
    vp=dst/"src/view.sla";v=vp.read_text()
    direct="args.push(view_copy(buf, view_off(vp, k), view_len(vp, k)));"
    v=once(v,direct,"let di3: u64 = slaredis_probe_note(3, view_len(vp, k));\n        "+direct)
    rp.write_text(ext+r);gp.write_text(ext+g);vp.write_text(ext+v)

def proof(args):
    d=args.out.resolve();d.mkdir(parents=True,exist_ok=False)
    env=dict(os.environ,SLA_NO_FRESHNESS_CACHE="1")
    (d/"diag.c").write_text(C)
    run(["cc","-std=c11","-O2","-Wall","-Werror","-c","diag.c","-o","probe.o"],d,env)
    arch=d/"libsa_std_asm_modules.a";shutil.copyfile(args.modules.resolve(strict=True),arch)
    run(["ar","rcs",str(arch),"probe.o"],d,env);env["SA_ASM_MODULES_ARCHIVE"]=str(arch)
    report={}
    for tag,repo in (("control",args.old),("candidate",args.trial)):
        dst=d/tag;dst.mkdir();(dst/"sa_std").symlink_to(Path(env["SA_STD_DIR"]).resolve(),target_is_directory=True);source_copy(repo.resolve(strict=True),dst,tag=="candidate")
        run([str(args.llvm.resolve(strict=True)),"sla","build","src/main.sla","--out",str(dst/"diag.sa")],dst,env)
        run([str(args.asm.resolve(strict=True)),"build-asm",str(dst/"diag.sa"),"--asm-driver=hosted","-o",str(dst/"diag")],dst,env)
        assembly=(dst/"diag.s").read_text()
        for func in ["sla__resp_parse","sla__g_clone_args","sla__view_materialize"]+(["sla__g_try_borrowed_command"] if tag=="candidate" else []):
            label="\n"+func+":\n"; start=assembly.index(label)+len(label)
            # Local source labels contain _L_; ordinary functions have no such infix.
            nxt=re.search(r"(?m)^sla__(?![^:\n]*_L_)[A-Za-z0-9_]+:$",assembly[start:])
            if not nxt:raise RuntimeError("missing function extent for "+func)
            body=assembly[start:start+nxt.start()]
            if "call slaredis_probe_note" not in body:raise RuntimeError("copy witness absent "+func)
        report[tag]={"instrumented_elf_sha256":hashlib.sha256((dst/"diag").read_bytes()).hexdigest(),
                     "observed":counters(dst/"diag",d,tag=="candidate",args.queue_once)}
        print(tag,json.dumps(report[tag]),flush=True)
    (d/"evidence.json").write_text(json.dumps(report,indent=2)+"\n")

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for arg in ("old","trial","out","asm","llvm","modules"):p.add_argument("--"+arg,required=True,type=Path)
    p.add_argument("--queue-once",action="store_true",help="expect the candidate to materialize eligible queued arguments directly")
    proof(p.parse_args())
