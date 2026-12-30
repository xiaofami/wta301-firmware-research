# WTA301scv1：2.0.2 适配固件从修改、刷写到 overlay 修复的完整指南（2026-12-30）

本指南把 2026-12-30 在四台 WTA301scv1（`r1`、`r2`、`s`、`master`）上实际执行的
**2.0.2 适配镜像制作 → 无拆机刷入 → 首次确认 → 二次冷重启验收 → overlay UBIFS 损坏修复 → 回滚**
串成一份可照做的操作手册。所有脚本都在本仓库，所有哈希均为实际计算值。

> 适用对象：手里有 WTA301scv1（A 组硬件，已能 SSH 的 1.0.18 或已经刷好 1.0.12 的设备）的本人设备。
> 刷写有变砖风险；本仓库只记录已验证流程，不承担他人误操作后果。
> **安全红线**：只写非活跃槽 `/dev/mtd13`；回读 md5 与镜像一致后才允许写 `/dev/mtd14`；
> **绝不写活跃槽、mtd0/1/2/3/4，绝不用 `dd of=/dev/mtd*`**；任何校验不符立即停下。
> 不在仓库里保存设备口令、token、完整 MAC/SN（用 `<root密码>`、`<NODE_IP>` 等占位符）。

相关记录：[`docs/03-boot-chain.md`](03-boot-chain.md)（启动链与槽头）、
[`docs/19-202-adapted-verification-and-trial.md`](19-202-adapted-verification-and-trial.md)（适配版验证）、
[`docs/21-trial202-header-fix.md`](21-trial202-header-fix.md)（槽头重建与逐台哈希）、
[`docs/22-trial202-r2-overlay-repair.md`](22-trial202-r2-overlay-repair.md)、
[`docs/23-trial202-remaining-nodes.md`](23-trial202-remaining-nodes.md)（r2/master 修复与 r1 低槽做法）。

---

## 1. 本轮最终结果

| 节点 | 原状态 | 写入槽 / 切后 flag | 2.0.2 镜像（MD5） | Mesh 角色 | 结果 |
|---|---|---|---|---|---|
| s | 1.0.18，flag=01 | 高槽 `/dev/mtd13` / 02 | `58a11ee90896c0c1bf5c68229e72d896` | agent | 一次成功 |
| r2 | 1.0.18，flag=01 | 高槽 / 02 | `08405471abf656828a95f2dd999fd9ef` | agent | 2.0.2 下 UBIFS 损坏，重建 `ubi0_0` 后成功 |
| master | 1.0.18，flag=01 | 高槽 / 02 | `cf7fc6faaabb5962c7ca119b120d153a` | controller | 同 r2，重建 `ubi0_0` 后成功 |
| r1 | 1.0.18，flag=02 | **低槽** `/dev/mtd13` / **01** | `e142b35c422eaf7f8185aa71b5652088` | agent | 跳过第二次 `--apply`、最小写入，成功 |

四台均为 2.0.2 适配版（`BUILD_DATE=241204`、内核 `Wed Dec 4 18:00:10 CST 2024`），
`caldata_1.bin` 软链、NSS/ECM 7 个模块、2.4G/5G、Mesh、外网均通过二次冷重启验收。

---

## 2. 工具与脚本索引

| 路径 | 运行位置 | 作用 |
|---|---|---|
| `firmware/wta301-2.0.2-adapted/op_single_{high,low}_2.0.2adapted.bin` | PC | 分发用**通用脱敏** 2.0.2 适配单槽镜像（见 §4） |
| `firmware/wta301e3tymesh3v1_2.0.2.bin` | PC | 官方 2.0.2 原始包（B 组设备树） |
| `firmware/WTA301_telecom_v1.1_1.0.18.bin` | PC | 官方 1.0.18 包（取 A 组 DTB） |
| `official-mod/scripts/patch_rootfs202_radio_scheme.sh` | PC（Linux 工具链） | 给 2.0.2 rootfs 打 radioScheme 补丁并重打包 |
| `official-mod/scripts/build_slot_202adapted.py` | PC | 换 FIT 内 3 个 FDT、重算 FIT hash、拼出高低槽镜像 |
| `tools/verify_slot_image.py` | PC | 按一级 u-boot 规则校验单槽镜像（模板=设备 mtd13 头部） |
| `tools/rebuild_slot_image.py` | PC | 按目标设备当前 mtd13 头部重建槽镜像；两种输入：`--source` 现有单槽镜像复用 payload，或 `--kernel-fit` + `--rootfs` 原始拆包件（用于从官方 1.0.18 包生成 1.0.18 镜像或自定义 rootfs） |
| `tools/build_seed_overlay.py` | PC | 从节点 overlay 备份 tar 生成干净种子 overlay tar |
| `tools/repair_overlay_ubi.sh` | 设备（2.0.2 临时 shell） | 重建损坏的 `ubi0_0` 并写入种子 overlay |
| `tools/prepare_overlay_1018.sh` | 设备（1.0.18） | 备份/隔离旧 overlay、种入 dropbear 与 900s 看门狗（dry-run / `--apply`） |
| `tools/post_trial_acceptance_202.sh` | 设备（2.0.2） | 只读验收采集 |
| `tools/recv_overlay_backup.py` | PC | `nc` 接收设备传来的备份并算 md5 |
| `tools/mac_elink_bootstrap.sh` + `tools/elink_srv.py` | macOS（需 sudo） | 本机 e-Link 引导，临时取出 2.0.2 fallback 的 2323 root shell |
| `official-mod/tools/{mtd,bootflag_01.bin,bootflag_02.bin}` | 设备 `/tmp` | 写 mtd 与 flag 的小工具 |

所有 PC 端 Python 脚本需要 Python 3；设备端没有 python3，**校验必须在 PC 上做**。

---

## 3. 分区布局、双槽与 overlay（先看懂再动手）

### 3.1 Flash 分区表（四台一致，`/proc/mtd`）

| mtd | 大小 | 名称 | 说明 |
|---|---|---|---|
| mtd0 | 0x3C0000 | factory_boot | 一级 u-boot + 环境 |
| mtd1 | 0x20000 | factory_info | 工厂信息（逐台唯一，不公开） |
| mtd2 | 0x20000 | art | 射频校准（逐台唯一） |
| mtd3 | 0x20000→2 MiB | config | 共享配置 UBI（`ubi1`，卷 `ubi1_0`） |
| mtd4 / mtd9 | 0x40000 | normal_boot / _bak | 二级 u-boot（随活跃槽切换） |
| mtd5 / mtd10 | 0x400000 | kernel / _bak | 活跃/备用槽 kernel 视图 |
| mtd6 / mtd11 | 0xC00000 | rootfs / _bak | 活跃/备用槽 rootfs 视图 |
| mtd7 / mtd12 | 0x1600000 | rootfs_data / _bak | `ubi0`（卷 `ubi0_0`，name `"0"`），**overlay 就在这里** |
| mtd8 | 0x2620000 | firmware | 当前活跃槽整段视图 |
| mtd13 | 0x2620000 | firmware_bak | **当前非活跃槽整段**（bootloader 按 flag 交换 mtd8/mtd13 映射） |
| mtd14 | 0x20000 | boot_flag | 前 8 字节 `55 aa 42 46 00 00 00 01/02` |
| mtd15/mtd16 | — | UBI 内部卷 | 不直接操作 |

关键点：

- `flag=01` 从低槽启动（`image_1`，off `0x800000`），此时 `/dev/mtd13` 的 offset 是 `0x4800000`（高槽）；
  `flag=02` 从高槽启动（`image_2`，off `0x4800000`），此时 `/dev/mtd13` offset 是 `0x800000`（低槽）。
  **`/dev/mtd13` 永远指向非活跃槽**，所以标准流程总是只写 `/dev/mtd13`，然后写与目标槽对应的 flag。
- 切槽 flag：低槽→写 `bootflag_01.bin`；高槽→写 `bootflag_02.bin`。
- 内核 cmdline：`root=/dev/mtdblock6 rootfstype=squashfs ubi.mtd=7 ubi.mtd=3 rootwait swiotlb=1`；
  `ubi0_0` 挂到 `/tmp/overlay`，`/tmp/overlay/root` 是 overlayfs upperdir，`/tmp/overlay/work` 是 workdir。
- `ubi0_0` 大小固定 `20570112` 字节（162 LEB × 126976 B，LEB 大小 126976，卷名 `0`）。
  1.0.18 刷机后把它做成种子 overlay + 旧的隔离备份（`wta301-1012-backup/`）。

### 3.2 单槽镜像与一级 u-boot 校验

```
偏移       内容
0x000000   tphdr 0x20000（一级 u-boot 只读前 0xd0 字节做校验）
0x020000   0xFF 填充到 0x080000
0x080000   kernel FIT（4 MiB 区域，totalsize 0x285e44）
0x480000   0xFF 填充到 0x7C0000
0x7C0000   rootfs SquashFS（12 MiB 区域，bytes_used 0xbce229）
总长      0x13C0000 = 20,709,376 字节
```

槽头字段（均大端）：`+0x48..+0x64` 几何，`+0x90..+0x9f` 目标槽 u-boot 的 md5，
`+0xa0..+0xaf` = `md5(kernel 4 MiB ‖ rootfs 12 MiB)`，前 8 字节 magic `0000010055aa9dd1`。
几何：

| 偏移 | 低槽（image_1） | 高槽（image_2） |
|---|---|---|
| 0x48 u-boot off | 0x00700000 | 0x04700000 |
| 0x4C u-boot len | 0x40000 | 0x40000 |
| 0x50 tphdr off | 0x00800000 | 0x04800000 |
| 0x54 tphdr len | 0x20000 | 0x20000 |
| 0x58 kernel off | 0x00880000 | 0x04880000 |
| 0x5C kernel len | 0x400000 | 0x400000 |
| 0x60 rootfs off | 0x00FC0000 | 0x04FC0000 |
| 0x64 rootfs len | 0xC00000 | 0xC00000 |

一级 u-boot 先验当前 flag 对应的槽；通过则启动；失败则验另一槽，另一槽通过则**自动改写 flag** 并启动它；
两槽都不过才进 failsafe。校验通过后内核 panic/挂载失败**不会**自动回退（这是无 TTL 流程的残余风险）。
详见 `docs/03`。

---

## 4. 镜像修改：从官方 2.0.2 到可刷写的适配单槽镜像

四步，全部可复现：

### 4.1 打 radioScheme 补丁（rootfs）

```bash
sh official-mod/scripts/patch_rootfs202_radio_scheme.sh \
   <官方2.0.2解包>/rootfs.squashfs /tmp/rootfs202_patched.squashfs
```

脚本做两件事：

- 在解包后的 `lib/read_caldata_to_fs.sh` 的
  `local radioScheme=$(cat /proc/cmdline | awk -F 'radioScheme=' '{print $2}')` 后插入
  `[ -z "$radioScheme" ] && radioScheme="IPQ5018,qcn6122"`（2.0.2 内核 cmdline 没有 radioScheme，
  不补会按 qcn9000 处理、不建 qcn6122 校准软链）；
- `mksquashfs -comp xz -b 262144 -Xbcj arm -noappend -all-root -no-xattrs` 重打包，
  再截到 SquashFS `bytes_used` 并用 `0xFF` 补齐 `/tmp/rootfs202_patched.squashfs` 到 12 MiB。

**预期**：`bytes_used=0xbce229`；rootfs 与官方 2.0.2 相比只多这 2 行（其余文件/权限/属主相同）。需要
`squashfs-tools`（`unsquashfs`/`mksquashfs`）。

### 4.2 替换 FIT 中的 3 个 FDT 并重算 hash

```bash
python3 official-mod/scripts/build_slot_202adapted.py \
  --fit202  <官方2.0.2解包>/kernel.fit \
  --fit1018 <官方1.0.18解包>/kernel.fit \
  --rootfs202 /tmp/rootfs202_patched.squashfs \
  --tpl-high <高槽头模板.bin> --tpl-low <低槽头模板.bin> \
  --outdir /tmp/out202
```

- 把 2.0.2 FIT 里的 `fdt@mp03.3`、`fdt@mp03.1`、`fdt@mp02.1` 替换成 1.0.18（A 组，与 scv1 1.0.12 的 DTB
  逐字节相同）的对应 FDT，重算 4 个 image 节点 ×（crc32 + sha1）= 8 个 hash；`kernel@1` 不动。
- 用给定的槽头模板（前 0x20000）拼出 `op_single_{high,low}_2.0.2adapted.bin`，只重算 `+0xa0`。
  模板必须是目标设备 `/dev/mtd13` 的头部（见 §4.3）。
- 依赖 `pip install pyfdt`；输入官方包可用 `tools/firmware_inspect.py` 拆解（见脚本头部默认路径，按本机路径调整）。

**预期**：payload `+0xa0 = fd194b0c6e37df947d7d50f99a2398c8`；FIT `totalsize=0x285e44`；
`bytes_used=0xbce229`。脚本不刷写任何设备。

### 4.3 按目标设备真实槽头重建（必须！）

刷完 1.0.18 后活跃/非活跃槽互换，四台非活跃槽 `/dev/mtd13` 的 u-boot 都是 2023-12 版
`f56b29c93db4192e44c7f0fc462fca5c`；而某些旧模板的 `+0x90` 是 `6a7785105b00d32ebf174f095ea51f32`。
`+0x90` 不匹配会被一级 u-boot 判该槽失败并回退。因此每台设备刷写前都按其当前槽头重建：

```sh
# 设备上只读：取非活跃槽前 0x20000 字节（不写 flash）
dd if=/dev/mtd13 bs=131072 count=1 of=/tmp/mtd13_header_template.bin
# 把该文件拷到 PC（scp / 共享 / nc 均可）
```

```bash
# PC 上：保持 payload 不变，套用设备真实头部并重算 +0xa0；自动调用 verify
python3 tools/rebuild_slot_image.py \
  --source firmware/wta301-2.0.2-adapted/op_single_high_2.0.2adapted.bin \
  --template mtd13_header_template.bin --slot high \
  --out by-node/<node>/op_single_high_2.0.2adapted.bin
```

- `--slot` 必须和模板几何一致；源镜像几何也必须是同一槽位（防止高低槽弄混）。
- 输出会打印 `+0x90`、`+0xa0`、整文件 md5/sha256，并以 `verify_slot_image.py` 校验，必须 `RESULT: PASS`。
- 也可以不重建、直接用 `tools/verify_slot_image.py --image ... --template mtd13_header_template.bin --slot high|low`
  检查（若 `+0x90` 已与你的设备一致且窗口两侧一致，PASS 即可刷；否则必须重建）。
- 校验只比较前 `0xd0` 字节（一级 u-boot 也只读这些；`0xd0..0x20000` 的设备字节会随时间/读取变化，不作严格比较）。

四台实机版哈希（含各自设备的 `0x20000` 头）见 `docs/21`：s `58a11ee9…`、r1 低槽 `e142b35c…`、
r2 `08405471…`、master `cf7fc6fa…`。公开仓库的 `firmware/wta301-2.0.2-adapted/` 是**通用脱敏模板，不能直接刷**：
前 `0xd0` 与 payload 和实机版逐字节一致，`0xd0..0x20000` 置 `0xFF`（不包含设备字节），
MD5 为 high `43381becb2a6959e748e5e8dd33e1fdf`、low `79c8f102e7527d4dd93a2cbadee1d90e`，
两者均 `verify_slot_image.py` PASS。

**已验证**：拿公开模板 + 四台实机各自的 `/dev/mtd13` 前 `0x20000`（可从实机镜像取头复现）跑
`rebuild_slot_image.py`，输出与四台实际刷入的镜像逐字节相同（md5 即上表四个）。因此操作时**一律先用目标设备
自己的 mtd13 头重建，只刷重建后的 `by-node/<node>/...bin`**；若不想重建，也必须先 `verify_slot_image.py`
`PASS` 才允许写（`+0x90` 不一致时直接刷会被一级 u-boot 判槽失败自动回退——不变砖但进不了 2.0.2）。
公开目录里的 `.bin` 仅作为重建源的模板，不是可直接写入的最终镜像。

### 4.4 还停留在 1.0.12 的设备：先升 1.0.18，再升 2.0.2

本文四台实测的 2.0.2 路径起点都是**已刷 1.0.18** 的设备。**1.0.12 设备不要直接刷 2.0.2 模板/镜像**
（种子 overlay 的 dropbear/依赖是在 1.0.18 系统上验证的，1.0.12→2.0.2 直刷未经实机验证）。请走已验证的两步：

**第 1 步：1.0.12 → 1.0.18（四台实测，步骤见 [`docs/15`](15-no-teardown-field-report.md) §3）**

1. 设备上只读预检：`cat /proc/mtd`、`head -c 8 /dev/mtd14 | hexdump -C`（通常 `flag=01`，低槽 1.0.12 活跃）、
   `cat /sys/class/mtd/mtd13/offset`（flag=01 时是 0x4800000 高槽；若是 flag=02 则非活跃槽是低槽）；
   `dmesg | grep -iE 'ubifs.*(error|fail)|read-only'` 应为空。
2. 在设备上读当前非活跃槽头并拷回 PC：

   ```sh
   dd if=/dev/mtd13 bs=131072 count=1 of=/tmp/mtd13_header_template.bin
   ```

   1.0.12 设备的槽头 `+0x90` 通常是 `6a7785105b00d32ebf174f095ea51f32`（2023-02 旧 u-boot），
   **不需要也不应该替换它**；`rebuild_slot_image.py` 会原样保留你模板的 `+0x90`。
3. 拆官方 1.0.18 包（仓库已有 `firmware/WTA301_telecom_v1.1_1.0.18.bin`）并用你自己的槽头拼出 1.0.18 单槽镜像：

   ```bash
   python3 tools/firmware_inspect.py firmware/WTA301_telecom_v1.1_1.0.18.bin --extract /tmp/fw1018
   # 目标槽：flag=01（低槽活跃）→ --slot high（高槽非活跃）；flag=02 → --slot low
   python3 tools/rebuild_slot_image.py \
     --kernel-fit /tmp/fw1018/kernel.fit \
     --rootfs /tmp/fw1018/rootfs.squashfs \
     --template mtd13_header_template.bin --slot high \
     --out by-node/<设备名>/op_single_high_1.0.18.bin
   # 必须输出 RESULT: PASS；记下打印的 md5
   ```

   （1.0.18 官方 rootfs 自身带 `radioScheme`，无需额外补丁；若 1.0.12 设备是高槽活跃 flag=02，改为 `--slot low`，
   切槽时写 `bootflag_01.bin`。）
4. 按 `docs/15` §3 完整执行：把 `official-mod/tools/mtd`、`bootflag_01.bin`、`bootflag_02.bin`、
   `tools/prepare_overlay_1018.sh`（1.0.18 流程的验收用 `tools/post_flash_acceptance.sh`）与刚生成的 1.0.18
   镜像上传到 `/tmp`（一次一个 20 MB 镜像）→ `sh /tmp/prepare_overlay_1018.sh` dry-run → `--apply` →
   把 `/tmp/overlay_backup_*.tar.gz` 传回 PC 保存 → 同值 flag 演练重启（写当前 flag 对应的 bootflag，重启后
   1.0.12… 注意此时仍是 1.0.12，验证 IP/SSH 正常、`confirmed` 不存在）→ 只写 `/dev/mtd13` 并回读 md5 等于
   第 3 步生成的 1.0.18 镜像 md5 → 写新 flag（高槽写 `bootflag_02.bin`，低槽写 `bootflag_01.bin`）→
   等 SSH 恢复后 900 秒内执行 `/usr/local/sbin/wta301-confirm.sh` → 按 `docs/17` 验收（`BUILD_DATE=230608`、
   内核 `Thu Jun 8 18:23:11 CST 2023`、flag 新槽、caldata/NSS/Wi-Fi/Mesh）→ 二次冷重启复验。
5. `docs/15` §3 里列出的 1.0.18 镜像哈希是当时四台各自的逐台文件；**你自己的设备用第 3 步生成的镜像，
   以该步打印的 md5 为准**（回读必须与它一致）。

**第 2 步：1.0.18 → 2.0.2 适配版**

完成 1.0.18 验收后，重新执行 §4.3（重新读一次 `/dev/mtd13` 头——此时非活跃槽 u-boot 已换成
`f56b29c9…`，必须取新头重建 `op_single_high/low_2.0.2adapted.bin`），再按 §5（flag=01 高槽流程，原 s/r2/master）
或 §6（flag=02 低槽变体，原 r1）刷 2.0.2 并验收。

> 不要跳过 1.0.18：1.0.12 没有经过本仓库验证的 2.0.2 种子 overlay 路径；任何“1.0.12 直接写 2.0.2 槽”的做法
> 都属于未验证操作，后果自负。

---

## 5. 标准单台刷写流程（高槽目标；原 flag=01 的 s/r2/master 用此流程）

约定：`NODE_IP` 为设备 IP，`PC_IP` 为 Mac/PC 的局域网 IP，`<root密码>` 为设备 root 口令（不入库）；
**起点是已运行 1.0.18 的设备**（还在 1.0.12 请先按 §4.4 升级到 1.0.18）。
设备 SSH 用 root + 口令；所有命令除特别说明外**先确认只读或按提示执行**。

### Stage A：只读全量备份（先备份、再谈写）

设备上（`/tmp` 是 tmpfs，注意内存，60 MB 级可用）：

```sh
mkdir -p /tmp/bk
for p in 0 1 2 3 4 14 16; do dd if=/dev/mtd$p of=/tmp/bk/mtd$p.bin bs=65536 2>/dev/null; done
cp /proc/mtd /tmp/bk/proc_mtd.txt
dd if=/dev/mtd13 bs=131072 count=1 of=/tmp/bk/mtd13_header_template.bin 2>/dev/null
# 备份当前有效 overlay；若旧备份目录有坏节点（见 §7），用 BusyBox 的 -X 排除它：
printf 'wta301-1012-backup\n' > /tmp/excl.txt
tar -czf /tmp/overlay_pre_trial.tar.gz -X /tmp/excl.txt -C /tmp/overlay/root .   # 正常设备可去掉 -X
md5sum /tmp/bk/* /tmp/overlay_pre_trial.tar.gz
tar -czf /tmp/stageA_backup.tar.gz -C /tmp bk overlay_pre_trial.tar.gz
md5sum /tmp/stageA_backup.tar.gz
```

PC 上先起接收（`tools/recv_overlay_backup.py` 会打印 size 和 md5）：

```bash
python3 tools/recv_overlay_backup.py backup/stageA-<node>-backup.tar.gz 19001
```

设备上发送并清理：

```sh
nc ${PC_IP} 19001 < /tmp/stageA_backup.tar.gz
rm -rf /tmp/bk /tmp/overlay_pre_trial.tar.gz /tmp/stageA_backup.tar.gz
```

核对 PC 收到的 md5 与设备打印一致；把备份与日志存到设备外（私有存储）。

### Stage B：上传最小工具与单镜像，PC 侧校验，dry-run

PC 上把 `tools/`、`official-mod/tools/` 与 `trial202` 资产放到同一 HTTP 目录（例如 `/tmp/wta301-http`，
目录里放 `mtd`、`bootflag_01.bin`、`bootflag_02.bin`、`prepare_overlay_1018.sh`、
`post_trial_acceptance_202.sh`、按 §4.3 生成的 `slot.bin`）：

```bash
cd /tmp/wta301-http && python3 -m http.server 8099 --bind 0.0.0.0
```

设备上（`MemAvailable` 应在 40 MB 以上；**一次只往 /tmp 放一个 20 MB 镜像**，两个同时放会内存吃紧）：

```sh
grep -E 'MemAvailable|MemFree' /proc/meminfo
cd /tmp
wget -q -O /tmp/mtd http://${PC_IP}:8099/mtd
wget -q -O /tmp/bootflag_01.bin http://${PC_IP}:8099/bootflag_01.bin
wget -q -O /tmp/bootflag_02.bin http://${PC_IP}:8099/bootflag_02.bin
wget -q -O /tmp/prepare_overlay_1018.sh http://${PC_IP}:8099/prepare_overlay_1018.sh
wget -q -O /tmp/post_trial_acceptance_202.sh http://${PC_IP}:8099/post_trial_acceptance_202.sh
wget -q -O /tmp/slot.bin http://${PC_IP}:8099/slot.bin
chmod 755 /tmp/mtd /tmp/prepare_overlay_1018.sh
md5sum /tmp/mtd /tmp/bootflag_01.bin /tmp/bootflag_02.bin /tmp/prepare_overlay_1018.sh /tmp/post_trial_acceptance_202.sh /tmp/slot.bin
head -c 8 /dev/mtd14 | hexdump -C
cat /sys/class/mtd/mtd13/offset; echo
sh /tmp/prepare_overlay_1018.sh        # dry-run，不改任何东西；必须无 ERROR
```

已知 md5：`mtd c127ccf259c31dfa3995d7e0c5b9402a`、`bootflag_01 4b0bdac350d8c5009d9ff42f98685b07`、
`bootflag_02 736b1e17d628e1dbdf64e1c19157c477`、`prepare_overlay_1018 46d45253503df25666094d7e1e47dee4`、
`post_trial_acceptance_202 7946499442cc4c5898676bb11fc52906`。

PC 上校验槽镜像（用当前设备 mtd13 头文件，见 §4.3），必须 `RESULT: PASS`；否则停止。

### Stage C：种子 overlay、备份旧 overlay、同值 flag 演练

```sh
sh /tmp/prepare_overlay_1018.sh --apply > /tmp/apply.log 2>&1
cat /tmp/apply.log                       # 必须 APPLIED OK
```

它会：读取当前 flag 自动定 `OLD_FLAG`/`NEW_FLAG`；把 `/tmp/overlay/root` 打成
`/tmp/overlay_backup_<ts>.tar.gz`；把旧条目隔离到 `wta301-1012-backup/<ts>/`；写入种子
（`etc/passwd`、`shadow`、`group`、`profile`、dropbear 及 init/rc/keys、`usr/local/sbin/mtd`、
`etc/wta301-trial/{config,bootflag_old.bin}`、看门狗脚本、`wta301-confirm.sh`、`rollback-now.sh` 等）。
`config` 里 `TIMEOUT=900`。

把 overlay 备份 tar 传回 PC（另开端口或复用 19001，PC 上 `recv_overlay_backup.py`）：

```sh
TAR=$(ls -t /tmp/overlay_backup_*.tar.gz | head -n 1)
md5sum "$TAR"; nc ${PC_IP} 19001 < "$TAR"
```

**核对**：`md5sum /tmp/overlay/root/etc/wta301-trial/bootflag_old.bin` 应为当前 flag 的 bootflag
（旧 flag）；`test -e /tmp/overlay/root/etc/wta301-trial/confirmed` 应**不存在**；
`ls /tmp/overlay/root/etc/rc.d` 应有 `S60dropbear`、`S99wta301-trial-rollback`。

同值 flag 演练（当前 flag=01 就写 `bootflag_01.bin`；flag=02 就写 `bootflag_02.bin`）：

```sh
/tmp/mtd -f -e /dev/mtd14 write /tmp/bootflag_01.bin /dev/mtd14
head -c 8 /dev/mtd14 | hexdump -C
sync; reboot
```

等待 22 恢复后登录验证：`uname` 仍为 1.0.18（`Thu Jun 8 18:23:11 CST 2023` 或 `BUILD_DATE=230608`）、
flag 不变、`/etc/wta301-trial/config` 正确、`confirmed` 仍不存在、IP/SSH 正常、`dmesg` 无
`ubifs.*error|read-only`。**等系统稳定（至少 60 秒）再进入 Stage D**（r2/master 的教训）。

### Stage D：写非活跃槽并回读

演练重启会清空 `/tmp`：重新上传 `mtd`、`bootflag_02.bin`（低槽变体则 `bootflag_01.bin`）、
`post_trial_acceptance_202.sh`、目标槽镜像 `slot.bin`；重新读 `dd if=/dev/mtd13 bs=1 count=208` 的
`0xd0` 头部做一次 PC 侧 `verify_slot_image.py`，确认仍 `RESULT: PASS`。

```sh
date
/tmp/mtd -f -e /dev/mtd13 write /tmp/slot.bin /dev/mtd13 > /tmp/mtd13_write.log 2>&1
echo WRITE_RC=$?
sync
dd if=/dev/mtd13 bs=65536 count=316 2>/dev/null | md5sum
# 必须等于 slot.bin 的 md5（按 §4.3 生成的逐台镜像 md5），不一致立即停止，不写 flag！
head -c 8 /dev/mtd14 | hexdump -C     # 仍应为旧 flag
```

### Stage E：切 flag、900 秒内确认、验收、二次冷重启

flag=01 设备（写高槽 2.0.2）：写 `bootflag_02.bin`；flag=02 设备（写低槽 2.0.2）：写 `bootflag_01.bin`。

```sh
/tmp/mtd -f -e /dev/mtd14 write /tmp/bootflag_02.bin /dev/mtd14
head -c 16 /dev/mtd14 | hexdump -C
sync; reboot
```

等 SSH 22 恢复（历史上 40–70 秒；若 100 秒仍只有 23/80，见 §7）后立刻：

```sh
id; uname -a; grep BUILD_DATE /etc/build_info.conf | head -1
/usr/local/sbin/wta301-confirm.sh
cat /etc/wta301-trial/confirmed
head -c 8 /dev/mtd14 | hexdump -C
cat /proc/device-tree/model; echo
ip addr show br-lan | grep 'inet '
ls -l /lib/firmware/qcn6122/caldata_1.bin
lsmod | grep -E '^(ecm|qca_mcs|qca_nss_pppoe|qca_nss_drv|qca_nss_dp|rtl8367sc_gsw|qca_ssdk)'
iw dev | grep -E 'channel ' | sort -u
ubus call ctcapd.wifi.mesh get
ubus call ctcapd.wifi.mesh topo | head -c 1500; echo
ping -c 1 -W 2 $(ip route | awk '/^default/{print $3; exit}')
ping -c 1 -W 2 223.5.5.5
dmesg | grep -iE 'panic|call trace|oom|ubifs.*(error|fail)'
```

再上传并运行验收采集脚本（只读；脚本里 `wget -S` 在 BusyBox 不受支持，Web 项报错可忽略）：

```sh
wget -q -O /tmp/post_trial_acceptance_202.sh http://${PC_IP}:8099/post_trial_acceptance_202.sh
sh /tmp/post_trial_acceptance_202.sh
```

**预期**：`BUILD_DATE=241204`；`uname` 含 `Wed Dec 4 18:00:10 CST 2024`；flag 为新槽；
`confirmed` 存在；`/proc/device-tree/model` 含 `AP-MP03.1`；`caldata_1.bin -> /tmp/qcn6122/caldata_1.bin`；
7 个 NSS 模块全部在；2.4G 40 MHz、5G 160 MHz；Mesh `status=yes`；网关与外网 ping 通；
dmesg 无 panic/UBIFS 错误。

等 30–60 秒系统稳定（Mesh/WiFi/外网就绪）后做**二次冷重启**：

```sh
sync; reboot
```

恢复后再按上面命令核对一次（版本、flag、`confirmed`、IP、SSH、caldata、NSS、WiFi、Mesh、外网、dmesg），
日志保存为 `acceptance1.log` / `acceptance2.log` 并上传到设备外（如私有 OpenList）。

### Stage F：回滚准备

- 失败时先用 `/usr/local/sbin/wta301-rollback-now.sh`（写回旧 flag、调用 `restore-old.sh` 恢复旧 overlay、重启）。
- 900 秒内未执行 `wta301-confirm.sh` 且系统能进入用户态时，看门狗会自动写旧 flag 并恢复旧 overlay。
  **内核 panic / overlay 挂载失败时看门狗不会运行**，这是无 TTL 流程的唯一兜底缺口（TTL 见 docs/12）。
- 1.0.12 恢复单槽镜像（`op_single_{high,low}_1.0.12restore.bin`）可按 §4.3 同样用 `rebuild_slot_image.py`
  以目标设备当前槽头重建，再写入非活跃槽（payload `7f8499219e4133982c8975f7c9fdce41`）。

---

## 6. 低槽变体（原 flag=02 的设备，如 r1）

r1 原为高槽 1.0.18 活跃（`flag=02`），因此本轮刷**低槽** `/dev/mtd13`（off 0x800000）、切 `flag=01`：

- 镜像用 `op_single_low_2.0.2adapted.bin`（按 §4.3 用 r1 自己的 mtd13 头重建；实机镜像 md5 `e142b35c422eaf7f8185aa71b5652088`）。
- **合并/避免老化**：若预检发现 overlay 的旧隔离目录已有坏节点（`dmesg` 出现
  `dead directory entry`/`bad node type`，或读 `wta301-1012-backup/...` 报 `Invalid argument`），
  **不要再跑第二次 `prepare_overlay_1018.sh --apply`**。复用第一次已建好的种子（`rc.d` 已有
  `S60dropbear`/看门狗、`confirmed` 存在），只做最小写入：

  ```sh
  printf 'OLD_FLAG=02\nNEW_FLAG=01\nTIMEOUT=900\nBACKUP_TS=<当前种子原 BACKUP_TS>\n' \
      > /tmp/overlay/root/etc/wta301-trial/config
  # 先在当前 (flag=02) 写同值 bootflag_02 演练重启，确认 UBIFS 恢复 rw、touch 测试通过
  sync
  ```

  （`BACKUP_TS` 保持不变，使 `restore-old.sh` 能找到原隔离目录。）
- 写低槽并回读 md5 一致 → 写 `bootflag_01.bin` 切到低槽（flag=01）→ 22 恢复后立即确认；
  进入 2.0.2 后把 `/etc/wta301-trial/bootflag_old.bin` 更新为 `bootflag_02.bin`
  （md5 `736b1e17d628e1dbdf64e1c19157c477`），使手动回滚正确指向高槽 1.0.18。
- 二次冷重启验收同 §5 Stage E。

---

## 7. 首次进入 2.0.2 后 SSH 没起来：overlay UBIFS 损坏的诊断与修复

### 7.1 现象与根因

- 2.0.2 启动后能 ping 通、80/443 开、23 开，但 **22 没开**；没有 `/etc/wta301-trial`；
- 通过临时 shell 看 `dmesg | grep -i ubifs`：
  `recovery needed` → `ubifs_read_node: bad node type (255 but expected 0)`（r2）或
  `ubifs_replay_journal: no UBIFS nodes found at the log head LEB 5:0, possibly corrupted`（master），
  `ubi0_0` 只读或挂载失败，2.0.2 退回 `tmpfs` 根，种子 overlay 不生效；
- 根因与 1.0.18 下对 overlay 做第二次 `--apply`（备份、隔离旧 overlay、复制种子的大量写入）后
  很快切槽重启有关：UBIFS 恢复遇到坏节点。s 只做过一次 apply，成功；r1 用最小写入规避。

### 7.2 先拿到 2.0.2 fallback 的临时 root shell

SSH 不可用，用 §8 的 `tools/mac_elink_bootstrap.sh`（macOS 本机）等设备 `elinkclt` 重连并下发
`telnetd -l /bin/sh -p 2323`。2323 开放后，用 `nc`/telnet 客户端或
`/Users/pico/wta301-root-ssh-kit/scripts/telnet_exec.py` 执行命令。临时 shell 里 `/dev` 为空、
`/tmp` 只读，所以先挂 tmpfs（修复脚本会自己处理）。

### 7.3 生成种子 overlay（PC 上）

```bash
# 用节点自己的 overlay 备份（apply 时打的那个 tar，含原种子和隔离目录）
python3 tools/build_seed_overlay.py \
  --src  backup/overlay_backup_<node>.tar.gz \
  --out  seed-<node>-overlay.tar.gz \
  --old-flag 01 --new-flag 02 --backup-ts <与设备种子一致的 BACKUP_TS> \
  --bootflag-old official-mod/tools/bootflag_01.bin
```

- 脚本排除 `wta301-1012-backup/`、`._*`、`.DS_Store`；重写 `etc/wta301-trial/config`、
  写入 `confirmed`；可选替换 `bootflag_old.bin`；校验表层必需文件齐全；输出 GNU tar 格式，
  BusyBox tar 解压不会有 pax 警告；打印 md5/sha256。
- 把 `seed-<node>-overlay.tar.gz` 放到 PC 的 HTTP 目录（8099）。

### 7.4 在设备 2323 shell 中重建 `ubi0_0` 并写回种子

上传修复脚本并执行（`<seed-md5>` 用上一步输出）：

```sh
wget -q -O /tmp/repair_overlay_ubi.sh http://${PC_IP}:8099/repair_overlay_ubi.sh
sh /tmp/repair_overlay_ubi.sh http://${PC_IP}:8099/seed-<node>-overlay.tar.gz <seed-md5>
```

脚本步骤（只动 `ubi0_0`/mtd7，绝不碰其它 mtd）：

1. `mount -t tmpfs tmpfs /tmp`、`/dev`，`mknod` 出 `ubi_ctrl 10:59`、`ubi0 244:0`、`ubi0_0 244:1`、
   `mtd7 90:14`、`mtd14 90:28`、`null/zero/console`（BusyBox 环境；先创建 `/dev/null` 再做重定向）；
2. `umount /proc/1/root/tmp/overlay`（解除 PID 1 对只读 UBIFS 的占用；r2 曾因此 `ubirmvol` 报 busy）
   和 `umount /tmp/overlay`；
3. `ubirmvol /dev/ubi0 -n 0`（失败则 `ubidetach -d 0 /dev/ubi_ctrl` + `ubiattach -m 7 /dev/ubi_ctrl` 再删）；
4. `ubimkvol /dev/ubi0 -n 0 -N 0 -s 20570112 -t dynamic`（BusyBox 1.19 的 `ubimkvol` 没有 `-m`）；
5. `mount -t ubifs ubi0_0 /tmp/overlay`（空卷自动格式化 UBIFS），建 `root/`、`work/`；
6. `wget` 种子（或预置 `SEED_LOCAL=/tmp/seed-overlay.tar.gz`）→ md5 校验 → 解压到 `/tmp/overlay/root`
   → `chown` → `sync` → 打印 `config`；
7. `umount /tmp/overlay && sync`，打印当前 `flag`，输出 `REPAIR_OK`。

看到 `REPAIR_OK` 后：`sync; reboot`。重启后 22 应恢复；SSH 登录执行
`/usr/local/sbin/wta301-confirm.sh`，按 §5 Stage E 验收并做二次冷重启。

> 若 `ubirmvol` 仍报 busy，检查 `/proc/1/mountinfo | grep ubi` 确认 `/tmp/overlay` 挂载点，
> 用 `/proc/1/root/tmp/overlay` 路径卸载；`ubidetach` 的 BusyBox 语法是
> `ubidetach -d <UBI_NUM> /dev/ubi_ctrl`。
> 重建后该节点 1.0.18 旧 overlay 数据不在设备上，仅保留在 `overlay_backup_<node>.tar.gz` 中；
> 回滚到 1.0.18 仍能用种子里的 dropbear/密码/网络登录，但旧配置需从备份手工恢复。

---

## 8. macOS 本机 e-Link 引导（只在本机、只单播目标，不碰路由器）

**不要**再使用早期在 helper 路由器上做 ARP 中转/iptables 的方案：它曾干扰整个局域网，已弃用。
统一用 `tools/mac_elink_bootstrap.sh`：

```bash
# Mac 终端；需要本机管理员密码；Py3 + scapy
sudo bash tools/mac_elink_bootstrap.sh --target <NODE_IP>
# 可选：--iface en0 --port 32768 --telnet-port 2323 --http-port 8099 --duration 1800
```

原理（全部在本机完成，`--iface` 默认 en0）：

1. 自动获取本机 IP/MAC、默认网关及其真实 MAC、目标 MAC（`arp -n` 规范化）；
2. 用 scapy 每隔 1 秒向**目标单独单播** ARP 应答（`psrc=网关, hwsrc=本机 MAC`），仅改目标的网关 ARP 缓存，
   不发广播、不改其它设备、不改任何路由器配置；
3. `sysctl net.inet.ip.forwarding=1`，并加载 pf 规则
   `rdr pass on en0 inet proto tcp from <target> to any port 32768 -> <本机IP> port 32768` + `pass all`，
   让目标的 elinkclt（2.0.2 fallback 连目的端口 32768）到本机 `tools/elink_srv.py`，其余流量经本机转发给真实网关；
4. 本机临时 HTTP（默认 8099）提供 `x`，e-Link 收到 `dev_reg` 后向设备下发
   `ubus_call ctcapd.appd install`，URL 载荷为
   `http://<本机IP>:8099/x;(/bin/busybox telnetd -l /bin/sh -p 2323 >/dev/null 2>&1 &);`
   ——设备端把分号后的部分当 shell 命令执行，于是 2323 开 root shell（这是突破口，务必只用于自己的设备）；
5. 主循环增量打印 e-Link 日志；检测到目标 **22 开放**（修复并重启成功）、`Ctrl-C` 或超时后
   trap 清理：停 ARP 后 5 次发**真实网关 MAC** 的 ARP 恢复目标缓存、恢复 pf 原规则/启用状态、
   还原 forwarding、停 e-Link/HTTP/ARP 进程、删临时目录。

耗时：目标的 elinkclt 重连约 1–10 分钟（原厂 2.0.2 约 8–9 分钟一次）。
看到日志 `dev_reg` 后，另一终端 `nc -z <NODE_IP> 2323` 应通，然后按 §7 在 2323 中修复；
设备修复重启、22 恢复后脚本自动清理退出。

清理后自查（Mac 上）：

```bash
sysctl -n net.inet.ip.forwarding          # 应为 0（或运行前原值）
lsof -nP -iTCP:32768 -sTCP:LISTEN         # 应无输出
lsof -nP -iTCP:8099 -sTCP:LISTEN          # 只应有你自己明确留下的服务
ps aux | grep -E 'elink_srv|mac_elink|wta301-elink' | grep -v grep   # 应无
```

---

## 9. 验收清单（两次冷重启后都核对）

| 项 | 预期 |
|---|---|
| `uname -a` | `4.4.60 #1 SMP PREEMPT Wed Dec 4 18:00:10 CST 2024 armv7l` |
| `/etc/build_info.conf` | `BUILD_DATE = 241204` |
| `/proc/device-tree/model` | `Qualcomm Technologies, Inc. IPQ5018/AP-MP03.1` |
| `head -c 8 /dev/mtd14` | `55 aa 42 46 00 00 00 01` 或 `…02`（与所选槽一致） |
| `/etc/wta301-trial/confirmed` | 存在并在二次重启后保留 |
| `/etc/wta301-trial/config` | `OLD_FLAG`/`NEW_FLAG` 与槽位对应 |
| `ip addr show br-lan` | 原 IP 不变（掩码 /24） |
| `/lib/firmware/qcn6122/caldata_1.bin` | 软链到 `/tmp/qcn6122/caldata_1.bin`（补丁生效） |
| `lsmod` | `ecm/qca_mcs/qca_nss_pppoe/qca_nss_drv/qca_nss_dp/rtl8367sc_gsw/qca_ssdk` 7 项 |
| `iw dev` | 2.4G 40 MHz、5G 160 MHz |
| `ubus call ctcapd.wifi.mesh get` | 角色正确、`status=yes`、`roaming=yes` |
| `ubus call ctcapd.wifi.mesh topo` | 稳定后有 backhaul/STA 在线 |
| ping 网关与 `223.5.5.5` | 均通 |
| `dmesg` | 无 `panic`/`call trace`/`OOM`/`ubifs.*error|fail` |
| 二次 `sync; reboot` | 以上全部保持 |

---

## 10. 回滚与恢复

- **系统能进用户态**：`/usr/local/sbin/wta301-rollback-now.sh`（写旧 flag + `restore-old.sh` 恢复旧 overlay + 重启）。
  900 秒未确认且系统能进用户态：看门狗自动做同样的事。
- **完全进不了用户态**（两槽都失败）：TTL 进原厂 U-Boot 改 flag/恢复（见 `docs/12`）。这是无拆机流程的最终兜底。
- **已进 2.0.2 但想换回 1.0.18 槽**：从 1.0.12 恢复镜像或本机 1.0.18 备份重建槽镜像（§4.3）后，
  写 `/dev/mtd13`+对应 flag（注意：r2/master 的 `ubi0_0` 已重建为种子 overlay，旧 1.0.18 overlay 只在备份里）。
- **旧 overlay 隔离目录含坏节点**：不要直接 `tar -czf /tmp/overlay/... -C /tmp/overlay/root .`（会读坏目录
  并可能触发 UBIFS 只读）；用 `-X` 排除列表或按 §7.3 重新构建种子。

---

## 11. 本轮踩坑与经验（务必读）

1. **不要在旧槽反复 `--apply`**：r2 与 master 都在 1.0.18 下做过两次 apply，随后切到 2.0.2 时 overlay UBIFS
   无法恢复（坏节点/日志头损坏），SSH 未起。s 只做一次 apply 成功；r1 第二次直接跳过 apply、仅写 62B 配置，
   成功。能用第一次种子就不要再写；必须重做时先备份、清理隔离目录并留足空间/等待 UBIFS 稳定。
2. **切槽前确认原系统健康**：`dmesg | grep -iE 'ubifs.*(error|fail)|read-only'` 必须为空；
   `grep ' /tmp/overlay ' /proc/mounts` 为 rw；`touch /tmp/overlay/root/_wtest && rm ...` 通过。
3. **不要同时往 `/tmp` 放多个 20 MB 镜像**：WTA301 `/tmp` 是内存盘，内存吃紧曾导致自行重启（无 flash 写入）。
   一次一个镜像，检查 `MemAvailable`。
4. **不要在共享路由器上做 ARP 中转/毒化**：r2 早期方案（helper 路由器上的 iptables + arping + arp_ignore +
   网关别名）影响了局域网，已废弃。需要本机引导时只用 `tools/mac_elink_bootstrap.sh`：只单播目标、
   本机转发、自动恢复；结束时自查 `forwarding=0` 和监听端口。
5. **e-Link 模拟器/2323 shell 只用于自己的设备**，用完立即清理临时规则。
6. **发布镜像要脱敏**：每台 `/dev/mtd13` 的 `0xd0..0x20000` 可能含设备相关旧数据；仓库的分发版把该段置 `0xFF`，
   只保留通用的前 `0xd0` 与 payload；实机逐台镜像与备份只放私有存储。镜像内无口令/token/MAC/SN（官方 rootfs
   自带的默认 hash 是公开固件内容）。
7. **`verify_slot_image.py` 只比前 `0xd0`**（一级 u-boot 实际读取范围）；模板是设备 `/dev/mtd13` 前 `0x20000`
   （用 `dd bs=131072 count=1`）。
8. **r1 低槽变体**：确认是写 `op_single_low_*` + 切 `flag=01`，并在进入 2.0.2 后把种子
   `bootflag_old.bin` 更新为 `bootflag_02.bin`。

---

## 12. 常见问题

- **`mtd` 工具从哪来？** `official-mod/tools/mtd`（用 `chmod 755 /tmp/mtd`）。只写 `/dev/mtd13`/`/dev/mtd14`，
  禁止用 `dd of=/dev/mtd*`。
- **校验在哪里跑？** PC。设备原厂 rootfs 无 python3；`verify_slot_image.py`、`rebuild_slot_image.py`、
  `build_seed_overlay.py` 都在 PC 运行。
- **`verify` 报 `+0x90 ... != template +0x90`？** 你的设备非活跃槽 u-boot 与分发版模板不同；用 §4.3
  `rebuild_slot_image.py` 以你设备 mtd13 头重建后再刷。
- **`prepare_overlay_1018.sh --apply` 报 `tar backup failed`/读坏文件？** 旧隔离目录有坏节点；按 §6/§7 最小写入
  或跳过读取（`-X` 排除）；必要时重建 `ubi0_0`。
- **2.0.2 起来了但没有 SSH，只有 23/80？** 看 §7：99% 是 overlay UBIFS 损坏导致种子未生效；走本机 e-Link 引导 +
  `repair_overlay_ubi.sh`，不要盲目写 flag/重启回滚（watchdog 在该状态下也不会运行）。
- **修好后 `ping 外网` 不通？** 刚启动 40–60 秒内网络服务/Mesh 尚未就绪，等 30–60 秒再看；若 Mesh 状态
  `Command failed: Not found` 也是过早，等服务起来。
