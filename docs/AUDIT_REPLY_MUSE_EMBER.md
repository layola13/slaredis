# muse-ember 提交完整性疑问销项回复（EMBER-MISSING-FILES-QUESTIONS）

日期：2026-12-09。结论先行：A1 成立（WSL 侧已装插件含未提交的检查器放宽），
已修复并销项；A2/A3/A4 不成立（规范树干净，差异仅 CRLF 与一处 Windows-only
resolver 修复，现已提交）；A5 口径已按清缓存冷构建 + portcheck 复验通过。
修复落在 slaredis 源码（gserver.sla），插件保持钉版 b3e7db71 逐字源码，
不带任何本地检查器改动。本轮只处理 sa text 路线（build-exe），sab 不在范围内。

## A1 已装插件与源码不一致 —— 成立，已修复

- 证据：WSL 副本 `~/sa_plugin_sla/src/type_checker.zig` 与提交 b3e7db71 有
  62 行真实差异（忽略 CRLF 后）：新增 `wholeOwnerConsumed`，以及 call-arg
  路径跳过 pointer-like 字段 place 的 move 记录（`.eval-tools/fix_checker_pointer_moves*.py`）。
  codegen.zig / sab_codegen.zig 与提交仅 CRLF 差异。
- 当时已装 libsla.so sha256 = `78665c65bfa87c8af3dabfe6889d5070601ab175edf668798748743512f2705b`。
- 修复：WSL 插件 src 从 Windows 规范树 b3e7db71 逐字恢复（LF 归一化），
  `diff --strip-trailing-cr` 对 type_checker.zig/codegen.zig 干净；清
  zig-out/.zig-cache 重编并 `sa plugin install --dev` 重装。
  重装后 installed sha256 = `c66bfad73de478bb519e830579691363056caf1f25bf5cafff17121d04e47311`，
  与同轮 zig-out 产物一致。
- 注：同一源码连续两次 clean rebuild 的 .so sha 仍不同（构建 stamp 非确定性，
  即便构建树 HEAD 固定为 b3e7db71），故跨机 sha 等值在此工具链下不可达；
  可验证的不变量是构建源码与 b3e7db71 逐字一致（`git diff` 干净）。

## A2 slaredis 工作树未提交改动 —— 不成立

Windows 规范树 `slaredis-lane-b` 在 dbc6106 上干净（WSL 副本 src 与规范树
逐字一致，仅多构建产物）。本次修复提交为 bc31121（仅 src/gserver.sla，
+32/−4），已推送 muse-ember 分支。

修复内容（g_conn_step 内四处）：field place 上的方法调用
（`(*job).inbox.recv()`、`(*job).recycle.send(msg)`、
`(*(*job).req).batch.push(...)`）与 pointer 字段按值传参
（`g_inlinestats_reply((*job).ctx)`）被钉版检查器记录为 owner 的 partial move，
其后同函数内任何整 owner 使用（g_flush_batch(job) 等）触发 UseAfterMove。
四处改走 helper（conn_ctx / conn_inbox_recv / conn_recycle_send /
job_req_batch_push），helper 内该操作为最后一次 owner 使用，调用方 place
跟踪保持干净。无状态形状变化，无额外拷贝。

## A3 sci / sa_std 本地改动 —— 仅一处 Windows-only，已提交

WSL sci-pin 与 Windows sci 的 shim / sa_net_primitives / control.sal /
oop.sal 忽略 CRLF 后一致。唯一真实差异：Windows sci 工作树有一处未提交的
resolver.zig 修复（Windows 下 std.Io.Permissions 无 readOnly()，改用
FILE_ATTRIBUTE_READONLY 位 0x1；Linux 路径不变）。该修复现已提交并随后
完成改基（见下）。

## A4 M3B 之外改动 —— 不成立

dbc6106 相对 9182d3f 仅 bytes.sla 一处（接受已核事实）；本次新增提交
bc31121 仅 gserver.sla 一文件。

## A5 构建缓存回放 —— 口径成立，现以冷构建销项

此前 Windows 线“编通”实际依赖 A1 的本地放宽检查器（无法再区分其中是否
包含缓存回放成分）。现复验口径：

- 插件：清 zig-out/.zig-cache，clean b3e7db71 源码重编重装（见 A1）。
- slaredis：清 `.sla-cache`、`.sa_cache`、`.zig-cache`、`src/.sa_cache`、
  `src/*.sa.bc`、`src/*.o` 后
  `SA_PLUGIN_DEV=1 ~/sci-pin-out/bin/sa build-exe src/main.sla --release-fast -o src/main_real`
  → rc=0（此前同口径报 UseAfterMove: owner `job`）。
- portcheck 终验：`git archive bc31121` 导出到全新目录冷构建 → rc=0；
  goroutine 与 poll 两模型 resp_client 均 137 checks / 0 failures。
- 二分定位证据：九个 job 函数全 stub 可编通；前半四函数实编可过；
  仅 stub g_conn_step 亦可过 —— trap 确在 g_conn_step，修复后全过。
- 性能（此前测量，helper 为直调无额外拷贝）：main_real SET 1.12× /
  GET 1.21× / INCR 0.91×（既有口径，非本轮复测）。

## B 类口径回填

- B2 SA_STD_DIR：构建脚本未设置该变量；sci-pin-out 的 sa 从其安装树解析
  std（sci-pin 的 sa_std 与 Windows sci 忽略 CRLF 后逐字一致）。即双方应
  同为 sci 源码树口径；若复测仍现差异，请按同一构建命令在 25024 复刻。
- B3 构建命令原文（本轮）：`SA_PLUGIN_DEV=1` + PATH 加 zig017，
  `~/sci-pin-out/bin/sa build-exe src/main.sla --release-fast -o src/main_real`，
  无额外参数；循环模型由运行时 env `SLAREDIS_LOOP_MODEL` 选（goroutine/poll 双过）。
  sa 版本（WSL sci-pin-out）：`sa 0.0.1-ts-1796810061`。
- B4 构建目录/文件系统：WSL Ubuntu 家目录 ext4（~/slaredis-lane-b、
  ~/sa_plugin_sla）；插件在 /mnt/e 上构建会因 9p rename 拒绝失败（本轮实测
  AccessDenied），故构建一律在 ext4 副本，源码以 Windows 规范树为准同步。
- B5 LLVM：text 路线失败点在类型检查阶段，与 LLVM 无关，同意低优先级。

## C 类信息包回填

1. 三仓状态：sa_plugin_sla 在 b3e7db71，仅一处此前遗留的未提交测试文件
   改动（tests/lexer_exponent/pos_1e10.sla，大写 E 指数用例，非本次引入，
   未动）；sci muse-ember 已改基（下）；slaredis-lane-b 已提交 bc31121 并推送。
2. sa --version：`sa 0.0.1-ts-1796810061`；已装 libsla.so sha256：
   `c66bfad73de478bb519e830579691363056caf1f25bf5cafff17121d04e47311`
   （构建源码 = b3e7db71 逐字；同轮 zig-out 与 installed 一致；
   跨轮 sha 非确定性见 A1 注）。
3. 构建命令与环境：见 B3。
4. 清缓存冷重编：编通（rc=0），见 A5。
5. 若以上口径复刻后 25024 仍失败，则差异在 B 类环境，请按 B3 命令原文复测。

## sci 改基

muse-ember 三提交（emit_llvm shim + RT-03、Agents.md 镜像、resolver
Windows 修复）已 rebase 到 origin/main dc3d352 并 force-with-lease 推送
（HEAD 49c08a2f）。相对现行 main 实差：4 文件 +178/−9（Agents.md、
src/emit_llvm_llvmc_shim.c、src/pkg/resolver.zig、
src/runtime/sa_net_primitives.zig），即此前“与主线无差异”的说法不成立、
分叉血统问题消除。

## 插件测试门（text 路线相关）

`zig build test`（干净 b3e7db71 源码）：439/447 通过，8 失败：
7 个 sab backend 用例（本轮范围外，sab 不修）+ 1 个
lowering_rules `shared result generic inner types`
（expected 8, found 4，slot size 期望过时）。检查器零改动，故以上为
钉版基线失败、非本次回归；text 路线用例全过。
