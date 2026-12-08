#!/usr/bin/env python3
"""Interleaved bench: base(A) vs fix(B) vs Redis 7.0.15, same window.
Scenarios: SET/GET/INCR x P=1,16 x {AOF off, AOF everysec} for sla;
Redis once per (cmd,P) per round (appendonly off, per run_bench.sh).
1 warmup + 3 measured rounds, target order rotated per round.
Empty dataset per invocation (redis FLUSHALL; sla restart).
Records raw rounds + peak RSS (VmHWM) per invocation."""
import json, os, re, signal, socket, subprocess, sys, time

OUT = "/content/slaredis-fix/results/bench"
RAW = os.path.join(OUT, "raw")
os.makedirs(RAW, exist_ok=True)
REDIS_BIN = "/content/tools/redis-7.0.15/src/redis-server"
BENCH_BIN = "/content/tools/redis-7.0.15/src/redis-benchmark"
BASE_BIN = "/content/slaredis-fix/slaredis-base/src/main"
FIX_BIN = "/content/slaredis-fix/slaredis-work/src/main"
RPORT, SPORT, FPORT = 16579, 16580, 16581
CMDS = ["set", "get", "incr"]
if os.environ.get("BENCH_P16_ONLY"):
    PIPES = [16]
    ROUNDS = [11, 12, 13]
else:
    PIPES = [1, 16]
    ROUNDS = [0, 1, 2, 3]  # 0 = warmup discarded

def wait_ping(port, timeout=10):
    t0 = time.time()
    while time.time() - t0 < timeout:
        try:
            s = socket.create_connection(("127.0.0.1", port), timeout=1)
            s.sendall(b"PING\r\n"); s.recv(64); s.close(); return True
        except OSError:
            time.sleep(0.1)
    return False

def flushall(port):
    s = socket.create_connection(("127.0.0.1", port), timeout=5)
    s.sendall(b"*1\r\n$8\r\nFLUSHALL\r\n"); s.recv(64); s.close()

def vmhwm_kb(pid):
    try:
        for line in open(f"/proc/{pid}/status"):
            if line.startswith("VmHWM:"):
                return int(line.split()[1])
    except OSError:
        pass
    return None

def parse_bench(text):
    m = re.search(r"[Tt]hroughput summary:\s*([\d.]+)\s*requests per second", text)
    rps = float(m.group(1)) if m else None
    p50 = p99 = None
    mm = re.search(r"latency summary \(msec\):\s*\n\s*avg\s+min\s+p50\s+p95\s+p99\s+max\s*\n\s*([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)", text)
    if mm:
        p50 = float(mm.group(3)); p99 = float(mm.group(5))
    return rps, p50, p99

def run_bench(port, cmd, pipe, tag):
    path = os.path.join(RAW, tag + ".txt")
    argv = [BENCH_BIN, "-h", "127.0.0.1", "-p", str(port), "-c", "50",
            "-n", "100000", "-d", "3", "-P", str(pipe), "-t", cmd]
    try:
        r = subprocess.run(argv, capture_output=True, text=True, timeout=600)
        text = r.stdout + r.stderr
    except subprocess.TimeoutExpired:
        text = "TIMEOUT\n"
    open(path, "w").write(text)
    return parse_bench(text)

def sla_once(binary, port, aof_on, cmd, pipe, tag):
    env = dict(os.environ, SLAREDIS_LOOP_MODEL="poll", SLAREDIS_PORT=str(port))
    aof_path = "/tmp/bench-sla.aof"
    if aof_on:
        try: os.unlink(aof_path)
        except FileNotFoundError: pass
        env["SLAREDIS_AOF_PATH"] = aof_path
        env["SLAREDIS_AOF_FSYNC"] = "everysec"
    else:
        env.pop("SLAREDIS_AOF_PATH", None)
    p = subprocess.Popen([binary], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        if not wait_ping(port):
            return None, None, None, None
        rps, p50, p99 = run_bench(port, cmd, pipe, tag)
        rss = vmhwm_kb(p.pid)
        return rps, p50, p99, rss
    finally:
        p.send_signal(signal.SIGTERM)
        try: p.wait(timeout=5)
        except subprocess.TimeoutExpired: p.kill(); p.wait()

def main():
    results = []
    redis = subprocess.Popen([REDIS_BIN, "--port", str(RPORT), "--save", "",
                              "--appendonly", "no", "--protected-mode", "no",
                              "--daemonize", "no", "--dir", "/tmp",
                              "--logfile", os.path.join(OUT, "redis.log")],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        assert wait_ping(RPORT), "redis did not start"
        for cmd in CMDS:
            for pipe in PIPES:
                variants = [("redis", None), ("base", False), ("fix", False),
                            ("base_aof", True), ("fix_aof", True)]
                for rnd in ROUNDS:
                    order = variants[rnd % len(variants):] + variants[:rnd % len(variants)]
                    for name, aof_on in order:
                        if name == "redis":
                            flushall(RPORT)
                            rps, p50, p99 = run_bench(RPORT, cmd, pipe, f"redis-{cmd}-p{pipe}-r{rnd}")
                            rss = vmhwm_kb(redis.pid)
                        elif name.startswith("base"):
                            rps, p50, p99, rss = sla_once(BASE_BIN, SPORT, aof_on, cmd, pipe, f"{name}-{cmd}-p{pipe}-r{rnd}")
                        else:
                            rps, p50, p99, rss = sla_once(FIX_BIN, FPORT, aof_on, cmd, pipe, f"{name}-{cmd}-p{pipe}-r{rnd}")
                        rec = {"cmd": cmd, "pipe": pipe, "round": rnd, "target": name,
                               "rps": rps, "p50": p50, "p99": p99, "rss_kb": rss}
                        results.append(rec)
                        print(f"{name:9s} {cmd:5s} P={pipe:<2d} r{rnd} rps={rps} p50={p50} p99={p99} rss_kb={rss}", flush=True)
                        json.dump(results, open(os.path.join(OUT, "results.json"), "w"), indent=1)
    finally:
        redis.send_signal(signal.SIGTERM)
        try: redis.wait(timeout=5)
        except subprocess.TimeoutExpired: redis.kill()
    print("BENCH_DONE")

if __name__ == "__main__":
    main()
