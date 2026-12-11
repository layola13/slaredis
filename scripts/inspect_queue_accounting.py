#!/usr/bin/env python3
"""Diagnostic (not acceptance): compare owned Redis artifacts, IO accounting, and runnable carriers."""
import argparse,csv,hashlib,json,os,shlex,sys
from pathlib import Path
from types import SimpleNamespace
sys.dont_write_bytecode=True

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    for k in ("sci","asm","llvm","bench","out"):ap.add_argument("--"+k,type=Path,required=True)
    ap.add_argument("--server-cpus",default="0,1,2,3,4,5,6");ap.add_argument("--client-cpus",default="8");ap.add_argument("--requests",type=int,default=200000)
    a=ap.parse_args();sys.path.insert(0,str(a.sci.resolve(strict=True)/"scripts"))
    import compare_slaredis_hosted as lib
    d=a.out.resolve();d.mkdir(parents=True,exist_ok=False)
    cp=lib.cpulist(a.server_cpus);cl=lib.cpulist(a.client_cpus)
    if cp&cl or not (cp|cl)<=os.sched_getaffinity(0):raise ValueError("disjoint available CPU sets required")
    orig=lib.snapshot
    def snapshot(pid,account):
        s=orig(pid,account); tasks=list((Path("/proc")/str(pid)/"task").iterdir())
        s.update(csw_vol=0,csw_invol=0,run_ns=0,runqueue_ns=0,sched_slices=0)
        for t in tasks:
            u=(t/"status").read_text()
            for field,key in (("voluntary_ctxt_switches:","csw_vol"),("nonvoluntary_ctxt_switches:","csw_invol")):
                s[key]+=int(next(line.split()[1] for line in u.splitlines() if line.startswith(field)))
            runt,wait,slices=map(int,(t/"schedstat").read_text().split())
            for k,v in (("run_ns",runt),("runqueue_ns",wait),("sched_slices",slices)):s[k]+=v
        return s
    lib.snapshot=snapshot
    bins={k:getattr(a,k).resolve(strict=True) for k in ("asm","llvm")};io=a.bench.resolve(strict=True)
    inputs={k:hashlib.sha256(v.read_bytes()).hexdigest() for k,v in {**bins,"client":io}.items()}
    wrappers={}
    for carrier in ("one","default"):
        for be,binary in bins.items():
            k=carrier+"_"+be;wrapper=d/k
            opt="export SA_TASK_CARRIERS=1" if carrier=="one" else "unset SA_TASK_CARRIERS"
            wrapper.write_text("#!/bin/sh\n"+opt+"\nexec "+shlex.quote(str(binary))+"\n");wrapper.chmod(0o700);wrappers[k]=wrapper
    (d/"inputs.json").write_text(json.dumps(inputs,indent=2)+"\n")
    order=(("one_asm","default_asm","default_llvm","one_llvm"),("default_asm","one_llvm","one_asm","default_llvm"),("one_llvm","default_llvm","default_asm","one_asm"),("default_llvm","one_asm","one_llvm","default_asm"))
    with (d/"observations.csv").open("w",newline="") as fp:
        writer=None
        for r,keys in enumerate(order,1):
            for j,k in enumerate(keys,1):
                stage=d/f"{r}-{k}";opt=SimpleNamespace(model="default",command="INCR",requests=a.requests,io_diagnostic=True)
                lib.arm(opt,wrappers[k],stage,j,str(io),cp,cl);q=json.loads((stage/"result.json").read_text())
                row=dict(round=r,order=j,arm=k,utc=q["utc"],requests=q["requests"],threads=q["threads"],control=q["verified_postcondition"],rps=q["client"]["rps"],p99=q["client"]["p99_latency_ms"],load_before=";".join(q["load_before"]),**q["delta"])
                if writer is None:writer=csv.DictWriter(fp,fieldnames=list(row),lineterminator="\n");writer.writeheader()
                writer.writerow(row);fp.flush()
if __name__=="__main__":main()
