#!/bin/sh
# run_bench_ab.sh -- same-window, interleaved A/B of two slaredis
# binaries against native Redis (Hark D2). Method is run_bench.sh's,
# unchanged: redis-benchmark -c 50 -n 100000 -d 3 (lpush -n 10000),
# empty dataset per invocation (Redis FLUSHALL, slaredis restarted,
# AOF file recreated), 1 warmup + 3 measured rounds, medians, gate
# T50 (ops ratio >= 0.5 and p99 ratio <= 2). The only differences:
#   * five targets per round instead of three -- redis, A plain,
#     B plain, A+AOF, B+AOF -- run back to back inside every round,
#     so A and B share the window round by round;
#   * SLAREDIS_LOOP_MODEL=poll is set explicitly (main.sla defaults
#     to goroutine; the brief asks for the poll model).
#
# Usage (repo root): A_BIN=path/to/base B_BIN=path/to/fix \
#        sh scripts/bench/run_bench_ab.sh
set -eu
cd "$(dirname "$0")/../.."
ROOT=$(pwd)
A_BIN=${A_BIN:?set A_BIN}
B_BIN=${B_BIN:?set B_BIN}
TS=$(date +%Y%m%d-%H%M%S)
OUT=${OUT:-"$ROOT/scripts/bench/results/ab-$TS"}
mkdir -p "$OUT/raw"
echo "target,test,pipe,round,rss_kb" > "$OUT/rss.csv"
export SLAREDIS_LOOP_MODEL=poll

RPORT=16379
N=100000
CLIENTS=50
PIDS=""

wait_port() {
    I=0
    while [ $I -lt 50 ]; do
        if python3 -c "
import socket, sys
try:
    s = socket.create_connection(('127.0.0.1', $1), timeout=1)
    s.sendall(b'PING\r\n'); s.recv(16); s.close()
except Exception:
    sys.exit(1)
" 2>/dev/null; then return 0; fi
        I=$((I + 1)); sleep 0.2
    done
    echo "server on port $1 never became ready" >&2; return 1
}

# target table: name port bin aof?
port_of() { case "$1" in aplain) echo 16380;; bplain) echo 16382;; aaof) echo 16381;; baof) echo 16383;; esac; }
bin_of()  { case "$1" in aplain|aaof) echo "$A_BIN";; bplain|baof) echo "$B_BIN";; esac; }
aof_of()  { case "$1" in aaof|baof) echo "/tmp/slaredis-ab-$1.aof";; *) echo "";; esac; }

PID_FILE_DIR=/tmp/slaredis-ab-pids
mkdir -p $PID_FILE_DIR

stop_t() {
    F=$PID_FILE_DIR/$1
    if [ -f "$F" ]; then
        P=$(cat "$F"); kill "$P" 2>/dev/null || true
        while kill -0 "$P" 2>/dev/null; do sleep 0.05; done
        rm -f "$F"
    fi
}

start_t() {
    stop_t "$1"
    PORT=$(port_of "$1"); BIN=$(bin_of "$1"); AOF=$(aof_of "$1")
    if [ -n "$AOF" ]; then
        rm -f "$AOF"
        SLAREDIS_PORT=$PORT SLAREDIS_AOF_PATH="$AOF" SLAREDIS_AOF_FSYNC=everysec "$BIN" >/dev/null 2>&1 &
    else
        SLAREDIS_PORT=$PORT "$BIN" >/dev/null 2>&1 &
    fi
    echo $! > $PID_FILE_DIR/$1
    wait_port "$PORT"
}

cleanup() {
    for t in aplain bplain aaof baof; do stop_t $t; done
    redis-cli -p $RPORT shutdown nosave >/dev/null 2>&1 || true
}
trap cleanup EXIT INT TERM

redis-server --port $RPORT --save '' --appendonly no --protected-mode no \
    --daemonize yes --dir /tmp --logfile "$OUT/redis-server.log"
sleep 0.5

bench() {
    # $1=name $2=port $3=test $4=pipeline $5=round
    n=$N; [ "$3" = "lpush" ] && n=10000
    timeout 600 redis-benchmark -h 127.0.0.1 -p "$2" -c $CLIENTS -n $n -d 3 \
        -P "$4" -t "$3" > "$OUT/raw/$1-$3-p$4-r$5.txt" 2>&1 \
        || echo "BENCH_ERROR rc=$?" >> "$OUT/raw/$1-$3-p$4-r$5.txt"
}

parse_raw() {
    # Lane D fix: redis-benchmark 7.0.15 prints percentile rows as
    # "50.000% <= 0.311 milliseconds (cumulative count N)", so the
    # inherited run_bench.sh awk ($1 numeric -> $3/$5) read the 0.000%
    # row's minimum and a non-numeric token. Parse the latency
    # summary line instead: "avg min p50 p95 p99 max".
    awk '
        /throughput summary:/ { rps = $3 }
        /latency summary \(msec\):/ { lat = 1; next }
        lat && NF == 6 && $1 ~ /^[0-9]/ { p50 = $3; p99 = $5; lat = 0 }
        END { print rps, p50, p99 }
    ' "$1"
}
rss_of() {
    awk '/^VmHWM:/ { print $2; exit }' "/proc/$1/status" 2>/dev/null || echo ""
}
med() { printf '%s\n' "$@" | sort -n | sed -n '2p'; }
ratio() { awk -v a="$1" -v b="$2" 'BEGIN { if (b == 0) print "n/a"; else printf "%.3f", a / b }'; }
verdict() { awk -v s="$1" -v r="$2" -v sp="$3" -v rp="$4" 'BEGIN { if (r > 0 && s / r >= 0.5 && sp <= 2 * rp) print "PASS"; else print "FAIL" }'; }

S="$OUT/summary.md"
{
  echo "# A/B bench $TS"; echo
  echo "Host: $(uname -a)"; echo "Redis: $(redis-server --version)"
  echo "A: $A_BIN"; echo "B: $B_BIN"; echo "Loop model: poll"
  echo "Load: -c $CLIENTS -n $N -d 3 (lpush -n 10000), empty dataset per invocation, medians of 3 after 1 warmup;"
  echo "per round the order is redis, A, B, A+AOF, B+AOF."; echo
  echo "| scenario | redis ops/s | A ops/s | B ops/s | B/A | A/redis | B/redis | redis p99 | A p99 | B p99 | A+AOF ops/s | B+AOF ops/s | B/A (AOF) | A+AOF p99 | B+AOF p99 | T50 A | T50 B | T50 A+AOF | T50 B+AOF |"
  echo "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |"
} > "$S"

run() {
    PIPE=$1; T=$2
    for k in redis aplain bplain aaof baof; do eval "R_$k=''; P_$k=''"; done
    for R in 0 1 2 3; do
        redis-cli -p $RPORT flushall >/dev/null; bench redis $RPORT "$T" "$PIPE" $R
        RPID=$(redis-cli -p $RPORT info server 2>/dev/null | tr -d '\r' | awk -F: '/^process_id:/ { print $2 }')
        echo "redis,$T,$PIPE,$R,$(rss_of $RPID)" >> "$OUT/rss.csv"
        for t in aplain bplain aaof baof; do
            start_t $t; bench $t $(port_of $t) "$T" "$PIPE" $R
            echo "$t,$T,$PIPE,$R,$(rss_of $(cat $PID_FILE_DIR/$t))" >> "$OUT/rss.csv"
            stop_t $t
        done
        if [ $R -gt 0 ]; then
            for k in redis aplain bplain aaof baof; do
                V=$(parse_raw "$OUT/raw/$k-$T-p$PIPE-r$R.txt")
                eval "R_$k=\"\$R_$k ${V%% *}\"; P_$k=\"\$P_$k ${V##* }\""
            done
        fi
    done
    for k in redis aplain bplain aaof baof; do
        eval "m_$k=\$(med \$R_$k); q_$k=\$(med \$P_$k)"
    done
    echo "| $T P=$PIPE | $m_redis | $m_aplain | $m_bplain | $(ratio $m_bplain $m_aplain) | $(ratio $m_aplain $m_redis) | $(ratio $m_bplain $m_redis) | $q_redis | $q_aplain | $q_bplain | $m_aaof | $m_baof | $(ratio $m_baof $m_aaof) | $q_aaof | $q_baof | $(verdict $m_aplain $m_redis $q_aplain $q_redis) | $(verdict $m_bplain $m_redis $q_bplain $q_redis) | $(verdict $m_aaof $m_redis $q_aaof $q_redis) | $(verdict $m_baof $m_redis $q_baof $q_redis) |" >> "$S"
    echo "done: $T P=$PIPE" >&2
}

for T in ${TESTS1:-set get incr hset lpush sadd zadd}; do run 1 $T; done
for T in ${TESTS16:-set get incr}; do run 16 $T; done
echo "BENCH_DONE $OUT"
cat "$S"
