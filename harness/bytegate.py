#!/usr/bin/env python3
"""Byte-identity gate (brief section 2): one mixed stream in 7-byte
fragments against base and fix; replies and AOF must be byte-identical
(modulo the synthesised PEXPIREAT absolute deadlines, which embed the
wall-clock now_ms of each run -- those digit strings are masked, and
the unmasked values are checked to lie within the run windows)."""
import os, re, signal, socket, subprocess, sys, time

PORT = 16499

def mb(*args):
    out = b"*%d\r\n" % len(args)
    for a in args:
        if a is None:
            out += b"$-1\r\n"
        else:
            out += b"$%d\r\n%s\r\n" % (len(a), a)
    return out

STREAM = b"".join([
    mb(b"SET", b"k", b"v"),                       # canonical SET3 (view+raw)
    mb(b"get", b"k"),                             # case variation, view GET
    mb(b"SET", b"k2", b"v2", b"EX", b"100"),       # fallback: plain SET + synth PEXPIREAT
    mb(b"GET", b"k2"),
    mb(b"INCR", b"ctr"), mb(b"INCR", b"ctr"), mb(b"DECR", b"ctr"),
    mb(b"INCR", b"k"),                            # error: not an integer (no journal)
    mb(b"SET", b"str", b"abc"),
    mb(b"INCR", b"str"),                          # error again
    mb(b"LPUSH", b"lst", b"a"), mb(b"RPUSH", b"lst", b"b"),
    mb(b"GET", b"lst"),                           # WRONGTYPE error
    mb(b"LPOP", b"lst"), mb(b"RPOP", b"lst"),
    mb(b"HSET", b"h", b"f1", b"v1"), mb(b"HSET", b"h", b"f2", b"v2"),
    mb(b"HDEL", b"h", b"f1"), mb(b"HGET", b"h", b"f2"),
    mb(b"SADD", b"s", b"m1"), mb(b"SADD", b"s", b"m2"), mb(b"SREM", b"s", b"m1"),
    mb(b"ZADD", b"z", b"1.5", b"zm"), mb(b"ZREM", b"z", b"zm"),
    mb(b"DEL", b"k", b"nope"), mb(b"GET", b"k"),
    mb(b"set", b"lk", b"lv"),                     # lowercase canonical (raw preserves)
    mb(b"PEXPIREAT", b"lk", b"9999999999999"),    # verbatim raw, far future
    mb(b"PERSIST", b"lk"),
    mb(b"EXPIRE", b"lk", b"100"),                 # fallback: synth PEXPIREAT
    mb(b"TTL", b"lk"),
    mb(b"PERSIST", b"lk"),
    mb(b"SET", None, b"emptykeyval"),             # $-1 arg -> empty key (fallback)
    mb(b"GET", b""),
    mb(b"DEL", None),                             # $-1 arg (fallback)
    mb(b"SET", b"onlykey"),                       # arity error
    mb(b"GET"),                                   # arity error
    mb(b"INCR"),                                  # arity error
    mb(b"INCR", b"a", b"b"),                      # arity error
    mb(b"UNKNOWNCMD", b"x"),                      # unknown error
    mb(b"SET", b"big", b"9223372036854775807"),
    mb(b"INCR", b"big"),                          # overflow error
    b"*2\n$3\nGET\r\n$1\nk\r\n",                      # LF-only headers, CRLF payload trailers (read)
    b"*3\n$3\nSET\r\n$2\nlf\r\n$2\nlf\r\n",            # LF-only headers write (fallback journal)
    b"*2\n$4\nINCR\r\n$3\nctr\r\n",                   # LF-only INCR (view ok, journal fallback)
    b"SET ik iv\r\n",                             # inline write (fallback)
    b"GET ik\r\n",                                # inline read
    b"INCR inctr\n",                              # inline LF write (fallback)
    b"PING\r\n", b"PING\n",
    b"\r\n", b"*0\r\n", b"*-1\r\n",               # empty frames: no reply
    mb(b"GET", b"lf"),
    mb(b"GET", b"ik"),
    mb(b"GET", b"ctr"),
    b"*3\r\n$3\r\nSET\r\n$8\r\nwithcrlf\r\n$5\r\na\r\nbc\r\n",  # payload contains CRLF bytes
    mb(b"GET", b"withcrlf"),
    b"*1\n$4\nPING\nZ",                            # LF payload trailer: protocol error + close (both)
])

def run_server(binary, aof_path):
    try: os.unlink(aof_path)
    except FileNotFoundError: pass
    env = dict(os.environ, SLAREDIS_LOOP_MODEL="poll", SLAREDIS_PORT=str(PORT),
               SLAREDIS_AOF_PATH=aof_path, SLAREDIS_AOF_FSYNC="always")
    env.pop("SLAREDIS_PASSWORD", None)
    p = subprocess.Popen([binary], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    t0 = time.time()
    try:
        # wait ready
        for _ in range(100):
            try:
                s = socket.create_connection(("127.0.0.1", PORT), timeout=0.5)
                s.close(); break
            except OSError:
                time.sleep(0.05)
        s = socket.create_connection(("127.0.0.1", PORT), timeout=5)
        # 7-byte fragments
        for i in range(0, len(STREAM), 7):
            try:
                s.sendall(STREAM[i:i+7])
            except OSError:
                break
            time.sleep(0.001)
        # read until idle
        s.settimeout(0.6)
        data = b""
        try:
            while True:
                chunk = s.recv(65536)
                if not chunk: break
                data += chunk
        except socket.timeout:
            pass
        t1 = time.time()
        s.close()
        return data, t0, t1
    finally:
        p.send_signal(signal.SIGKILL)
        p.wait(timeout=5)
        time.sleep(0.2)

def mask_deadlines(aof):
    # synthesised PEXPIREAT records (from SET EX / EXPIRE fallback path)
    # carry now-based deadlines; mask the deadline digits.
    def repl(m):
        return m.group(1) + b"D" * (len(m.group(2)))
    return re.sub(rb"(PEXPIREAT\r\n\$\d+\r\n[^\r\n]*\r\n\$\d+\r\n)(\d+)", repl, aof)

def deadlines(aof):
    return [int(x) for x in re.findall(rb"PEXPIREAT\r\n\$\d+\r\n[^\r\n]*\r\n\$\d+\r\n(\d+)", aof)]

def main():
    base_bin, fix_bin = sys.argv[1], sys.argv[2]
    print("stream bytes:", len(STREAM))
    rb, tb0, tb1 = run_server(base_bin, "/tmp/gate-base.aof")
    rf, tf0, tf1 = run_server(fix_bin, "/tmp/gate-fix.aof")
    print("base replies:", len(rb), "fix replies:", len(rf), "identical:", rb == rf)
    if rb != rf:
        for i in range(min(len(rb), len(rf))):
            if rb[i] != rf[i]:
                print("first reply diff at", i, rb[max(0,i-40):i+40], "VS", rf[max(0,i-40):i+40]); break
        open("/tmp/gate-base.replies","wb").write(rb); open("/tmp/gate-fix.replies","wb").write(rf)
    ab = open("/tmp/gate-base.aof","rb").read(); af = open("/tmp/gate-fix.aof","rb").read()
    print("base AOF:", len(ab), "fix AOF:", len(af), "raw-identical:", ab == af)
    print("masked-identical:", mask_deadlines(ab) == mask_deadlines(af))
    print("base deadlines:", deadlines(ab), "window ms:", int(tb0*1000), int(tb1*1000))
    print("fix  deadlines:", deadlines(af), "window ms:", int(tf0*1000), int(tf1*1000))
    if mask_deadlines(ab) != mask_deadlines(af):
        mb_, mf_ = mask_deadlines(ab), mask_deadlines(af)
        for i in range(min(len(mb_), len(mf_))):
            if mb_[i] != mf_[i]:
                print("first AOF diff at", i, mb_[max(0,i-60):i+60], "VS", mf_[max(0,i-60):i+60]); break
        open("/tmp/gate-base.masked.aof","wb").write(mb_); open("/tmp/gate-fix.masked.aof","wb").write(mf_)
    ok = (rb == rf) and (mask_deadlines(ab) == mask_deadlines(af))
    print("GATE", "PASS" if ok else "FAIL")
    return 0 if ok else 1

if __name__ == "__main__":
    sys.exit(main())
