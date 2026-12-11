#!/usr/bin/env python3
"""Ordinary queued commands, forced cooperative yields, and later buffer reuse."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import socket,sys
sys.dont_write_bytecode=True
from borrowed_command_fixtures import REWRITE_DISABLED,checked,server

def scenario(binary,work,carriers):
    with server(binary,work,carriers=carriers,yield_every=1) as (control,_):
        port=control.getpeername()[1]
        def client(i):
            with socket.create_connection(("127.0.0.1",port),timeout=10) as s,s.makefile("rb") as f:
                saved=[]
                for gen in range(12):
                    key=f"ordinary:{i}:{gen}".encode()
                    val=bytes([i+1,0,13,10,gen+32])*190+b"saved"
                    nkey=b"count:"+key
                    seq=[((b"BGREWRITEAOF",),REWRITE_DISABLED),((b"SET",key,val),b"OK"),
                         ((b"INCR",nkey),1),((b"DECR",nkey),0),((b"GET",key),val),
                         ((b"GET",nkey),b"0"),((b"PING",),b"PONG")]
                    checked(s,f,seq);saved.append((key,val))
                # Drive unrelated bytes through the same connection, then read
                # every independently retained value on a different connection.
                checked(s,f,[((b"PING",),b"PONG")]*32)
            with socket.create_connection(("127.0.0.1",port),timeout=10) as s,s.makefile("rb") as f:
                checked(s,f,[((b"GET",k),v) for k,v in reversed(saved)])
            return len(saved)
        with ThreadPoolExecutor(4) as pool:
            if sum(pool.map(client,range(4)))!=48:raise AssertionError("incomplete fixture")
    print(f"PASS {carriers} carriers, 4 clients, 48 distinct persisted values, 48 ordered executor-prefixed pipelines, forced yield=1")
if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--binary",type=Path,required=True);p.add_argument("--work-dir",type=Path,required=True)
    a=p.parse_args();a.work_dir.mkdir(exist_ok=True,parents=True)
    for c in (1,2,7):scenario(a.binary.resolve(strict=True),a.work_dir.resolve(),c)
