# G3 相同普通输入：执行与存储这一段比解析更值得查

[固定速率真实服务](poll-fixed-wave.md)已表明，把读写批次减至四分之一，用户态差距仍在。本节不改发布服务器，把相同的 GET / INCR 输入送入 G3 两种编译物的真实函数。固定另外两段、只换执行／存储／应答段时，LLVM 在 GET、INCR 分别 32/32 个直接对照中更省线程 CPU；仅换命令分类的方向不稳定。

| 配对现象，ASM−LLVM 线程 CPU ns/条（中位，[范围]） | GET | INCR |
|---|---:|---:|
| 三段都 ASM 对三段都 LLVM | +204.20 [165.14, 223.00] | +249.85 [233.09, 323.47] |
| 所有替换顺序平均：解析 | +65.05 [57.61, 82.16] | +65.49 [54.00, 93.72] |
| 所有替换顺序平均：分类 | +3.32 [−18.11, 26.95] | +19.31 [7.56, 46.17] |
| 所有替换顺序平均：执行、存储及输出 | **+119.48 [104.79, 137.82]** | **+163.86 [154.61, 186.88]** |

两个链接布局、四轮，共八组；每组三阶段八种组合，按全部六种替换顺序取平均并检验三项之和等于同组端点差。跨组中位数不要求相加。[128 臂原始数](poll-execute-stage-cross.csv)每臂 320,000 条，共 40,960,000 次普通命令；P16 每批完整回包都通过独立期望核对。31 字节请求、11 字节回复和键值与固定速率服务测试一致。这里无 socket、无网络调度，不能将纳秒直接从服务数据里相减，也不是发布验收。

[输入与校验](poll-execute-stage-inputs.json)：同一个 G3 汇编和原始四个 LLVM 对象，分别加命名空间，逐个验证机器指令不变、代码重定位未发生非预期变化。计时前的 32 种布局/命令/组合先校验参数字节范围、状态、消费量、分类；Store 与输出向量由执行侧创建并处置。部分组合只用来做离线归因，**不是服务器、ASM 发布成绩或调用 LLVM 的生产回退**。另一次服务内用户时钟采样在 LLVM 每臂样本不足，未采用其函数排名。

下一步是量出两条命令共有的短键哈希和成功查找具体贡献多少，不因两者都调用某函数就把整段差值算在它头上。

## 重跑

`SCI` 为[准备脚本钉版](https://github.com/layola13/sci/blob/d85cec05e2d2cf96c6c88cf7e929fdb4319c05fc/scripts/profile_redis_stage_cross.py)，`G3_OUT` 为对应上述 SHA-256 的正式产物，`WORK` 为新工作盘目录；沿用已有 C 链接器、SDK 和依赖搜索路径。[汇总器](https://github.com/layola13/sci/blob/d85cec05e2d2cf96c6c88cf7e929fdb4319c05fc/scripts/summarize_redis_stage_cross.py)。

```sh
mkdir -p "$WORK/scripts" "$WORK/tests/hosted-scalar" "$WORK/input"
cp "$SCI/scripts/profile_redis_stage_cross.py" "$SCI/scripts/summarize_redis_stage_cross.py" "$WORK/scripts/"
cp scripts/bench/poll_equal_wire_cross.c "$WORK/tests/hosted-scalar/redis_stage_cross.c"
for i in 0 1 2 3; do ln -s "$G3_OUT/llvm_cgu_$i.o" "$WORK/input/redis_cgu_$i.o"; done
python3 -B "$WORK/scripts/profile_redis_stage_cross.py" --asm-s "$G3_OUT/asm.s" \
  --llvm-objects "$WORK/input" --native-archive "$SA_STD_DIR/libsa_std.a" \
  --module-archive "$SA_ASM_MODULES_ARCHIVE" --cpu 1 --rounds 4 --batches 20000 --out "$WORK/run"
python3 -B "$WORK/scripts/summarize_redis_stage_cross.py" "$WORK/run/cross.csv"
```
