#!/usr/bin/env python3
"""Ordinary queued exact verbs, same-first-letter fallbacks, and persistence paths."""
import argparse,sys
from pathlib import Path
sys.dont_write_bytecode=True
from borrowed_command_fixtures import REWRITE_DISABLED,checked,server
WRONG=("error",b"WRONGTYPE Operation against a key holding the wrong kind of value")
NOTINT=("error",b"ERR value is not an integer or out of range")
def run(binary,work):
    for aof in (False,True):
        with server(binary,work,aof=aof,carriers=2,yield_every=1) as (s,f):
            c=[] if aof else [((b"BGREWRITEAOF",),REWRITE_DISABLED)]
            c.extend([((b"EcHo",b"ordinary"),b"ordinary"),((b"LPUSH",b"list",b"x"),1),
                      ((b"gEt",b"list"),WRONG),((b"SeT",b"quantity",b"text"),b"OK"),
                      ((b"iNcR",b"quantity"),NOTINT),((b"GET",b"quantity"),b"text"),
                      ((b"DEL",b"quantity"),1),((b"DECR",b"quantity"),-1),((b"INCR",b"quantity"),0),
                      ((b"SET",b"expiring",b"ok",b"PX",b"60000"),b"OK"),((b"GET",b"expiring"),b"ok"),
                      ((b"EXISTS",b"list"),1),((b"PING",),b"PONG")])
            checked(s,f,c)
    print("PASS mixed-case queued exact commands, DEL/ECHO/list/SET PX fallbacks, signed and nonnumeric values; AOF off/always")
if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--binary",type=Path,required=True);p.add_argument("--work-dir",type=Path,required=True)
    o=p.parse_args();o.work_dir.mkdir(parents=True,exist_ok=True);run(o.binary.resolve(strict=True),o.work_dir.resolve())
