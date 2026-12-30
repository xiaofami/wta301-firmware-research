# trial202 槽镜像头部修正说明（2026-12-30）

## 问题

原 trial202 包的 4 个槽镜像头部 `+0x90` 均为 `6a7785105b00d32ebf174f095ea51f32`（2023-02 版非活跃槽 u-boot）。
四台设备刷完 1.0.18 后活跃/非活跃槽已互换，当前四台非活跃槽 `/dev/mtd13` 实际 u-boot md5 都是
`f56b29c93db4192e44c7f0fc462fca5c`（2023-12 版）。原镜像写入后一级 u-boot 校验 `+0x90` 不匹配，
会判新槽失败并回退 1.0.18，进不了 2.0.2；原 1.0.12 恢复镜像同样有这个问题。

## 修正

用每台设备当前 `/dev/mtd13` 前 0x20000 字节的真实头部做模板（只重算 `+0xa0` payload md5，
其余头部字节与目标槽逐字节一致），payload 与原包逐字节相同：

- `s` / `r1`：根目录 `op_single_high_*` / `op_single_low_*` 已替换为修正版
- `r2` / `master`：槽头 0xd0 之后的设备相关字节不同，使用 `by-node/<节点>/` 下的专属镜像
- `orig-6a77/` 只保留原包镜像供对比，**禁止刷写**

| 节点 | 镜像（2.0.2 适配） | md5 | sha256 |
|---|---|---|---|
| s (10.89.2.200) | `op_single_high_2.0.2adapted.bin` | `58a11ee90896c0c1bf5c68229e72d896` | `aaf28d15805f5ff2e1e7f73923ab41da983e49e849349975cea9efc1a070c3f2` |
| r2 (10.89.2.251) | `by-node/r2/op_single_high_2.0.2adapted.bin` | `08405471abf656828a95f2dd999fd9ef` | `051d36442b8565b4a4fcbc27f907d5e563a3fe6dee2acea7e614d64e2e009b59` |
| master (10.89.2.253) | `by-node/master/op_single_high_2.0.2adapted.bin` | `cf7fc6faaabb5962c7ca119b120d153a` | `c545ce959208b44f03fd71af33f436d05a35734ab3a3744ee0c251b589736e7f` |
| r1 (10.89.2.252) | `op_single_low_2.0.2adapted.bin` | `e142b35c422eaf7f8185aa71b5652088` | `d866393d5a79dad851a5fe972255b05cfbdec7274be6170eb2ebd42201d8e253` |

| 节点 | 镜像（1.0.12 恢复） | md5 | sha256 |
|---|---|---|---|
| s | `op_single_high_1.0.12restore.bin` | `a30e2a691b52fd19f9eb1dae2fe2f881` | `17ec7038da0d9d9e66d4a29e4d40e7394e757cb07a6fc15436cc38c619156701` |
| r2 | `by-node/r2/op_single_high_1.0.12restore.bin` | `7c4a815220e1c232a10b2abd5a054166` | `a9c85bc98fa24e85444fe4bf51f890893b5cbff8ef207520586b9506c9fb959d` |
| master | `by-node/master/op_single_high_1.0.12restore.bin` | `b98e94fd8301d0d6cb2330840d68e52a` | `51e918697b94df8f70f610cbd1be361a332b24f63873ec2429601a1b3979dea8` |
| r1 | `op_single_low_1.0.12restore.bin` | `6c2ad53034cbce6cb6bc6814ab2af5a2` | `ec876ab4e1ab90dc860c07d9efc62fcad4358f36f4bc87369963aa8ce91ebf04` |

校验不变：
- 2.0.2 适配 payload `+0xa0` = `fd194b0c6e37df947d7d50f99a2398c8`
- 1.0.12 restore payload `+0xa0` = `7f8499219e4133982c8975f7c9fdce41`
- 修正后的 2.0.2 镜像 FIT 三 FDT 为 A 组 scv1；rootfs `bytes_used=0xbce229`；`lib/read_caldata_to_fs.sh`
  含 `radioScheme=IPQ5018,qcn6122` 默认补丁。

写入前必须用 `verify_slot_image.py`（已改为对照目标槽真实头部，不再硬编码 `6a77…`，且只比对一级 u-boot
实际读取的前 0xd0 字节）：先在设备上 `dd if=/dev/mtd13 bs=131072 count=1 of=/tmp/mtd13_header_template.bin`，
把头部文件和所选镜像拉回 PC（WTA301 原厂 rootfs 没有 python3，不能在设备上跑），再在 PC 上执行
`python3 verify_slot_image.py --image slot.bin --template mtd13_header_template.bin --slot high|low`，
输出 `RESULT: PASS` 才允许写入。

## 按目标设备头部自动重建槽镜像（公开脚本）

```bash
# 1) 设备上只读取出目标槽真实头部（0x20000 字节）
dd if=/dev/mtd13 bs=131072 count=1 of=/tmp/mtd13_header_template.bin
# 2) PC 上用 rebuild_slot_image.py 保持 payload 不变、套用真实头部并重算 +0xa0，自动 verify
python3 tools/rebuild_slot_image.py \
  --source firmware/wta301-2.0.2-adapted/op_single_high_2.0.2adapted.bin \
  --template mtd13_header_template.bin --slot high \
  --out by-node/<node>/op_single_high_2.0.2adapted.bin
# 必须输出 RESULT: PASS
```

公开仓库 [`firmware/wta301-2.0.2-adapted/`](../firmware/wta301-2.0.2-adapted/) 为**通用脱敏版**：
前 `0xd0` 与 payload 与实机版一致，`0xd0..0x20000` 置 `0xFF`（不含各台设备旧数据）。
MD5：high `43381becb2a6959e748e5e8dd33e1fdf`、low `79c8f102e7527d4dd93a2cbadee1d90e`
（与实机逐台镜像整文件哈希不同，仅因 `0xd0..0x20000` 填充不同）。
**公开模板不能直接刷**：先用上面的 `rebuild_slot_image.py` 按目标设备自己的 `/dev/mtd13` 头重建，
重建输出与四台实机刷入镜像逐字节一致（s `58a11ee9…`、r2 `08405471…`、master `cf7fc6fa…`、r1 `e142b35c…`）。
