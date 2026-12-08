# Hark D1/D2 check: AOF bytes produced by a deterministic write mix.
# Run against base and fix; the two AOF files must be identical.
import socket, sys, time
port = int(sys.argv[1])
s = socket.create_connection(("127.0.0.1", port))
def mb(*a):
    o = b"*%d\r\n" % len(a)
    for x in a:
        o += b"$%d\r\n%s\r\n" % (len(x), x)
    return o
frames = [
    mb(b"SET", b"k1", b"v1"), mb(b"set", b"K2", b"value-two"), mb(b"INCR", b"c"), mb(b"incr", b"c"),
    mb(b"DECR", b"c"), mb(b"GET", b"k1"), mb(b"SET", b"k1", b"v1b"),
    b"*3\n$3\r\nSET\r\n$2\nlf\r\n$1\nx\r\n",       # LF-only header lines (non-canonical)
    b"*3\r\n$3\r\nSET\r\n$2\r\nnb\r\n$-1\r\n",       # null bulk value (non-canonical)
    b"SET inl inline-v\r\n",                         # inline
    mb(b"INCR", b"k1"),                              # error: not int -> not journaled
    mb(b"GET", b"c", b"extra"),                      # arity error
    mb(b"DEL", b"K2"), mb(b"HSET", b"h", b"f", b"v"), mb(b"RPUSH", b"l", b"a", b"b"),
    mb(b"SADD", b"s", b"m"), mb(b"ZADD", b"z", b"1", b"m"), mb(b"PERSIST", b"k1"),
]
# deliver in odd-sized fragments to exercise partial reads
blob = b"".join(frames)
for i in range(0, len(blob), 7):
    s.sendall(blob[i:i+7]); time.sleep(0.002)
time.sleep(0.3)
s.settimeout(1.0)
got = b""
try:
    while True:
        d = s.recv(65536)
        if not d: break
        got += d
except Exception:
    pass
sys.stdout.write(repr(got) + "\n")
