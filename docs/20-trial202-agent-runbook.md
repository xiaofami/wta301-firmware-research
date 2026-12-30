# 20 2.0.2 适配版单台试验 — 设备侧 Agent 执行手册（2026-12-30）

> 背景与离线验证见 [`19-202-adapted-verification-and-trial.md`](19-202-adapted-verification-and-trial.md)；
> 镜像构建脚本见 `official-mod/scripts/build_slot_202adapted.py`（适配版）、
> `official-mod/scripts/build_slot_1012restore.py`（1.0.12 回滚恢复镜像）。
> 成品镜像与工具包存放在私有 OpenList `/WTA301-build/stock-mod/trial202/`，
> 本仓库只保存手册、脚本与校验值（成品镜像不进 git）。

## 0. 铁律（先读三遍）

1. **只做一台**：建议 `s`（新节点）。其余三台保持已验证的 1.0.18，不动。
2. **只写非活跃槽**（逻辑分区 `/dev/mtd13`），写完回读 md5 对上才允许碰 `/dev/mtd14`；
   绝不写活跃槽、mtd0/1/2/3、`dd of=/dev/mtd*`。
3. **任何一步校验不符 → 立即停手**，重启回当前系统并回报，不做“试试看”。
4. 全程不要打印/上传口令、token、MAC/SN；日志传私有 OpenList
   `/WTA301-backup/trial202/<设备代号>-<时间戳>/`。

## 1. 资产与校验值（先在 PC 上核对，再上设备）

OpenList `/WTA301-build/stock-mod/trial202/` 应包含（`SHA256SUMS.txt` 同目录，逐项核对）：

| 文件 | md5 | sha256 |
|---|---|---|
| `op_single_high_2.0.2adapted.bin` | `25f6c4951e4d635f74b26f2d71a5f176` | `5d8702bcbcc23c47262e2b030c9d37307d009aabf065391336cce008f12b17a2` |
| `op_single_low_2.0.2adapted.bin` | `a1015b215e3f8a20ca1f179e491aa209` | `77b69c62c451612ef8672159a134ac68f198a29c8935d08a70ea24232bd85852` |
| `op_single_high_1.0.12restore.bin` | `6717699e973596bcb709f8acaa6f28eb` | `072dc1ca9e2e6745606cd863d37f0bc27e6af4c546847b71df711aa2257dcfe5` |
| `op_single_low_1.0.12restore.bin` | `71928ce924ca896b91625b0e37a1c37e` | `97db97eba21eb1a7c82de90530e603c468f725da99d72fbb1166c489df512cee` |
| `mtd` | `c127ccf259c31dfa3995d7e0c5b9402a` | `e8b77f421950edc612ad69e4addae15154e2b8e61494f6e8f962634c453660e9` |
| `bootflag_01.bin` | `4b0bdac350d8c5009d9ff42f98685b07` | `9854f0ec93ec2fe5e50c28bfa69e4486f8bee8caae8eeef284c1cfd91e0e9c57` |
| `bootflag_02.bin` | `736b1e17d628e1dbdf64e1c19157c477` | `757576cf3f3d073d31e74d1c0a4e78da9bc578a89ec382ed8dd37276be8c625e` |
| `prepare_overlay_1018.sh` | `46d45253503df25666094d7e1e47dee4` | 以同目录 `SHA256SUMS.txt` 为准 |
| `post_trial_acceptance_202.sh` | 以同目录 `SHA256SUMS.txt` 为准 | — |

适配镜像 payload(+0xa0)：`fd194b0c6e37df947d7d50f99a2398c8`；
（镜像内含 rootfs 校准补丁：2.0.2 cmdline 缺少 `radioScheme`，已在 `lib/read_caldata_to_fs.sh` 默认补为 `IPQ5018,qcn6122`，详见 docs/19 修正记录；旧版镜像已撤下。）
1.0.12 恢复镜像 payload：`7f8499219e4133982c8975f7c9fdce41`（与原厂一致）。

## 2. 设备映射（动手前用 boot_flag 复核，勿照抄）

| 设备 | 当前 flag / 活跃槽 | 试验写入目标 | 用哪个适配镜像 | 写后新 flag | 回滚目标(flag) |
|---|---|---|---|---|---|
| `r1` | 02 / 高槽 1.0.18 | 低槽 | `op_single_low_2.0.2adapted.bin` | 01 | 02（高槽 1.0.18） |
| `r2` / `s` / `master` | 01 / 低槽 1.0.18 | 高槽 | `op_single_high_2.0.2adapted.bin` | 02 | 01（低槽 1.0.18） |

> 注意：试验会覆盖非活跃槽现有的 1.0.12。回滚分两层：①看门狗/手动切回 1.0.18 槽（首选）；
> ②需要 1.0.12 时把恢复镜像刷回空槽（任一系统能起来时可操作）。

## 3. 执行步骤（骨架同 docs/15 §3，从当前 1.0.18 出发）

### Stage A 全量备份（只读，离机核对后才继续）

```sh
# 在设备上只读导出各分区到 /tmp/bk/（dd if= 只读合法），打包传回 PC 并核对 md5
for p in 0 1 2 3 4 16; do dd if=/dev/mtd$p of=/tmp/bk/mtd$p.bin bs=65536 2>/dev/null; done
# 当前 overlay 打包（= prepare 脚本内 tar 的来源，Stage C 会再自动做一次）
tar -czf /tmp/overlay_pre_trial.tar.gz -C /tmp/overlay/root . && md5sum /tmp/overlay_pre_trial.tar.gz
```

### Stage B 资产上设备并核对

把 `mtd`、`bootflag_01.bin`、`bootflag_02.bin`、两个适配镜像、两个恢复镜像、
`prepare_overlay_1018.sh`、`post_trial_acceptance_202.sh` 放到设备 `/tmp/`，
逐个 `md5sum` 与第 1 节表核对；`/tmp/mtd` 能打印 usage。

### Stage C 准备种子 overlay 并演练（同 docs/15 §3.2–3.4）

```sh
chmod 755 /tmp/mtd /tmp/prepare_overlay_1018.sh
sh /tmp/prepare_overlay_1018.sh            # dry-run：flag 解读、资产 md5、upperdir=/tmp/overlay/root
sh /tmp/prepare_overlay_1018.sh --apply    # 备份tar→离机上传→隔离旧overlay→写种子+看门狗
# 同值 flag 演练：按当前 flag 写回同值 bootflag 后 sync;reboot，
# 回来须满足：uname/build_info 仍 1.0.18、SSH 原口令可登、IP 不变、confirmed 不存在。
```

种子脚本从**当前合并系统**复制 passwd/shadow/dropbear，跳过 libubox 覆盖（机制同 12→18，
见 `docs/15` §1），对 1.0.18→2.0.2 同样适用；其生成的回滚脚本以当前 flag 为 OLD。

### Stage D 写非活跃槽并回读（最关键一步，不符即停）

```sh
# 以 s 为例（高槽）：把 op_single_high_2.0.2adapted.bin 放 /tmp/slot.bin
/tmp/mtd -f -e /dev/mtd13 write /tmp/slot.bin /dev/mtd13
sync
dd if=/dev/mtd13 bs=65536 count=316 2>/dev/null | md5sum
# 必须等于 25f6c4951e4d635f74b26f2d71a5f176（高）/ a1015b215e3f8a20ca1f179e491aa209（低）
# 不等 → 禁止写 mtd14；直接 reboot 回当前 1.0.18 并回报
```

### Stage E 切 flag、900 秒内确认、验收与二次重启

```sh
# s/r2/master 写 bootflag_02.bin；r1 写 bootflag_01.bin（见第 2 节表）
/tmp/mtd -f -e /dev/mtd14 write /tmp/bootflag_02.bin /dev/mtd14
sync; reboot
# SSH 可达后（约 35–70 秒）：立刻
/usr/local/sbin/wta301-confirm.sh
sh /tmp/post_trial_acceptance_202.sh > /tmp/acceptance1.log 2>&1
sync; reboot
# 二次冷重启后重跑验收，确认 version/flag/confirmed/IP/Mesh 全保留
sh /tmp/post_trial_acceptance_202.sh > /tmp/acceptance2.log 2>&1
```

验收通过标准：`uname` 为 **Dec 4 2024** 构建、`BUILD_DATE=241204`、
`/proc/device-tree/model` 为 `AP-MP03.1`、`confirmed` 存在；
`/lib/firmware/qcn6122/caldata_1.bin -> /tmp/qcn6122/caldata_1.bin` 存在（校准补丁生效）；
`iw` 双频接口 UP；NSS 模块齐全且 `dmesg` 无 cnss/nss/eth0 的致命报错；
外网 ping 通；Mesh `status=yes`。任一不达标 → 走回滚并回报日志。

### Stage F 回滚（任选其一，按当时状态）

- 能 SSH 进试验系统但功能异常：`/usr/local/sbin/wta301-rollback-now.sh`（看门狗同款路径）。
- 900 秒未确认：看门狗自动写回旧 flag、恢复旧 overlay 并重启回 1.0.18（前提：能走到用户态）。
- 完全进不了用户态：只能 TTL 在 u-boot 改回旧 `boot_flag`（本试验唯一救砖路径，见 docs/19 §2）。
- 回到 1.0.18 后需恢复 1.0.12 槽：把对应几何的 `1.0.12restore` 镜像写回非活跃槽并回读核对，
  切 flag 前必须确认它不在活跃槽。

## 4. 结果回报格式（传私有 OpenList，不进公开仓库）

`/WTA301-backup/trial202/<设备代号>-<YYYYMMDD-HHMMSS>/` 下放：
全分区备份清单（md5）、Stage A–F 各阶段日志、两次 `acceptance*.log`、
最终结论一句话（成功：版本/双频/Mesh 状态；失败：卡在哪一步、关键日志摘录）。
公开问题排查时只引用脱敏摘录，不带口令/token/完整 MAC/SN。
