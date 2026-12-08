# 求助请求：slaredis 提速已完成大部分，AOF-on 的 T50 仍过不了

日期：2026-12-08。机器：25024（`85e539cd135b`，x86_64，8 核，50 GiB）。
对象：slaredis `378e636`（poll 模型）。详细证据见同目录
`RESULT-SLAREDIS-FIX-A.md` ～ `RESULT-SLAREDIS-FIX-D.md`；补丁在 `patches/`。

## 一、已经完成了什么

1. **集成 Hark D1+D2 并在 x86 复现**：`git am` 0001–0003 干净应用、构建通过
   （E2 插件组合 `45733816`+`4f856a6a`，隔离 HOME，`--release-fast
   --no-incremental`，`SLAREDIS_LOOP_MODEL=poll`）。
   emitted 代码计数：`conn_exec_all` 的 `VEC_CLONE` 11→2，`vcmd_get/set/incr_by`
   全为 0；禁止的 `let vib = conns[i].inbuf` 形状已核对不存在。
2. **Lane A 补全 AOF 原始字节**：Hark 版只对 view 路径写（SET-3/INCR/DECR）落
   raw span；我补了 `journal_is_verbatim`（16 个 verbatim 写，SET 仅恰 3 参数，
   排除 EXPIRE 与带选项 SET）+ 物化路径的 raw 落盘。回退规则不变：
   >3 参数 SET、EXPIRE、inline、LF-only 头、`$-1` 走原重序列化路径。
3. **Lane C 单尾收口**：`cmd_get` 3→0、`incr_by` 4→0、`cmd_incr/decr` 1→0
   （Hark G2 表的"分支赋值 + 单尾 return"形状，x86 复现）。
4. **正确性全绿**：M0 137/137、listpack 49/49、AUTH 3/3+13/13、AOF 套件全过
   （与基线 ok 名集 209 行逐行相同）；两套 7 字节分片混合流字节闸门通过——
   回复逐字节一致，AOF 逐字节一致（429 B 用例）/ 掩码合成时间戳后一致
   （1019 B 用例，合成 PEXPIREAT 只能掩码比，因为它内嵌各跑的 wall-clock）。
5. **P=16 关闭 AOF 的 T50 已翻正**（同窗交错实测，redis-benchmark
   `-c 50 -n 100000 -d 3`）：SET A 0.471×Redis → B 0.610×（p99×1.86，PASS）；
   GET 0.446→0.748（×1.55，PASS）；INCR 0.429→0.616（×1.74，PASS）；
   GET+AOF 也翻正（A 0.412→B 0.686，PASS）。B/A 吞吐 1.30–1.68×，峰值 RSS
   约降三成。P=1 七场景前后全 PASS（B/A 0.93–1.11，噪声带内，未冒充收益）。

## 二、无法完成什么（需要帮助/决策）

### 1. SET/INCR 开 AOF（everysec）时 T50 仍不过——本方案范围内修不了

实测（集成版 B）：SET+AOF 0.455×Redis、p99 8.839 ms（×7.47）FAIL；
INCR+AOF 0.474×、p99 8.167 ms（×6.86）FAIL。基线 A 同样是 ~9–10 ms 的 p99。
吞吐 B/A 已有 1.49×/1.56×，但 p99 被约 9 ms 的台阶主导：everysec 的 fsync
在单线程 poll 循环里同步执行（`aof_tick`/`aof_flush_pending` 路径），
克隆消除和 raw 落盘都不改变 fsync 本身的停顿。Hark 的 ARM 盒上 AOF-on
三项全翻正，x86 上复现不了这条——不是代码没合入（字节闸门证明 raw 路径
已生效），是停顿的构成不同。

需要的帮助（任一即可推动）：
- 定策略：是否允许改 fsync 策略（如 group-commit/异步落盘、或
  everysec 下的 p99 统计口径豁免 fsync 等待段）；
- 或给 profiling 手段：此前记录过本机型 ptrace 受限（见
  `docs/IMPROVE_DELIVERY.md`），若协调员侧能做 syscall 级归因（fsync 耗时
  分布、与 poll budget 的关系），能把 9 ms 台阶定性到具体调用；
- 或确认门禁口径：T50 的 p99 腿在 AOF-on 场景是否应与 Redis 开 AOF 对比
  （当前 Redis 对照是 appendonly off，按仓库 run_bench.sh 约定）。

### 2. 语言层缺口不在本任务内，无法在本线解决

插件头 `0e84aeff` 下检查器拒绝字段移出写法（`BorrowUseAfterInvalidation`、
字段位 `VEC_SET_LEN`），slaredis 只能用 E2 旧插件组合构建；根治需要的
`take`/`replace` 原语是编译器线（CB 队列）。在它落地前，goroutine 模型、
master 插件构建都无法覆盖验证，我们按约束没有碰、也没有要求改检查器。

### 3. 还有两处克隆没清，未敢擅自改造

`cmd_set`/`cmd_set_owned` 各 8 处、`exec_command_move` 6 处 `VEC_CLONE`
仍在（多参 SET、回放与 goroutine 路径才走）。它们是多出口+值元组返回的
形状，强行单尾化风险大于收益；poll 热路径已被 `vcmd_set` 绕开。是否投入
收口，请协调员定优先级。

### 4. 两个文档/脚本层面的待确认项

- sala 仓库实际 head 是 `d860972`，简报表里写 `dbe8547`（其父提交）——
  只在 Step 0 记录，未将就改仓，请确认以哪个为准。
- 仓库自带 `run_bench.sh` 的 `parse_raw` 对 redis-benchmark 7.0.15 输出格式
  同样误读 p99（我们只在 Lane D 的 `run_bench_ab.sh` 里修了，见 D-01/D-02
  补丁）；历史 summary 的 p99 列建议按此重新审视。

## 三、现状一句话

D1+D2+单尾已在 x86 完整集成并验证，P=16 关 AOF 与 GET 开 AOF 已达 T50；
剩下的是 AOF everysec 的 fsync 停顿、语言原语、以及少量边角克隆——
前者需要策略决策或 profiling 协助，后两者需要编译器线或排期决策。
