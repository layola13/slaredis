# A/B bench 20261208-121809

Host: Linux 85e539cd135b 6.6.159+ #1 SMP Thu Oct 22 03:07:54 UTC 2026 x86_64 x86_64 x86_64 GNU/Linux
Redis: Redis server v=7.0.15 sha=00000000:0 malloc=jemalloc-5.2.1 bits=64 build=190a9bd49a043112
A: /content/slaredis-fix/slaredis-base/src/main
B: /content/slaredis-fix/slaredis-laneB/src/main
Loop model: poll
Load: -c 50 -n 100000 -d 3 (lpush -n 10000), empty dataset per invocation, medians of 3 after 1 warmup;
per round the order is redis, A, B, A+AOF, B+AOF.

| scenario | redis ops/s | A ops/s | B ops/s | B/A | A/redis | B/redis | redis p99 | A p99 | B p99 | A+AOF ops/s | B+AOF ops/s | B/A (AOF) | A+AOF p99 | B+AOF p99 | T50 A | T50 B | T50 A+AOF | T50 B+AOF |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| set P=1 | 84674.01 | 72780.20 | 93808.63 | 1.289 | 0.860 | 1.108 | p99 | p99 | p99 | 78064.01 | 94696.97 | 1.213 | p99 | p99 | FAIL | FAIL | FAIL | FAIL |
| get P=1 | 97181.73 | 96899.23 | 99108.03 | 1.023 | 0.997 | 1.020 | p99 | p99 | p99 | 103305.79 | 97181.73 | 0.941 | p99 | p99 | FAIL | FAIL | FAIL | FAIL |
| incr P=1 | 91911.76 | 96618.36 | 104166.67 | 1.078 | 1.051 | 1.133 | p99 | p99 | p99 | 87412.59 | 95877.28 | 1.097 | p99 | p99 | FAIL | FAIL | FAIL | FAIL |
| hset P=1 | 92250.92 | 91324.20 | 93632.96 | 1.025 | 0.990 | 1.015 | p99 | p99 | p99 | 78554.59 | 78247.26 | 0.996 | p99 | p99 | FAIL | FAIL | FAIL | FAIL |
| lpush P=1 | 95238.10 | 89285.71 | 92592.59 | 1.037 | 0.937 | 0.972 | p99 | p99 | p99 | 75757.58 | 89285.71 | 1.179 | p99 | p99 | FAIL | FAIL | FAIL | FAIL |
| sadd P=1 | 96993.21 | 98328.42 | 100806.45 | 1.025 | 1.014 | 1.039 | p99 | p99 | p99 | 85324.23 | 85763.29 | 1.005 | p99 | p99 | FAIL | FAIL | FAIL | FAIL |
| zadd P=1 | 91407.68 | 94073.38 | 87489.06 | 0.930 | 1.029 | 0.957 | p99 | p99 | p99 | 74460.16 | 74294.21 | 0.998 | p99 | p99 | FAIL | FAIL | FAIL | FAIL |
| set P=16 | 1000000.00 | 483091.78 | 628930.81 | 1.302 | 0.483 | 0.629 | p99 | p99 | p99 | 316455.69 | 452488.69 | 1.430 | p99 | p99 | FAIL | FAIL | FAIL | FAIL |
| get P=16 | 1149425.38 | 537634.38 | 813008.12 | 1.512 | 0.468 | 0.707 | p99 | p99 | p99 | 480769.22 | 909090.94 | 1.891 | p99 | p99 | FAIL | FAIL | FAIL | FAIL |
| incr P=16 | 1111111.12 | 438596.50 | 662251.69 | 1.510 | 0.395 | 0.596 | p99 | p99 | p99 | 321543.41 | 497512.44 | 1.547 | p99 | p99 | FAIL | FAIL | FAIL | FAIL |
