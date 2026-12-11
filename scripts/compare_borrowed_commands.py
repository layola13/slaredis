#!/usr/bin/env python3
"""Balanced four-arm, same-window Redis default and poll on an owned Linux localhost."""
import argparse,csv,hashlib,json,os,platform,statistics,sys
from pathlib import Path
from types import SimpleNamespace

sys.dont_write_bytecode=True
ARMS=("old_asm","new_asm","old_llvm","new_llvm")
ORDER=((0,1,3,2),(1,2,0,3),(2,3,1,0),(3,0,2,1))
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def main():
    p=argparse.ArgumentParser(description=__doc__)
    for k in (*ARMS,"sci","bench","out"):p.add_argument("--"+k.replace("_","-"),dest=k,required=True,type=Path)
    p.add_argument("--requests",type=int,default=1000000)
    p.add_argument("--models",nargs="+",choices=("default","poll"),default=("default","poll"))
    p.add_argument("--commands",nargs="+",choices=("SET","GET","INCR"),default=("SET","GET","INCR"))
    p.add_argument("--default-server",default="0,1,2,3,4,5,6");p.add_argument("--default-client",default="8")
    p.add_argument("--poll-server",default="1");p.add_argument("--poll-client",default="2")
    a=p.parse_args()
    sys.path.insert(0,str(a.sci.resolve(strict=True)/"scripts"))
    import compare_slaredis_hosted as lib
    out=a.out.resolve();out.mkdir(parents=True,exist_ok=False)
    bins={k:getattr(a,k).resolve(strict=True) for k in ARMS};bench=a.bench.resolve(strict=True)
    receipt={"inputs":{k:sha(v) for k,v in {**bins,"redis-benchmark":bench,"sci_driver":Path(lib.__file__)}.items()},
             "kernel":platform.platform(),"cpu":sorted(os.sched_getaffinity(0)),"order":ORDER,"requests":a.requests}
    (out/"inputs.json").write_text(json.dumps(receipt,indent=2)+"\n")
    cols="model command round order arm utc rps p99_ms user_s sys_s requests threads server_cpus client_cpus load_before controls_passed".split()
    with (out/"raw.csv").open("w",newline="") as fp:
        w=csv.DictWriter(fp,fieldnames=cols);w.writeheader();fp.flush()
        for model in a.models:
            server=lib.cpulist(getattr(a,model+"_server"));client=lib.cpulist(getattr(a,model+"_client"))
            if server&client or not (server|client)<=os.sched_getaffinity(0):raise ValueError("disjoint available CPUs required")
            for cmd in a.commands:
                opts=SimpleNamespace(model=model,command=cmd,requests=a.requests,io_diagnostic=False); by=[]
                for r,order in enumerate(ORDER,1):
                    group={};by.append(group)
                    for j,index in enumerate(order,1):
                        tag=ARMS[index];stage=out/f"{model}-{cmd}-{r}-{tag}"
                        lib.arm(opts,bins[tag],stage,j,str(bench),server,client)
                        z=json.loads((stage/"result.json").read_text())
                        row=dict(model=model,command=cmd,round=r,order=j,arm=tag,utc=z["utc"],rps=float(z["client"]["rps"]),
                                 p99_ms=float(z["client"]["p99_latency_ms"]),user_s=round(z["delta"]["user_s"],4),sys_s=round(z["delta"]["system_s"],4),
                                 requests=z["requests"],threads=z["threads"],server_cpus=";".join(map(str,z["server_cpus"])),client_cpus=";".join(map(str,z["client_cpus"])),
                                 load_before=";".join(z["load_before"]),controls_passed=bool(z["verified_postcondition"]))
                        w.writerow(row);fp.flush();group[tag]=row
                pairs={}
                for numerator,denominator in (("new_asm","new_llvm"),("new_asm","old_asm"),("old_asm","old_llvm"),("new_llvm","old_llvm")):
                    key=numerator+"/"+denominator
                    ratios=[g[numerator]["rps"]/g[denominator]["rps"] for g in by];tails=[g[numerator]["p99_ms"]/g[denominator]["p99_ms"] for g in by]
                    pairs[key]={"ratio_by_round":ratios,"median":statistics.median(ratios),"p99_ratio_by_round":tails,"p99_ratio_median":statistics.median(tails)}
                result={"pairs":pairs,"median_by_arm":{k:{field:statistics.median(g[k][field] for g in by) for field in ("rps","p99_ms","user_s","sys_s")} for k in ARMS}}
                (out/f"{model}-{cmd}.json").write_text(json.dumps(result,indent=2)+"\n")
                print("COMPLETE",model,cmd,json.dumps(result),flush=True)
if __name__=="__main__":main()
