# 审查包：短键槽两次实验，不随产品启用

**不要合并为默认。** 此目录仅是可检查、可逐阶段撤销的源码补丁和真实结果。现有生产 `src/` 与原始基线未因这两个实验改变。两者均遵守原 AUTH、队列、持久化和存储锁路径，仅试图加速已存在的短键查找。报告快不代表 80% 验收通过。

1. [有界单槽](01-bounded-hint.patch)：保留一个数值槽，不保留指针；完整比较、当前 TTL、槽失效与完整回退。它在 100 万条的单热键 poll GET 中比旧 ASM 快 29.98%，但新 ASM 对自身 LLVM 只有 72.57%，轮换 64 键的真实执行又多花约 55 ns/条。[完整数据与不采纳决定](../../docs/bench/short-key-slot-trial.md)。
2. [连续失配后短暂跳过试探](02-miss-backoff.patch)：命中仍得全字节相等；末字节仅用于拒绝，不用于接受。连续两次不匹配则跳过七次，低局部性尽量沿原有哈希＋索引，结构失效时清掉槽和退避状态。依然没有全面解决问题。在新的[执行对照](backoff-locality.csv)中，单键节省 38.36 ns/条、每键连用八次节省 37.21；轮换二键多花 22.39、轮换 64 键多花 19.42，三十二字节同尾键仍多花 34.03。每格用同窗未改 G3 对照，不用前一实验的数字相除。

退避版本[96 个正式 10 万条服务臂](backoff-service.csv)，各自同源 LLVM；百分比按配对取中位，p99 为每臂各自的中位：

| 模型、命令 | 新 ASM / 新 LLVM；≥80% 轮数 | p99 旧 ASM → 新 ASM / 新 LLVM，ms |
|---|---:|---:|
| 默认 SET | 67.25%，0/4 | 3.915 → 5.219 / 2.507 |
| 默认 GET | 61.03%，1/4 | 5.203 → 4.555 / 2.467 |
| 默认 INCR | 68.46%，1/4 | 3.415 → 4.679 / 2.327 |
| poll SET | 43.29%，0/4 | 1.827 → 1.719 / 0.743 |
| poll GET | 61.23%，1/4 | 1.891 → 1.023 / 0.575 |
| poll INCR | 39.10%，0/4 | 2.619 → 2.075 / 0.675 |

[产物身份、计数与正常回归](backoff-inputs.json)：4,096 次重复短键省掉相同数目的原哈希和索引；两键／32键轮换、连续同一长键保留原调用；160→48 行真实压缩后首次重新查找。最终两个后端、两个模型的正常 TTL、重用、类型切换、并发及 AOF 冷重启检查均通过。未验证任何其他平台，未把短窗当长期保证。

## 在自有隔离工作树审查

[起点](https://github.com/layola13/slaredis/commit/7e63f7d40c142ad6119fbc6bb8b91f175e1a628f)；使用本目录的**绝对路径**，在新 worktree 里按顺序执行 `git apply --check`、`git apply`，不动 main、不合并：
```sh
git worktree add --detach "$WORK/review" 7e63f7d40c142ad6119fbc6bb8b91f175e1a628f
git -C "$WORK/review" apply --check "$E/01-bounded-hint.patch"
git -C "$WORK/review" apply "$E/01-bounded-hint.patch"
# 停在这里即单槽版本；继续下两行才是退避版本。
git -C "$WORK/review" apply --check "$E/02-miss-backoff.patch"
git -C "$WORK/review" apply "$E/02-miss-backoff.patch"
```
已实际从起点用独立 git index 逐补丁重建：阶段一树 `478c45ae8f9952aa99a5a61dbdfa56b1f25f4ab6`；阶段二树 `afa8d9d1a96e19585f3b9f7f6eb4418004c6b80a`。本地代码快照分别为 `8a9a5f0bba496cb3f7781f66ffacaed8deb2ee7a`、`6857f38bb4b6522b24ccd18216f575c676866500`；公开入口是这里的两个补丁。生成两条后端的同一份 SA，再按正式命令编译；补丁带的 `scripts/verify_short_key_slot.py --asm ... --llvm ... --work-dir ...` 在新目录运行。不要用替换后的离线诊断程序开服务。
