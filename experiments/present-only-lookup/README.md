# 审查包：查找只返回活条目，不缓存键，也不作为默认发布

**决定：**保留[单文件源码补丁](candidate.patch)供审查，不修改默认运行方式。真实命中时，带密钥的哈希和逐字节比较都没少，倒是省掉了现有条目不需要的空槽查询。这个机制确实工作，在多个键分布的产品函数上也有收益；服务对比并未稳定达到 80%。

### 机制和语义

从[合并基线](https://github.com/layola13/slaredis/commit/7e63f7d40c142ad6119fbc6bb8b91f175e1a628f)独立开始，不含前一包的键提示或退避，也不新增 Store 字段。普通 GET、SET、INCR 的视图调用者不使用索引桶位置；GET 不插入，SET/INCR 只有不存在时需要最小可复用条目。取代热路径上两层多返回值调用，只返回找到的活条目或缺失。按原有容量上界探测、仍跳过 tombstone、比较当前哈希与完整键、检查 TTL，过期仍执行原退役逻辑。未找到且要插入时，在同一 Store 序列化窗口和原记录插入之前读取同一个最小可复用槽。旧内部二元组助手保留。没有改 AUTH、锁、AOF 错误处理，亦没有把算法交给 LLVM。

- [独立带计数的正常函数副本](check_real_calls.py)：持续一个或轮换 2/32 个键、33B 长键、短键 INCR，各 4,096 次的**真实哈希与键比较均保持 4,096**。两步函数里的显式空槽堆查询由 4,096 → 0。普通 GET 缺失也不读堆；第一次创建 SET 或 INCR 仍各读一次，重用了确切的旧槽。这个计数副本不参与计时。
- 160 行退役 112 行，真实底层数组压缩为 48 后，所有活值与缺失值均正确。未插桩 ELF 另外通过普通短长键、二进制键、类型替换、TTL、四客户端连续计数；两个模型/后端均通过两个进程的 AOF 冷启动。
- 更改取空槽的位置需单独验顺序：[正常重写复验](check_rewrite_order.py)。按指定顺序创建 24 键、删掉六个不相邻槽、插入 6 个新计数器并更新其他键。独立启动的旧/新 × ASM/LLVM × 两模型 8 个 AOF 重写文件**逐字节完全一样**，851 B，SHA-256 `d62e051f65b485043eb9048c69450fd77cc70a16433b038db6d274383c1009b2`；各再经新进程读取 24 个活值。这里只验证普通成功持久化，不等于所有文件系统异常结案。

### 真服务与真实产品函数

| 模式／命令 | 新 ASM / 自身 LLVM；≥80%轮数 | 新 ASM / 旧 ASM，中位 | p99 ms，旧 ASM → 新 ASM / 新 LLVM |
|---|---:|---:|---:|
| 默认 SET，10 万 | 94.45%；3/4 | 110.07% | 5.067 → 3.227 / 3.575 |
| 默认 GET，10 万 | 66.32%；0/4 | 91.27% | 3.951 → 3.399 / 1.651 |
| 默认 INCR，10 万 | 82.55%；3/4 | 107.34% | 4.399 → 3.311 / 2.819 |
| poll SET，10 万 | 41.84%；0/4 | 86.95% | 1.471 → 1.711 / 1.007 |
| poll GET，10 万 | 52.57%；0/4 | 104.33% | 1.087 → 1.099 / 0.475 |
| poll INCR，10 万 | 44.05%；0/4 | 101.59% | 2.291 → 1.403 / 0.715 |
| poll SET，独立 100 万 | **51.12%；0/4** | **104.57%** | **1.655 → 2.551 / 0.879** |

[112 臂同窗原始记录](service.csv)：每格 4 轮，各自源码、各自 LLVM，c50/P16。短窗的 poll SET 吞吐退化在百万窗没有同向复现，不能断言它总是变慢；但尾延迟恶化、远未过门槛。默认 GET 吞吐也不支持默认切换。

复用[同一个正常键形状夹具](../../scripts/bench/poll_key_locality.c)，在四份独立产品对象的预解析 GET 中每批全回包核对。新 ASM / 旧 ASM 每条 CPU 差中位（负值为好）：单键 −13.25、轮换 2 键 −17.91、轮换 64 键 −8.08、每键 8 次 −22.89、39B 长键 −30.49、32B 同尾键 −23.83 ns。单键 4 对中有一对反而慢 66.94ns，不隐去。见[96 臂逐组数据](locality.csv)和[产品、调用次数、重写 SHA 列表](inputs.json)。这不是服务 p99 或 80% 赢率。

### 复建与进一步工作

在基线的独立工作树执行 `git apply --check` 后应用补丁；用独立 git index 实际复原的树为 `13e16bdb00ae56054143198eac1e1e642fa7f56a`。本地代码快照 `d6f54ef398235c7bd06c907b54eac337df160bc7`。只用于隔离复查，不改 main。用[相同正式构建方式](https://github.com/layola13/sci/blob/d85cec05e2d2cf96c6c88cf7e929fdb4319c05fc/docs/asm-hosted-redis-nginx-handoff.zh-CN.md)从双方形成各自 SA，再用两条后端出独立 ELF。
第一个命令还需要系统 C 编译器可链接 ICU（`-licuuc -licudata`）。若使用工作盘的 SDK 而不是系统开发包，请先把其含有 `libicuuc.so` 与 `libicudata.so` 的目录加入 `LIBRARY_PATH`，运行时库加入 `LD_LIBRARY_PATH`。`$SCI` 是下文脚本所在的 SCI 源码目录，不是可执行文件；两个 `--out` 需为全新、仅属本次测试的目录。
```sh
python3 -B check_real_calls.py --old-asm-s "$OLD/asm.s" --new-asm-s "$NEW/asm.s" \
  --native-archive "$SA_STD_DIR/libsa_std.a" --module-archive "$SA_ASM_MODULES_ARCHIVE" \
  --out "$WORK/owned-call-counts"
python3 -B check_rewrite_order.py --old-asm "$OLD/asm" --old-llvm "$OLD/llvm" \
  --new-asm "$NEW/asm" --new-llvm "$NEW/llvm" --sci "$SCI" --out "$WORK/owned-journals"
```
与其继续试更多应用微改，先看[基于两个实际 ELF 的发射器试点建议](../../docs/bench/emitter-review-next-step.md)。
