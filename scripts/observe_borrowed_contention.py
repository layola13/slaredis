#!/usr/bin/env python3
"""Diagnostic only: count borrowed vs owned paths under the same normal c50/P16 client."""
import argparse,csv,io,json,os,subprocess,sys
from pathlib import Path
sys.dont_write_bytecode=True
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tests"))
from borrowed_command_fixtures import server,checked,stats
CMDS={"SET":("SET","benchkey","abc"),"GET":("GET","benchkey"),"INCR":("INCR","benchcount")}
def observe(a,tag,cmd):
    init=os.sched_getaffinity(0); servercp=set(map(int,a.server_cpus.split(",")));clientcp=set(map(int,a.client_cpus.split(",")))
    if servercp&clientcp or not(servercp|clientcp)<=init:raise ValueError("disjoint available CPU sets required")
    try:
        os.sched_setaffinity(0,servercp)
        with server(getattr(a,tag),a.out,carriers=None,yield_every=128) as (s,f):
            os.sched_setaffinity(0,clientcp);port=s.getpeername()[1]
            checked(s,f,[((b"SET",b"benchkey",b"abc"),b"OK")]);before=stats(s,f)
            run=subprocess.run([str(a.bench),"-h","127.0.0.1","-p",str(port),"-c","50","-P","16","--csv","-n",str(a.requests),*CMDS[cmd]],text=True,capture_output=True,check=True,timeout=35)
            if len(list(csv.DictReader(io.StringIO(run.stdout))))!=1 or any(s and not s.startswith("WARNING: Could not fetch server CONFIG") for s in run.stderr.splitlines()):
                raise RuntimeError("abnormal benchmark diagnostic output")
            after=stats(s,f)
            checked(s,f,[((b"GET",b"benchcount" if cmd=="INCR" else b"benchkey"),str(a.requests).encode() if cmd=="INCR" else b"abc")])
    finally:os.sched_setaffinity(0,init)
    v=[yy-xx for xx,yy in zip(before,after)];v[0]-=1;v[1]-=len(b"INLINESTATS")
    if min(v)<0:raise AssertionError(v)
    observed=sum(v[4:8]);cmdargs=len(CMDS[cmd])
    if tag=="old" and observed:raise AssertionError(v)
    if v[0]+v[8]<(a.requests-observed)*cmdargs:raise AssertionError(v)
    if observed>a.requests or any(x for i,x in enumerate(v[4:8]) if i!={"GET":0,"SET":1,"INCR":2}[cmd]):raise AssertionError(v)
    return {"variant":tag,"cmd":cmd,"requests":a.requests,"borrowed":observed,"owned_copy_count":v[0],"owned_bytes":v[1],"queue_arg_clones":v[2],"queue_clone_bytes":v[3],"direct_owned_arg_count":v[8],"direct_owned_bytes":v[9],"excess_owned_args_over_workload":v[0]+v[8]-(a.requests-observed)*cmdargs}
if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for k in ("old","new","out","bench"):p.add_argument("--"+k,type=Path,required=True)
    p.add_argument("--requests",type=int,default=100000);p.add_argument("--server-cpus",default="0,1,2,3,4,5,6");p.add_argument("--client-cpus",default="8")
    a=p.parse_args();a.out=a.out.resolve();a.out.mkdir(parents=True,exist_ok=False)
    for k in ("old","new","bench"):setattr(a,k,getattr(a,k).resolve(strict=True))
    rows=[]
    for r in range(2):
        for cmd in CMDS:
            for tag in (("old","new") if r==0 else ("new","old")):
                row=observe(a,tag,cmd);row["round"]=r+1;rows.append(row)
                print(json.dumps(row),flush=True)
                (a.out/"counts.json").write_text(json.dumps(rows,indent=2)+"\n")
