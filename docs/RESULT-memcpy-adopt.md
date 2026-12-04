# slaredis 采用整块拷贝原语（memcpy）— memcpy-adopt

配套 sci 分支 `memcpy-prim`（从 asm-host `90c6bb6a` 开出）。本仓分支
`memcpy-adopt`（从 `15f0436` 开出）。

## 采用点（唯一一处，未动其它逻辑）

slaredis 的 socket 读路径 `src/server.sla:168`：

```
conns[i].inbuf = sa_vec_u8_extend_packed(ib, bp, nread);
```

`sa_vec_u8_extend_packed` 定义在公共 sa_std
`sci/sa_std/collections/vec/vec_packed.sla`。它原先在 `VEC_RESERVE_GROW`
之后用 `PTR_BYTE_AT`/`PTR_WRITE_U8` 逐字节 store 填充新增区间；本段改为
`PTR_MEMCPY_BLOCK(dptr, src, n)`，即一次 `memcpy`（按字节数整块复制）。
slaredis 自身的 SLA 源码、命令/回复格式、AOF 格式与调度逻辑均未改动。

`bytes.sla` 的 memcpy face（`bytes_clone` / `bytes_push_range`）继续走
`sa_vec_u8_extend_from_vec` → `@sa_vec_extend` → `@sa_mem_copy_nonoverlapping`；
该逐字节循环不在本次采用点内，保持原状。

## 构建口径

- HOME：`/home/ctyun/cb-perf-home`（共享装机未动）。
- 基线：`sa-pre-memcpy`（未改编译器）+ 未改 sa_std；后版：sci `memcpy-prim`
  编译出的 `sa` + 改后 sa_std。两版同一个 SLA 插件二进制。
- 每次构建前清 `.sla-cache`、`src/.sa_cache`、cb-perf-home 的 `.sa_cache`
  与 `.cache/zig`、`__pycache__`、sci 树 `.sa_cache`，并导出
  `SLA_NO_FRESHNESS_CACHE=1`。
- 插件对 `.sla` 标准库的解析优先读编译期写入的 std 路径，环境变量
  不覆盖；后版构建在 slaredis 项目根临时放了一个 `sa_std` 软链指向
  `memcpy-prim` 树的 sa_std，构建后已删除，未提交。

## 验证与同窗数字

见 sci 树 `experiments/asm_exp/RESULT-MEMCPY.md`。摘要：

- RESP 回复逐字节一致（713 B，`cmp` 无差异）。
- 两套完整验收 215 行 PASS、`ACCEPTANCE ALL PASS`；失败名字集两侧均空，
  逐名 diff 无差异。
- vec_packed 操作级微基准（交错 3 对，10000×8192 B）：
  基线 0.37/0.36/0.40 s，后版 0.08/0.08/0.09 s（中位 4.6×）。
- c50 GET/SET（交错 5 对，每轮 100000 ops、P=16）：中位吞吐基线
  SET 111192 / 后版 117215 ops/s，GET 113022 / 后版 117211 ops/s；
  单轮方差约 ±10%，端到端提升未超出噪声，p99 中性。按 48 段口径，
  端到端收益记为「未测出显著增益」，操作级收益为已测出。
