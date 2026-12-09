#!/usr/bin/env python3
"""R3 soak gate: RSS must stay bounded under sustained simple traffic.

Usage: python3 tests/rss_soak.py [port] [n_pings]
Expects a running slaredis on the port (poll model recommended).
Drives N pipelined PINGs (batches of 100 on one connection), then
asserts RSS growth < 20 MB. Pre-fix toolchains leaked ~0.9 KB/command
(tuple-shell releases compiled to no-ops); see audit R3.
"""
import socket, sys, time

PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 16399
N = int(sys.argv[2]) if len(sys.argv) > 2 else 200000
PID = int(sys.argv[3]) if len(sys.argv) > 3 else None


def rss_kb(pid):
    with open(f"/proc/{pid}/status") as f:
        for line in f:
            if line.startswith("VmRSS:"):
                return int(line.split()[1])
    return None


def find_pid(port):
    out = None
    import subprocess
    r = subprocess.run(["ss", "-ltnp"], capture_output=True, text=True)
    for line in r.stdout.splitlines():
        if f":{port}" in line and "pid=" in line:
            out = int(line.split("pid=")[1].split(",")[0])
    return out


pid = PID or find_pid(PORT)
if pid is None:
    print(f"could not find slaredis pid on port {PORT} (pass pid as argv[3])")
    sys.exit(2)

s = socket.create_connection(("127.0.0.1", PORT))
s.settimeout(30)
time.sleep(0.5)
r0 = rss_kb(pid)
sent = 0
buf = b""
while sent < N:
    batch = min(100, N - sent)
    s.sendall(b"PING\r\n" * batch)
    sent += batch
    need = batch
    while need > 0:
        d = s.recv(65536)
        if not d:
            raise RuntimeError("eof")
        buf += d
        while b"\r\n" in buf and need > 0:
            _, buf = buf.split(b"\r\n", 1)
            need -= 1
s.close()
time.sleep(0.5)
r1 = rss_kb(pid)
growth_mb = (r1 - r0) / 1024.0
print(f"soak: {N} PINGs, RSS {r0} -> {r1} kB (growth {growth_mb:.1f} MB, {growth_mb*1024*1024/N:.1f} B/cmd)")
if growth_mb > 20:
    print("FAIL: unbounded RSS growth (audit R3 regression)")
    sys.exit(1)
print("PASS: RSS bounded")
