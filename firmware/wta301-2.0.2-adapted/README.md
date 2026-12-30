# WTA301scv1 2.0.2 适配版单槽镜像（2026-12-30，四台实机验证）

> ## ⚠️ 不要直接刷本目录里的 `.bin`！
>
> 本目录是**脱敏通用模板**（`0xd0..0x20000` 的设备槽头尾部已置 `0xFF`），**不是**四台实机刷入的逐字节文件。
> 四台实机刷入的是按各自 `/dev/mtd13` 前 `0x20000` 重建的镜像（只存私有备份，哈希见 `docs/21`）。
>
> **刷前必须在 PC 上做以下之一：**
> 1. 用目标设备自己的槽头重建（推荐）：
>
>    ```bash
>    # 设备上只读：dd if=/dev/mtd13 bs=131072 count=1 of=/tmp/mtd13_header_template.bin，拷回 PC
>    python3 tools/rebuild_slot_image.py \
>      --source firmware/wta301-2.0.2-adapted/op_single_high_2.0.2adapted.bin \
>      --template mtd13_header_template.bin --slot high \
>      --out by-node/<node>/op_single_high_2.0.2adapted.bin
>    # 必须 RESULT: PASS；只刷这个重建后的文件
>    ```
>
> 2. 或者至少先跑 `verify_slot_image.py --image <模板> --template <设备mtd13头> --slot high|low`，
>    必须 `RESULT: PASS` 才能刷；`+0x90` 不一致就一定要用上面的 `rebuild_slot_image.py`。
>
> **已验证**：用本目录模板 + 各台实机 `/dev/mtd13` 前 `0x20000` 重建，输出与四台实际刷入的镜像
> **逐字节完全相同**：s `58a11ee90896c0c1bf5c68229e72d896`、r2 `08405471abf656828a95f2dd999fd9ef`、
> master `cf7fc6faaabb5962c7ca119b120d153a`、r1 `e142b35c422eaf7f8185aa71b5652088`。
>
> 如果你的设备非活跃槽 u-boot 不是 `f56b29c9…`（比如还停在 1.0.12 的旧槽），直接刷本模板会被一级 u-boot
> 判槽失败并自动回退到原槽（不会变砖，但进不了 2.0.2）；请务必先重建/校验再刷。

本目录是社区/个人研究产物，**仅供本人名下 WTA301scv1 设备使用**。刷写有风险，
按 [`../../docs/24-trial202-complete-guide.md`](../../docs/24-trial202-complete-guide.md) 逐项校验后再操作。

## 文件

| 文件 | 槽位 | 大小 | MD5 | SHA-256 |
|---|---|---|---|---|
| `op_single_high_2.0.2adapted.bin` | 高槽（`image_2`，flag=02，0x4800000） | 20,709,376 | `43381becb2a6959e748e5e8dd33e1fdf` | `86218cb43c20e570d3be68a83f8fd7090e3bff87008ea3cc7fce26e3ed8fab3d` |
| `op_single_low_2.0.2adapted.bin` | 低槽（`image_1`，flag=01，0x800000） | 20,709,376 | `79c8f102e7527d4dd93a2cbadee1d90e` | `bd5f3f4b97d931c4d547ccd568c3294502eadf2bad288e4f5ff879c91da47899` |

共同字段（前 0xd0 字节内的关键值）：

- `+0x00..+0x07` tphdr magic `0000010055aa9dd1`
- `+0x90..+0x9f` u-boot md5：`f56b29c93db4192e44c7f0fc462fca5c`（2023-12 版，四台刷完 1.0.18 后的非活跃槽 u-boot）
- `+0xa0..+0xaf` payload md5：`fd194b0c6e37df947d7d50f99a2398c8`
  （= md5(kernel 4 MiB ‖ rootfs 12 MiB)）
- 镜像布局：`tphdr 0x20000` + 0xFF 填充到 `0x80000` + `kernel FIT 0x400000` + 0xFF 填充到 `0x7C0000`
  + `rootfs 0xC00000`，总长 `0x13C0000`。
- FIT totalsize `0x285e44`；rootfs SquashFS `bytes_used=0xbce229`（余 209,743 B）。

## 改了什么（相对官方 2.0.2 包 `wta301e3tymesh3v1_2.0.2.bin`）

官方 2.0.2 是 **B 组**设备树（`WTA301v1`），与 WTA301scv1（A 组）的 MP03.1 板级 GPIO/PHY/board_id 不匹配。
适配版做了两处内容修改，其余保持官方 2.0.2 原样：

1. **FIT 设备树替换**：kernel FIT 内 `fdt@mp03.3`、`fdt@mp03.1`、`fdt@mp02.1` 三个 FDT 换成 1.0.18（A 组，
   与 scv1 1.0.12 的 DTB 逐字节相同）的对应 FDT，并重算 FIT 内 4 个 image 节点 × 2 种算法共 8 个 hash
   （crc32 + sha1）；`kernel@1` 本身逐字节不动。
   脚本：`official-mod/scripts/build_slot_202adapted.py`（需 `pyfdt`）。
2. **rootfs 校准补丁**：2.0.2 内核 cmdline 没有 `radioScheme=IPQ5018,qcn6122`，`lib/read_caldata_to_fs.sh`
   在 `ap-mp03.1)` 分支空值会按 qcn9000 处理、不建立 qcn6122 校准软链。在该脚本中加：
   `[ -z "$radioScheme" ] && radioScheme="IPQ5018,qcn6122"`，
   用 `mksquashfs -comp xz -b 262144 -Xbcj arm -all-root -no-xattrs` 重打包并截到 `bytes_used`
   再以 0xFF 补足 12 MiB。
   脚本：`official-mod/scripts/patch_rootfs202_radio_scheme.sh`。
   结果：`lib/read_caldata_to_fs.sh` 多 2 行，rootfs 其余文件/权限/属主与官方 2.0.2 一致；
   实测 `/lib/firmware/qcn6122/caldata_1.bin -> /tmp/qcn6122/caldata_1.bin` 生效。

适配后的 payload（kernel+rootfs）是四台通用的，与设备无关；**设备相关的只是单槽头**：
一级 u-boot 校验槽头 `+0x90`（目标槽 u-boot md5）与 `+0xa0`（payload md5）。
构建单槽镜像时用目标设备 `/dev/mtd13` 前 `0x20000` 字节做模板，仅重算 `+0x90`/`+0xa0` 之外不改（`+0x90` 来自模板，`+0xa0` 按 payload 计算）。

## 本目录“通用脱敏版”与实机版的关系

- 四台实机 2026-12-30 刷写用的是**按各台自己 `/dev/mtd13` 前 `0x20000` 重建**的镜像（于 OpenList 私有备份），
  其哈希见 [`../../docs/21-trial202-header-fix.md`](../../docs/21-trial202-header-fix.md)（如 s 高槽 `58a11ee9…`、
  r1 低槽 `e142b35c…`、r2 高槽 `08405471…`、master 高槽 `cf7fc6fa…`）。
- 各台 `/dev/mtd13` 的 `0xd0..0x20000` 区段含设备相关的旧数据/垃圾，且各台不同；本目录**不公开这些设备字节**：
  把该区段统一置为 `0xFF`，前 `0xd0` 与 payload 与实机版本逐字节一致（`verify_slot_image.py` 只比对前 `0xd0`）。
  因此本目录镜像的整文件 MD5 与实机版不同（见上表），但校验字段相同。
- 如果目标设备的非活跃槽 u-boot md5 也是 `f56b29c9…`、槽位几何相同，通用版可直接通过校验；
  否则必须用 `tools/rebuild_slot_image.py` 按目标设备自己的槽头重建。

## 刷写前必做的校验（PC 上执行；原厂 rootfs 没有 python3）

1. 在目标设备上只读取出非活跃槽头部（**不写 flash**）：

   ```sh
   dd if=/dev/mtd13 bs=131072 count=1 of=/tmp/mtd13_header_template.bin
   ```

   把 `/tmp/mtd13_header_template.bin` 拷回 PC。
2. 用镜像校验工具对照目标设备头部：

   ```bash
   python3 tools/verify_slot_image.py \
       --image firmware/wta301-2.0.2-adapted/op_single_high_2.0.2adapted.bin \
       --template mtd13_header_template.bin --slot high
   # 最后一行必须为 RESULT: PASS
   ```

   若 `+0x90` 与模板不一致（`FAIL: image +0x90 ... != target-slot template +0x90 ...`），
   说明目标设备非活跃槽 u-boot 与本通用版不同，必须按设备真实头部重建：

   ```bash
   python3 tools/rebuild_slot_image.py \
       --source firmware/wta301-2.0.2-adapted/op_single_high_2.0.2adapted.bin \
       --template mtd13_header_template.bin --slot high \
       --out by-node/<node>/op_single_high_2.0.2adapted.bin
   ```

   重建输出会再自动调用 `verify_slot_image.py`，必须 `RESULT: PASS`。
3. 选择与目标设备**非活跃槽**匹配的槽位镜像与切槽 flag：

   | 当前活跃槽 | flag | 写入的非活跃槽 | 使用镜像 | 切槽后 flag |
   |---|---|---|---|---|
   | 低槽（`flag=01`） | 01 | 高槽 `/dev/mtd13`（off 0x4800000） | `high` | 02（`bootflag_02.bin`） |
   | 高槽（`flag=02`） | 02 | 低槽 `/dev/mtd13`（off 0x800000） | `low` | 01（`bootflag_01.bin`） |

   注意 `/dev/mtd13` 在两种 flag 下都由 bootloader 映射到**非活跃槽**；只能写 `/dev/mtd13`，
   绝不能写 `/dev/mtd8` 或其他分区。写完后回读 `dd if=/dev/mtd13 bs=65536 count=316 | md5sum`
   必须等于对应镜像的 MD5，才允许写 `/dev/mtd14` 切 flag。完整步骤、种子 overlay、看门狗、
   首次确认（900 秒内 `wta301-confirm.sh`）、验收与故障修复见
   [`../../docs/24-trial202-complete-guide.md`](../../docs/24-trial202-complete-guide.md)。

## 四台实机结果（2026-12-30）

- s（高槽，flag=02）、r2（高槽，flag=02）、master（高槽，flag=02，Mesh 控制器）、r1（低槽，flag=01）：
  全部运行 2.0.2 适配版并通过两次冷重启验收；SSH、NSS/ECM、2.4G/5G、Mesh、外网正常。
- 注意事项：1.0.18 下反复对 overlay `--apply` 可能导致 overlay UBIFS 损坏（r2/master 首次进入 2.0.2 时 22 未起）；
  完整故障诊断与重建 `ubi0_0` 的修复步骤见 `docs/22`、`docs/23`、`docs/24` 及 `tools/repair_overlay_ubi.sh`。
