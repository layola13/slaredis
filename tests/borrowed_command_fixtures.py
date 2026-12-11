#!/usr/bin/env python3
"""Normal local RESP traffic witnessing borrowed input, order, AUTH and AOF boundaries."""
import argparse
from contextlib import contextmanager
from pathlib import Path
import os
import re
import socket
import subprocess
import tempfile
import time

PASSWORD=b"owned-ordinary-fixture"
REWRITE_DISABLED=("error",b"ERR BGREWRITEAOF requires AOF persistence to be enabled")
NOAUTH=("error",b"NOAUTH Authentication required.")
HOTKEY=b"fixture-key";INTKEY=b"fixture-count";VALUE=b"abc\x00xyz"
def frame(words):
    return b"*%d\r\n"%len(words)+b"".join(b"$%d\r\n"%len(x)+x+b"\r\n" for x in words)

def reply(f):
    head=f.readline(8192)
    if not head.endswith(b"\r\n"):raise RuntimeError("incomplete response")
    typ,body=head[:1],head[1:-2]
    if typ==b"+":return body
    if typ==b"-":return ("error",body)
    if typ==b":":return int(body)
    if typ==b"$":
        n=int(body)
        if n==-1:return None
        if not 0<=n<=65536:raise RuntimeError("unexpected fixture response size")
        payload=f.read(n)
        if len(payload)!=n or f.read(2)!=b"\r\n":raise RuntimeError("incomplete bulk response")
        return payload
    raise RuntimeError("unexpected response kind")

def checked(s,f,commands,fragment=False):
    packet=b"".join(frame(w) for w,_ in commands)
    if fragment:
        s.sendall(packet[:9]);time.sleep(.015);s.sendall(packet[9:23]);time.sleep(.015);s.sendall(packet[23:])
    else:s.sendall(packet)
    for words,want in commands:
        val=reply(f)
        if val!=want:raise AssertionError(f"{words[0]!r} expected {str(want)[:90]}, received {str(val)[:90]}")

@contextmanager
def server(binary,work,*,password=False,aof=False,carriers=1,yield_every=0):
    with tempfile.TemporaryDirectory(prefix="borrow-fixture-",dir=work) as td:
        d=Path(td)
        with socket.socket() as probe:
            probe.bind(("127.0.0.1",0));port=probe.getsockname()[1]
        env=dict(os.environ)
        for k in ("SLAREDIS_PASSWORD","SLAREDIS_LOOP_MODEL","SLAREDIS_AOF_PATH","SLAREDIS_AOF_FSYNC","SA_TASK_CARRIERS"):env.pop(k,None)
        env.update(SLAREDIS_HOST="127.0.0.1",SLAREDIS_PORT=str(port),SLAREDIS_YIELD_EVERY=str(yield_every),SA_POLICY_ALLOW_ALL="1")
        if carriers is not None:env["SA_TASK_CARRIERS"]=str(carriers)
        if password:env["SLAREDIS_PASSWORD"]=PASSWORD.decode()
        if aof:env.update(SLAREDIS_AOF_PATH=str(d/"fixture.aof"),SLAREDIS_AOF_FSYNC="always")
        with (d/"server.log").open("wb") as log:
            proc=subprocess.Popen([str(binary)],cwd=d,env=env,stdout=log,stderr=log)
            try:
                for _ in range(160):
                    if proc.poll() is not None:raise RuntimeError("normal server stopped at startup")
                    try:s=socket.create_connection(("127.0.0.1",port),.25);break
                    except OSError:time.sleep(.025)
                else:raise RuntimeError("local fixture not ready")
                with s,s.makefile("rb") as f:
                    s.settimeout(8);yield s,f
                if proc.poll() is not None:raise RuntimeError("ordinary traffic stopped server")
            finally:
                if proc.poll() is None:
                    proc.terminate()
                    try:proc.wait(3)
                    except subprocess.TimeoutExpired:proc.kill();proc.wait()

def hot(n):
    return [item for _ in range(n) for item in [
        ((b"SET",HOTKEY,VALUE),b"OK"),((b"gEt",HOTKEY),VALUE),((b"INCR",INTKEY),1),((b"DECR",INTKEY),0)]]

def queued():
    return [((b"BGREWRITEAOF",),REWRITE_DISABLED),((b"SET",HOTKEY,VALUE),b"OK"),
            ((b"GET",HOTKEY),VALUE),((b"INCR",INTKEY),1),((b"DECR",INTKEY),0)]

def basic(binary,work):
    with server(binary,work,carriers=1) as (s,f):
        checked(s,f,hot(16));checked(s,f,queued());checked(s,f,[((b"GET",INTKEY),b"0")])
    with server(binary,work,carriers=2,yield_every=1,password=True) as (s,f):
        checked(s,f,[((b"GET",HOTKEY),NOAUTH),((b"AUTH",PASSWORD),b"OK"),*hot(2),
                     ((b"SET",b"options",b"ttl",b"PX",b"60000"),b"OK"),((b"GET",b"options"),b"ttl")])
        # Valid binary value spans two driver reads. Replace the input with
        # subsequent requests, then read the saved value after a forced yield.
        value=(b"\x00owned\r\n"*1133)+b"tail"
        checked(s,f,[((b"SET",b"persist",value),b"OK")],fragment=True)
        checked(s,f,[((b"PING",),b"PONG")]*12+[((b"GET",b"persist"),value)])
    with server(binary,work,carriers=2,yield_every=1,aof=True) as (s,f):
        checked(s,f,hot(4))
    print("PASS canonical binary values, ordered queued pipeline, AUTH, SET PX, partial delivery, forced yields and AOF-always")

def stats(s,f):
    s.sendall(frame((b"INLINESTATS",)));r=reply(f)
    m=re.fullmatch(rb"inline_hit=\d+ inline_miss=\d+ diag=(\d+(?:,\d+){9})",r or b"")
    if not m:raise AssertionError("diagnostic fields absent")
    return list(map(int,m[1].split(b",")))

def counters(binary,work,trial,queue_once=False):
    evidence={}
    for name,cmds,aof in (("synchronous",hot(16),False),("queued",queued(),False),("aof",hot(4),True)):
        with server(binary,work,carriers=1,yield_every=0,aof=aof) as (s,f):
            before=stats(s,f);checked(s,f,cmds);after=stats(s,f)
        v=[y-x for x,y in zip(before,after)]
        # The final INLINESTATS request copies its own one 11-byte argument.
        v[0]-=1;v[1]-=len(b"INLINESTATS")
        material=[w for w,_ in cmds if not trial or (name=="queued" and (not queue_once or w[0]==b"BGREWRITEAOF")) or (name=="aof" and w[0].upper()!=b"GET")]
        expected_n=sum(map(len,material));expected_bytes=sum(len(a) for w in material for a in w)
        if v[:2]!=[expected_n,expected_bytes]:raise AssertionError((name,"materialized argc/bytes",v,expected_n,expected_bytes))
        want_hits=([16]*4 if name=="synchronous" else [4,0,0,0] if name=="aof" else [0]*4) if trial else [0]*4
        if v[4:8]!=want_hits:raise AssertionError((name,"wrong borrowed command kind",v,want_hits))
        ordered_direct=[w for w,_ in cmds if trial and queue_once and name=="queued" and w[0]!=b"BGREWRITEAOF"]
        expected_direct=[sum(map(len,ordered_direct)),sum(len(x) for w in ordered_direct for x in w)]
        if v[8:]!=expected_direct:raise AssertionError((name,"direct owned args",v[8:],expected_direct))
        if name=="queued":
            if v[2:4]!=[expected_n,expected_bytes]:raise AssertionError(("queued command did not own every arg",v))
        elif name=="synchronous" and v[2:4]!=[0,0]:raise AssertionError(("unexpected queue in single-client witness",v))
        evidence[name]={"owned_arg_copies":v[0],"owned_arg_bytes":v[1],"queued_arg_clones":v[2],"queued_clone_bytes":v[3],"view_GET_SET_INCR_DECR":v[4:8],"direct_owned_arg_count":v[8],"direct_owned_bytes":v[9]}
    return evidence

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--binary",required=True,type=Path);p.add_argument("--work-dir",required=True,type=Path)
    a=p.parse_args();a.work_dir.mkdir(parents=True,exist_ok=True);basic(a.binary.resolve(strict=True),a.work_dir.resolve())
