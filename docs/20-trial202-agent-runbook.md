# 20 2.0.2 适配版单台试验 — 设备侧 Agent 执行手册（2026-12-30，修正版）

> 背景与离线验证见 `docs/19-202-adapted-verification-and-trial.md`；
> 镜像构建脚本见 `official-mod/scripts/build_slot_202adapted.py`（适配版）、
> `official-mod/scripts/build_slot_1012restore.py`（1.0.12 回滚恢复镜像）。
> 成品镜像与工具包存放在私有 OpenList `/WTA301-build/stock-mod/trial202/`，
> 本仓库只保存手册、脚本与校验值（成品镜像不进 git）。

> **重要修正（2026-12-30，写入前必读）**：原 trial202 槽镜像的槽头 `+0x90` 写成了
> `6a7785105b00d32ebf174f095ea51f32`（2023-02 版 u-boot）。四台设备刷完 1.0.18 后活跃/非活跃槽已互换，
> 当前**所有设备非活跃槽 `/dev/mtd13` 实际 u-boot md5 都是**
> `f56b29c93db4192e44c7f0fc462fca5c`（2023-12 版）。原镜像直接写入会因一级 u-boot 校验 `+0x90` 不符而
> 自动回退 1.0.18，进不了 2.0.2；原 1.0.12 恢复镜像同样有问题。
> 本目录已全部替换为**按各节点当前 `/dev/mtd13` 真实头部重建的修正镜像**，并为 `r2`/`master` 额外生成了
> `by-node/<节点>/` 镜像（头部除 `+0xa0` 外与各自目标槽的完整 0x20000 字节逐字节一致）。`s` 使用根目录的
> `op_single_high_*`，`r1` 使用根目录的 `op_single_low_*`。请按第 1/2 节选择对应节点的镜像，不要跨节点混用；
> 原 `orig-6a77/` 仅留作对比，禁止刷写。

## 0. 铁律（先读三遍）

1. **只做一台**：建议 `s`（新节点，10.89.2.200）。其余三台保持已验证的 1.0.18，不动。
2. **只写非活跃槽**（逻辑分区 `/dev/mtd13`），写完回读 md5 对上才允许碰 `/dev/mtd14`；
   绝不写活跃槽、mtd0/1/2/3、`dd of=/dev/mtd*`。
3. **任何一步校验不符 → 立即停手**，重启回当前系统并回报，不做“试试看”。
4. 全程不要打印/上传口令、token、MAC/SN；日志传私有 OpenList
   `/WTA301-backup/trial202/<设备代号>-<时间戳>/`。

## 1. 资产与校验值（先在 PC 上核对，再上设备）

`MD5SUMS.txt` / `SHA256SUMS.txt` 为包根目录相对路径的完整校验清单，逐项核对。

公共工具：

| 文件 | md5 | sha256 |
|---|---|---|
| `mtd` | `c127ccf259c31dfa3995d7e0c5b9402a` | `e8b77f421950edc612ad69e4addae15154e2b8e61494f6e8f962634c453660e9` |
| `bootflag_01.bin` | `4b0bdac350d8c5009d9ff42f98685b07` | `9854f0ec93ec2fe5e50c28bfa69e4486f8bee8caae8eeef284c1cfd91e0e9c57` |
| `bootflag_02.bin` | `736b1e17d628e1dbdf64e1c19157c477` | `757576cf3f3d073d31e74d1c0a4e78da9bc578a89ec382ed8dd37276be8c625e` |
| `prepare_overlay_1018.sh` | `46d45253503df25666094d7e1e47dee4` | `61ad4645850eb79f9eab3dc5cfdba63ee490e0518bb8e11bf87ee2ff6286d209` |
| `post_trial_acceptance_202.sh` | `7946499442cc4c5898676bb11fc52906` | `a8a33520cb20b675ba47ef63f5cecd2a7482316814bdd2c8543678690e4b12c5` |
| `verify_slot_image.py` | 见 `MD5SUMS.txt` | 见 `SHA256SUMS.txt` |

按节点选择的**修正镜像**（每个节点必须用自己目录里的镜像；通用 `op_single_high_*` 仅对应 `s`，
`op_single_low_*` 仅对应 `r1`）：

| 节点 | 目标槽 | 2.0.2 适配镜像（by-node） | md5 | 1.0.12 恢复镜像 md5 |
|---|---|---|---|---|
| `s` (10.89.2.200) | 高槽 `0x4800000` | `op_single_high_2.0.2adapted.bin` | `58a11ee90896c0c1bf5c68229e72d896` | `a30e2a691b52fd19f9eb1dae2fe2f881` |
| `r2` (10.89.2.251) | 高槽 `0x4800000` | `by-node/r2/op_single_high_2.0.2adapted.bin` | `08405471abf656828a95f2dd999fd9ef` | `7c4a815220e1c232a10b2abd5a054166` |
| `master` (10.89.2.253) | 高槽 `0x4800000` | `by-node/master/op_single_high_2.0.2adapted.bin` | `cf7fc6faaabb5962c7ca119b120d153a` | `b98e94fd8301d0d6cb2330840d68e52a` |
| `r1` (10.89.2.252) | 低槽 `0x800000` | `op_single_low_2.0.2adapted.bin` | `e142b35c422eaf7f8185aa71b5652088` | `6c2ad53034cbce6cb6bc6814ab2af5a2` |

（根目录 `op_single_high_*` / `op_single_low_*` 分别匹配 `s` / `r1` 的完整 0x20000 槽头；`r2`/`master` 必须用各自 `by-node/<节点>/` 镜像，
因为槽头 0xd0 之后的设备相关字节不同。完整 sha256 见 `MD5SUMS.txt` / `SHA256SUMS.txt`。）

适配镜像 payload(+0xa0)：`fd194b0c6e37df947d7d50f99a2398c8`；
（镜像内含 rootfs 校准补丁：2.0.2 cmdline 缺少 `radioScheme`，已在 `lib/read_caldata_to_fs.sh` 默认补为
`IPQ5018,qcn6122`；旧版镜像已撤下。）
1.0.12 恢复镜像 payload：`7f8499219e4133982c8975f7c9fdce41`（与原厂一致）。

## 2. 设备映射（动手前用 boot_flag 和 `/dev/mtd13` 头部复核，勿照抄）

当前四台实测（2026-12-30 写入前复核）：

| 设备 | 当前 flag / 活跃槽 | 试验写入目标（非活跃槽） | 目标槽头部 `+0x50` / `+0x90` | 用哪个适配镜像 | 写后新 flag | 回滚目标(flag) |
|---|---|---|---|---|---|---|
| `r1` | 02 / 高槽 1.0.18 | 低槽 `0x800000` | `00800000` / `f56b29c9…` | `op_single_low_2.0.2adapted.bin`（根目录） | 01 | 02（高槽 1.0.18） |
| `r2` | 01 / 低槽 1.0.18 | 高槽 `0x4800000` | `04800000` / `f56b29c9…` | `by-node/r2/op_single_high_2.0.2adapted.bin` | 02 | 01（低槽 1.0.18） |
| `s` | 01 / 低槽 1.0.18 | 高槽 `0x4800000` | `04800000` / `f56b29c9…` | `op_single_high_2.0.2adapted.bin`（根目录） | 02 | 01（低槽 1.0.18） |
| `master` | 01 / 低槽 1.0.18 | 高槽 `0x4800000` | `04800000` / `f56b29c9…` | `by-node/master/op_single_high_2.0.2adapted.bin` | 02 | 01（低槽 1.0.18） |

> 试验会覆盖非活跃槽现有的 1.0.12。回滚分两层：①看门狗/手动切回 1.0.18 槽（首选）；
> ②需要 1.0.12 时把对应节点的 1.0.12 恢复镜像（`s`/`r1` 用根目录，`r2`/`master` 用 `by-node/<节点>/`）刷回空槽（任一系统能起来时可操作）。

## 3. 执行步骤（骨架同 docs/15 §3，从当前 1.0.18 出发）

### Stage A 全量备份（只读，离机核对后才继续）

```sh
mkdir -p /tmp/bk
# 只读导出关键原始分区（mtd15 是 UBI 卷字符设备，直接 dd 读不到数据；overlay 内容由 tar 备份）
for p in 0 1 2 3 4 14 16; do dd if=/dev/mtd$p of=/tmp/bk/mtd$p.bin bs=65536 2>/dev/null; done
cp /proc/mtd /tmp/bk/proc_mtd.txt
dd if=/dev/mtd13 bs=131072 count=1 of=/tmp/bk/mtd13_header_template.bin 2>/dev/null
tar -czf /tmp/overlay_pre_trial.tar.gz -C /tmp/overlay/root . && md5sum /tmp/overlay_pre_trial.tar.gz
md5sum /tmp/bk/*
```

把 `/tmp/bk/*`、`/tmp/overlay_pre_trial.tar.gz` 拉回 PC 并核对 md5/sha256 后再继续。

### Stage B 资产上设备并核对

把该节点对应的 2 个镜像（`s`/`r1` 用根目录文件，`r2`/`master` 用 `by-node/<节点>/`）+ `mtd`、`bootflag_01.bin`、`bootflag_02.bin`、
`prepare_overlay_1018.sh`、`post_trial_acceptance_202.sh`、`verify_slot_image.py` 放到设备 `/tmp/`。
逐个 `md5sum` 与第 1 节/本目录 `MD5SUMS.txt` 核对；`/tmp/mtd` 能打印 usage。

写入前**必须**做头部预检（任一不符立即停止）：

```sh
head -c 8 /dev/mtd14 | hexdump -C          # 必须与第 2 节当前 flag 一致
dd if=/dev/mtd13 bs=131072 count=1 of=/tmp/mtd13_header_template.bin 2>/dev/null
md5sum /tmp/mtd13_header_template.bin      # 与第 2 节节点对应
# 注意：WTA301 原厂 rootfs 没有 python3，不能在设备上直接跑 verify_slot_image.py。
# 把 /tmp/mtd13_header_template.bin 和镜像拉回 PC，在 PC 上执行：
# python3 verify_slot_image.py --image slot.bin --template mtd13_header_template.bin --slot high
# 必须输出 RESULT: PASS：头几何、+0x90=目标槽实际 u-boot md5、+0xa0=payload md5 全部匹配
# （第一级 u-boot 只读取头部前 0xd0 字节；工具也只比对前 0xd0 字节）
```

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
# 以 s 为例（高槽）：把根目录的 op_single_high_2.0.2adapted.bin 放 /tmp/slot.bin
/tmp/mtd -f -e /dev/mtd13 write /tmp/slot.bin /dev/mtd13
sync
dd if=/dev/mtd13 bs=65536 count=316 2>/dev/null | md5sum
# 必须等于所写镜像的完整 md5（第 1 节表 / MD5SUMS.txt；s 高槽 = 58a11ee90896c0c1bf5c68229e72d896）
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
外网 ping 通；Mesh `status=yes`；同时检查 Mesh 拓扑/客户端与漫游。任一不达标 → 走回滚并回报日志。

### Stage F 回滚（任选其一，按当时状态）

- 能 SSH 进试验系统但功能异常：`/usr/local/sbin/wta301-rollback-now.sh`（看门狗同款路径）。
- 900 秒未确认：看门狗自动写回旧 flag、恢复旧 overlay 并重启回 1.0.18（前提：能走到用户态）。
- 完全进不了用户态：只能 TTL 在 u-boot 改回旧 `boot_flag`（本试验唯一救砖路径，见 docs/19 §2）。
- 回到 1.0.18 后需恢复 1.0.12 槽：把对应节点的 1.0.12 恢复镜像（`s`/`r1` 用根目录，`r2`/`master` 用 `by-node/<节点>/`）
  写回非活跃槽并回读核对，切 flag 前必须确认它不在活跃槽（写入前同样跑 `verify_slot_image.py`）。

## 4. 结果回报格式（传私有 OpenList，不进公开仓库）

`/WTA301-backup/trial202/<设备代号>-<YYYYMMDD-HHMMSS>/` 下放：
全分区备份清单（md5）、Stage A–F 各阶段日志、两次 `acceptance*.log`、
最终结论一句话（成功：版本/双频/Mesh 状态；失败：卡在哪一步、关键日志摘录）。
公开问题排查时只引用脱敏摘录，不带口令/token/完整 MAC/SN。

> 现场排障：r2 首次进入 2.0.2 时遇到 overlay UBIFS 损坏（SSH 未起）及修复 방법，见 [docs/22](22-trial202-r2-overlay-repair.md)。切槽前务必确认 1.0.18 下 dmesg 无 UBIFS error，且不要使用 ARP 中转/毒化。

> 后续三台（r2/master/r1）的 UBIFS 问题、修复方式与 Mac 本机 e-Link 引导方案见 [docs/23](23-trial202-remaining-nodes.md)。

> 完整可照做指南（镜像修改、分区/UBIFS 修复、低槽变体、本机 e-Link 引导、回滚，以及新增脚本
> `rebuild_slot_image.py`、`build_seed_overlay.py`、`repair_overlay_ubi.sh`、`mac_elink_bootstrap.sh`）
> 见 [docs/24](24-trial202-complete-guide.md)。
