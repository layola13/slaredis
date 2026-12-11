#!/usr/bin/env python3
"""Compare two owned poll-server binaries on Linux, on fixed-rate localhost waves.
Compile the sibling C requester first. Results are attribution, NOT peak acceptance."""
import argparse, csv, datetime, hashlib, json, os, platform, select, socket, subprocess, time
from pathlib import Path

def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

def pin(cpu):
    return lambda: os.sched_setaffinity(0,{cpu})

def line(p,timeout):
    if not select.select([p.stdout],[],[],timeout)[0]: raise TimeoutError("client phase marker")
    s=p.stdout.readline().strip()
    if not s: raise RuntimeError(f"client exited or closed output (status {p.poll()})")
    return s

def command(port,args,want):
    wire=(f"*{len(args)}\r\n"+"".join(f"${len(x)}\r\n{x}\r\n" for x in args)).encode()
    with socket.create_connection(("127.0.0.1",port),timeout=2) as s:
        s.sendall(wire); reply=bytearray()
        while len(reply)<len(want):
            part=s.recv(len(want)-len(reply))
            if not part: raise ValueError("short response")
            reply.extend(part)
        if reply!=want: raise ValueError((args[0],reply,want))

def sample(pid):
    prefix=Path(f"/proc/{pid}")
    v=prefix.joinpath("stat").read_text().rsplit(")",1)[1].split()
    out={"uticks":int(v[11]),"sticks":int(v[12]),"minor_faults":int(v[7]),"major_faults":int(v[9])}
    status={k:v.strip() for k,v in (s.split(":",1) for s in prefix.joinpath("status").read_text().splitlines())}
    out["threads"]=int(status["Threads"])
    for k in ("voluntary_ctxt_switches","nonvoluntary_ctxt_switches"):
        if k in status: out[k]=int(status[k])
    for k,n in (("syscr","proc_reads"),("syscw","proc_writes"),("rchar","proc_rchar"),("wchar","proc_wchar")):
        try:
            io=dict(l.split(": ") for l in prefix.joinpath("io").read_text().splitlines())
            out[n]=int(io[k])
        except (OSError,KeyError): pass
    try:
        s=prefix.joinpath("schedstat").read_text().split()
        if len(s)>=3: out.update(zip(("running_ns","runqueue_ns","slices"),map(int,s[:3])))
    except OSError: pass
    return out

def stop(p):
    if p is None or p.poll() is not None: return
    p.terminate()
    try:p.wait(timeout=3)
    except subprocess.TimeoutExpired:p.kill();p.wait(timeout=3)

def arm(a,bi,r,idx,depth,verb,tag):
    env=dict(os.environ)
    for key in tuple(env):
        if key.startswith(("SLAREDIS_","SA_TASK_")): del env[key]
    with socket.socket(socket.AF_INET,socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1",0));port=s.getsockname()[1]
    env.update(SLAREDIS_LOOP_MODEL="poll",SLAREDIS_HOST="127.0.0.1",SLAREDIS_PORT=str(port),SA_POLICY_ALLOW_ALL="1")
    home=a.out/f"{idx:02d}-{tag}-{verb}-p{depth}";home.mkdir()
    p=c=None; log=(home/"server.log").open("w");err=(home/"client.err").open("w")
    try:
        p=subprocess.Popen([str(bi)],cwd=home,env=env,stdout=log,stderr=log,preexec_fn=pin(a.server_cpu))
        for _ in range(100):
            if p.poll() is not None:raise RuntimeError(f"server exit {p.returncode}")
            try: command(port,["PING"],b"+PONG\r\n");break
            except ConnectionError: time.sleep(0.03)
        else:raise TimeoutError("poll startup")
        command(port,["SET","benchcount","10000000"],b"+OK\r\n");command(port,["SET","benchkeypad","abcde"],b"+OK\r\n")
        c=subprocess.Popen([str(a.client),str(port),verb,str(depth),str(a.requests),str(a.rate)],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=err,text=True,bufsize=1,preexec_fn=pin(a.client_cpu))
        if line(c,15)!="READY":raise ValueError("warmup")
        utc=datetime.datetime.now(datetime.timezone.utc).isoformat();load=os.getloadavg()[0]
        before=sample(p.pid);c.stdin.write("G");c.stdin.flush()
        result=json.loads(line(c,max(15,3*a.requests/a.rate+10)));after=sample(p.pid)
        if before["threads"]!=after["threads"]:raise ValueError("server thread count changed")
        c.stdin.write("D");c.stdin.flush()
        if c.wait(timeout=5)!=0:raise ValueError("client exit")
        expected=10000000+(result["requests"]+result["warm_requests"] if verb=="INCR" else 0)
        command(port,["GET","benchcount"],f"$8\r\n{expected:08d}\r\n".encode())
        command(port,["GET","benchkeypad"],b"$5\r\nabcde\r\n");command(port,["PING"],b"+PONG\r\n")
        d={k:after[k]-val for k,val in before.items() if k!="threads"}
        row=dict(round=r,order=idx,backend=tag,command=verb,depth=depth,target_rps=a.rate,utc=utc,load=load,
                 actual_rps=round(result["requests"]*1e9/result["duration_ns"],2),server_threads=before["threads"],
                 user_ns_req=round(d["uticks"]*1e9/a.hz/a.requests,2),system_ns_req=round(d["sticks"]*1e9/a.hz/a.requests,2),
                 final_counter=expected,controls_passed=1,**result,**d)
        (home/"result.json").write_text(json.dumps(dict(row=row,before=before,after=after),indent=2)+"\n")
        return row
    finally:
        stop(c);stop(p);log.close();err.close()

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("asm","llvm","client","out"):p.add_argument("--"+name,type=Path,required=True)
    p.add_argument("--requests",type=int,default=1600000);p.add_argument("--rounds",type=int,choices=range(1,9),default=3)
    p.add_argument("--rate",type=int,default=300000);p.add_argument("--server-cpu",type=int,default=1);p.add_argument("--client-cpu",type=int,default=2)
    a=p.parse_args();a.hz=os.sysconf("SC_CLK_TCK")
    for k in ("asm","llvm","client"):setattr(a,k,getattr(a,k).resolve(strict=True))
    a.out=a.out.resolve();a.out.mkdir(exist_ok=False,parents=True)
    if a.server_cpu==a.client_cpu or not {a.server_cpu,a.client_cpu}.issubset(os.sched_getaffinity(0)):raise ValueError("disjoint available CPU IDs required")
    resp={"sha256":{k:sha(getattr(a,k)) for k in ("asm","llvm","client")},"kernel":platform.platform(),"clk_tck":a.hz,"cpu":sorted(os.sched_getaffinity(0)),"server_cpu":a.server_cpu,"client_cpu":a.client_cpu,"requests":a.requests,"rate":a.rate,"rounds":a.rounds}
    (a.out/"inputs.json").write_text(json.dumps(resp,indent=2)+"\n")
    print(json.dumps(resp),flush=True)
    cells=[(16,"GET"),(64,"INCR"),(16,"INCR"),(64,"GET")];idx=0
    with (a.out/"raw.csv").open("w",newline="") as f:
        w=None
        for r in range(a.rounds):
            for j in range(4):
                depth,verb=cells[(j+2*r)%4];order=("asm","llvm") if (r+(j%2))%2==0 else ("llvm","asm")
                for tag in order:
                    idx+=1
                    row=arm(a,getattr(a,tag),r+1,idx,depth,verb,tag)
                    if w is None:w=csv.DictWriter(f,fieldnames=row);w.writeheader()
                    w.writerow(row);f.flush()
                    print(idx,tag,verb,depth,row["actual_rps"],"cpu ns/req",row["user_ns_req"],row["system_ns_req"],"wave p99 ms",round(row["wave_p99_ns"]/1e6,3),flush=True)
if __name__=="__main__":main()
