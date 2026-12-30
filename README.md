# TP-Link WTA301 原厂固件、启动链与官改研究档案

本仓库整理 **TP-Link WTA301（WTA301scv1，硬件 1.1，电信定制）** 的原厂固件、双槽启动机制、OEM 分支差异、
多台设备（`r1`、`r2`、`s`、`master`）实机验证、官方说明书与官方固件基础修改（官改）研究。

> **原 ImmortalWrt 编译项目（v25.12.2 + IPQ5018 NSS 6.12 回移）已作废。**
> 旧代码在分支 `archive/immortalwrt-build` 和标签 `immortalwrt-build-final`（最后提交 `46f4535`）。
> 作废原因与复盘见 [`docs/06-immortalwrt-postmortem.md`](docs/06-immortalwrt-postmortem.md)。
> 仓库名已于 2026-12-30 从 `wta301-immortalwrt-nss` 更名为 **`wta301-firmware-research`**
> （旧链接由 GitHub 自动跳转）。旧名是历史遗留，当前内容与原 ImmortalWrt 编译项目无关。

2026-12-25 之前的逆向、构建与官改研究为离线研究；**2026-12-30 已按无拆机方案对四台 WTA301scv1 完成 1.0.18 实机写入、确认与二次冷重启验收**（`r1`、`r2`、新节点 `s`、`master` 全部运行 1.0.18，SSH/root、NSS/ECM、Wi-Fi 与 Mesh 控制面正常），完整记录见 [`docs/15-no-teardown-field-report.md`](docs/15-no-teardown-field-report.md)。独立复核确认这不是“只改版本号”：运行内核编译时间为官方 1.0.18 的 `Thu Jun 8 18:23:11 CST 2023`，写入槽内容与官方 1.0.18 `kernel.fit` + `rootfs.squashfs` 逐字节一致，模块大小/系统时间/OEM/业务进程均切到 1.0.18，详见 [`docs/17-1018-independent-verification.md`](docs/17-1018-independent-verification.md)。`docs/01`–`14` 中“未上机 / 未执行”的描述是当时离线阶段的历史状态，实机结果以 `docs/15`、`docs/17` 为准。

**2026-12-30 晚更新：四台 WTA301scv1 已全部升级到 2.0.2 适配固件并完成二次冷重启验收**
（`s`、`r2`、`master` 走非活跃高槽 `flag=02`，`r1` 走非活跃低槽 `flag=01`；SSH/root、NSS/ECM、2.4G/5G、Mesh 与
外网均正常）。刷写中 `r2`/`master` 首次进入 2.0.2 时遇到 overlay UBIFS 损坏导致 SSH 未起，按本仓库流程重建
`ubi0_0` 并写回种子 overlay 后修复；`r1` 发现旧 overlay 已有坏节点，改用跳过第二次 `--apply` 的最小写入路径成功。
**从镜像修改、分区/recovery 修复到刷写验收的完整可照做指南见 [`docs/24-trial202-complete-guide.md`](docs/24-trial202-complete-guide.md)**，
现场记录见 `docs/21`、`docs/22`、`docs/23`；分发用通用脱敏 2.0.2 适配单槽镜像在
[`firmware/wta301-2.0.2-adapted/`](firmware/wta301-2.0.2-adapted/)（`0xd0..0x20000` 设备字节已置 `0xFF`，
不含设备 MAC/SN/口令）。

四台设备逐台唯一的 `factory_info`、`art`、`rootfs_data`、完整 MAC/SN、登录口令、shadow 哈希、overlay 备份和原始日志均未上传到本仓库（原因见 [`docs/05-stock-backups.md`](docs/05-stock-backups.md)）。

---

## 目录

| 文档 | 内容 |
|---|---|
| [`docs/01-hardware.md`](docs/01-hardware.md) | 硬件规格、实机只读调查、GPIO/串口/按键、内存与分区、软件栈 |
| [`docs/02-firmware-branches.md`](docs/02-firmware-branches.md) | 原厂固件逐包分析、容器格式、DTB 矩阵、OEM 分支、1.0.18 与易展 2.0、Web 升级校验 |
| [`docs/03-boot-chain.md`](docs/03-boot-chain.md) | 一级/二级 u-boot、`boot_flag`、双镜像校验、槽头字段、md5 规则、1.0.18 启动判定 |
| [`docs/04-official-mod.md`](docs/04-official-mod.md) | 官改路线：1.0.12mod、1.0.18 原样封装、槽镜像构造、TTL/无 TTL 流程、风险与检查清单 |
| [`docs/05-stock-backups.md`](docs/05-stock-backups.md) | 三台全分区备份：分区表、逐分区内容、活动/非活动槽、逐台唯一数据 |
| [`docs/06-immortalwrt-postmortem.md`](docs/06-immortalwrt-postmortem.md) | 已作废的 ImmortalWrt 6.12 + NSS 编译路线复盘 |
| [`docs/07-evidence-index.md`](docs/07-evidence-index.md) | 证据等级、复现命令、校验值、原始材料索引、未验证项 |
| [`docs/08-faq-and-checklist.md`](docs/08-faq-and-checklist.md) | FAQ、刷机前/后检查清单、故障排查、风险矩阵、术语表 |
| [`docs/09-appendix-data.md`](docs/09-appendix-data.md) | 附录：槽头 hexdump、DTB 差异、插件/模块清单、OEM 字段、文件差异统计 |
| [`docs/10-stable-1012-plan.md`](docs/10-stable-1012-plan.md) | 基于现有 1.0.12 的稳定使用方案：只改 overlay、风险对比、可选储备镜像 |
| [`docs/11-ota-cloud-endpoints.md`](docs/11-ota-cloud-endpoints.md) | OTA / 云端升级地址（TP-Link 云、电信 e-Link）、固件获取可行性与只读探测结果 |
| [`docs/12-safe-ttl-flash-plan.md`](docs/12-safe-ttl-flash-plan.md) | **安全强刷方案**：TTL 进原厂 U-Boot → TFTP → 只写非活跃槽 → 回读 CRC32 → 切 flag；含预检与最坏情况 TTL 回退 |
| [`docs/13-no-teardown-risk-plan.md`](docs/13-no-teardown-risk-plan.md) | **无拆机风险接受版**：清理/隔离 overlay、干净种子、dropbear 保留、900s 看门狗自动回滚并恢复旧 overlay（残余风险：内核 panic 无 TTL 无法回滚） |
| [`docs/14-no-teardown-agent-runbook.md`](docs/14-no-teardown-agent-runbook.md) | 给设备侧 agent 的无拆机执行清单（Stage 0-5、资产哈希、停止条件、结果上传路径） |
| [`docs/15-no-teardown-field-report.md`](docs/15-no-teardown-field-report.md) | **2026-12-30 四台实机执行记录**：overlay 实际路径/配置卷修正、逐台结果、恢复出厂与 Web 功能说明、OTA 提示 1.0.12 的来源 |
| [`docs/16-oem-branch-firmware-sources.md`](docs/16-oem-branch-firmware-sources.md) | WTA301 OEM 分支与固件公开来源索引：各分支版本/标签、CDN 可枚举性结论、公开帖子与待获取线索 |
| [`docs/17-1018-independent-verification.md`](docs/17-1018-independent-verification.md) | **1.0.18 实机结果独立复核**：官方内核版本串/槽镜像逐字节/模块/时间戳/OEM 交叉验证，排除“只改版本号” |
| [`docs/18-cloud-channel-upgrade-mechanism.md`](docs/18-cloud-channel-upgrade-mechanism.md) | **云通道与在线升级机制深挖**：TP 云身份参数/SEF 长短连接/升级状态机 vs 电信 e-Link 通道；为何刷 1.0.18 后仍推 scv1 1.0.12 |
| [`docs/19-202-adapted-verification-and-trial.md`](docs/19-202-adapted-verification-and-trial.md) | **2.0.2 适配版多角度验证与单台试验流程**：启动链/FIT/DTB/内核模块/rootfs/可复现性六维核对、剩余风险与回滚路径（离线完成、未上机） |
| [`docs/20-trial202-agent-runbook.md`](docs/20-trial202-agent-runbook.md) | **2.0.2 适配版单台试验执行手册**（给设备侧 agent）：资产校验表、逐台槽位映射、Stage A–F 步骤、验收标准与回滚；试验包在 OpenList `/WTA301-build/stock-mod/trial202/` |
| [`docs/21-trial202-header-fix.md`](docs/21-trial202-header-fix.md) | trial202 槽镜像头部修正：刷完 1.0.18 后非活跃槽 u-boot 变为 `f56b29c9…`，记录修正版/逐节点镜像哈希与预检方法 |
| [`docs/22-trial202-r2-overlay-repair.md`](docs/22-trial202-r2-overlay-repair.md) | **r2 现场记录**：2.0.2 首次启动 overlay UBIFS 损坏（SSH 未起）的根因与 `ubi0_0` 重建修复 |
| [`docs/23-trial202-remaining-nodes.md`](docs/23-trial202-remaining-nodes.md) | **r2/master/r1 现场记录**：三次 UBIFS 坏节点处理、r1 低槽最小写入路径、macOS 本机 e-Link 引导与教训 |
| [`docs/24-trial202-complete-guide.md`](docs/24-trial202-complete-guide.md) | **完整可复现指南**：镜像修改（DTB/radioScheme/槽头重建）、分区与双槽原理、刷写 Stage A–F、低槽变体、UBIFS 损坏修复、本机 e-Link、验收与回滚 |
| [`docs/manuals/`](docs/manuals/) | TP-Link WTA301 1.1 **官方使用手册** PDF（2021-05-26，2 页）及来源/校验值 |

配套目录：

| 目录 | 内容 |
|---|---|
| [`firmware/`](firmware/) | 4 个用户提供的官方升级包 + **scv1 1.0.12 官方整包（OTA 取得，共 5 个官方包）** + 原始三台共有的 1.0.12 基线 + 校验值 |
| [`firmware/wta301-2.0.2-adapted/`](firmware/wta301-2.0.2-adapted/) | **2.0.2 适配版通用脱敏模板**（高槽/低槽各一，20,709,376 B；前 `0xd0` 与 payload 同实机版，`0xd0..0x20000` 置 `0xFF`）。**不是四台实机的逐字节文件，不要直接刷**：刷前必须用 `tools/rebuild_slot_image.py` 按目标设备 `/dev/mtd13` 头重建（已验证重建输出与四台实机刷入镜像逐字节一致）并 `verify_slot_image.py` PASS；见目录内 README |
| [`official-mod/`](official-mod/) | 官改构建脚本（`build_slot_202adapted.py`、`patch_rootfs202_radio_scheme.sh` 等精确算法）、`mtd` 工具、`bootflag` 文件；逐台成品镜像不在公开仓库 |
| [`tools/`](tools/) | `firmware_inspect.py`（官方包拆解分析）、`verify_slot_image.py`（槽镜像校验，只比对前 `0xd0`）、**`rebuild_slot_image.py`**（按目标设备 mtd13 头重建槽镜像）、**`build_seed_overlay.py`**（从 overlay 备份生成干净种子 tar）、**`repair_overlay_ubi.sh`**（设备端重建损坏的 `ubi0_0`）、**`mac_elink_bootstrap.sh` + `elink_srv.py`**（macOS 本机 e-Link 引导取临时 shell，仅单播目标、自动恢复）、`prepare_overlay_1018.sh`（**实机适配版**：自动识别 `/tmp/overlay/root`、跳过 libubox 覆盖、含 900s 看门狗）、`post_trial_acceptance_202.sh`（2.0.2 验收采集）、`post_flash_acceptance.sh`（1.0.18 验收采集）、`recv_overlay_backup.py`（PC 端接收 overlay 备份）、`ttl_catch_prompt.py`（抢原厂 U-Boot `IPQ5018#` 提示符）、`fetch_branch_updates.py`（按分支从设备 cloud 配置提取下发 URL 下载归档，或用自己设备的 token 查询 SRV，token 不落盘；见 `docs/18` §10） |

---

## 原厂固件一览

`firmware/` 中的官方 `.bin`（5 个，含新取得的 scv1 1.0.12）都是 `55 AA 4C 5E` 易展工厂容器（17,302,016 B），**不能整包写入 Flash**。

| 文件 | 版本 | 结论 |
|---|---|---|
| `WTA301_scv1_1.0.12_official.bin` | 1.0.12 / 231228（2024-01-17） | **scv1 官方整包**；在线更新对 1.0.18 提示的版本；A 组 |
| `WTA301_telecom_v1.1_1.0.18.bin` | 1.0.18 / 230608 | A 组；四台实机已刷入验证 |
| `wta301e3tyv1_1.0.10.bin` | 1.0.10 / 240415 | B 组；不通用 |
| `wta301e3tymesh3v1_2.0.2.bin` | 2.0.2 / 241204 | B 组；需适配 DTB |
| `wta301shv1_2.1.2_xiaoyi.bin` | 2.1.2 / 241204 | B 组；不通用 |

四台设备刷前均运行 **1.0.12 scv1**（`WTA301scv1` / prodId `0x30101151`；三台原设备基线 kernel FIT 与 rootfs 逐字节相同，
新节点 `s` 同）；基线放在 `firmware/scv1-1.0.12-baseline/`，当前四台已全部运行 1.0.18（见 `docs/15`、`docs/17`）。
完整校验值见 [`firmware/README.md`](firmware/README.md) 与 [`docs/07-evidence-index.md`](docs/07-evidence-index.md)。

## 官方说明书

- [`docs/manuals/WTA301_1.1_QIG_REV1.0.2_7103504068.pdf`](docs/manuals/WTA301_1.1_QIG_REV1.0.2_7103504068.pdf)
  —— TP-Link WTA301 1.1 官方使用手册（快速安装指南），PDF 2 页，2021-05-26；
  来源 `http://219.143.15.28:3088/esurfing/tim/pim/20210706150809_100782723.pdf`，
  MD5 `ea229df5e7ed1720b683e5487602ee90`，SHA-256 `e93d20283f3052cb2cd70e6c9aef6c4d573c99819136ea116bbc6e3036fdba85`。
  详见 [`docs/manuals/README.md`](docs/manuals/README.md)。

核心结论：

- 5 个官方 `.bin` 中只有 `WTA301_scv1_1.0.12_official.bin` 是 `WTA301scv1`（prodId `0x30101151`）；
  其余 4 个（1.0.18 / 1.0.10 / 2.0.2 / 2.1.2）的 OEM 都是 `WTA301v1`（prodId 各不相同）。官方 Web 升级的
  prodId/HwID/FwID + RSA-1024 签名校验会拒绝不匹配的包，自编/官改包也无法过官方 Web。
- 只有 **1.0.18** 的 3 个 DTB 与 scv1 1.0.12 逐字节相同（A 组）；
  1.0.10、2.0.2、2.1.2 是另一套 DTB（B 组），MP03.1 严重错配，MP02.1 仍有 44 项 GPIO/PHY 等差异。
- 1.0.18 带易展/Mesh 2.0 逻辑：`dms` 有 1.0.12 没有的 `mesh2.0` 字符串，插件为 2022 版并新增
  `multiband_wds`、`wired_extender`；但它是 2023-06 构建（比 1.0.12 的 2023-12 更早），且 OEM 分支不同。

---

## 启动链摘要

```
BootROM
  └─ 一级 u-boot（mtd0 factory_boot；内含 32 位 ARM ELF 加载到 0x4a920000）
       ├─ 读 boot_flag @0x04000000：55 AA 42 46 00 00 00 01/02
       ├─ 01 → 先验低槽 image_1（tphdr 0x800000 / u-boot 0x700000 / kernel 0x880000 / rootfs 0xFC0000）
       │  02 → 先验高槽 image_2（tphdr 0x4800000 / u-boot 0x4700000 / kernel 0x4880000 / rootfs 0x4FC0000）
       ├─ 单槽校验：头部几何 + md5(u-boot 0x40000)=+0x90 + md5(kernel 0x400000‖rootfs 0xC00000)=+0xa0
       ├─ 首选槽失败 → 验另一槽；另一槽通过则自动改写 boot_flag 并启动它；两槽都失败进 failsafe
       └─ 通过 → 解压该槽 u-boot 到 0x49900000 并跳转
  └─ 二级 u-boot（normal_boot；高/低槽两版本解压后仅版本时间 8 字节不同）
       ├─ bootipq 再读 boot_flag → 读槽头（0x800000 或 0x4800000）取 +0x58 kernel_off、+0x5c kernel_len
       ├─ nand read 到 0x44000000 → bootm（不校验 md5，不加载 rootfs）
       └─ FIT 含 config@mp02.1/03.1/03.3；原厂 u-boot 按板型选 config@mp03.1
  └─ 内核 4.4.60
       ├─ 内置 cmdline：root=/dev/mtdblock6 rootfstype=squashfs ubi.mtd=7 ubi.mtd=3 rootwait swiotlb=1
       ├─ 内核按活跃槽选分区表（Booting from image_1/image_2(partition table)）
       └─ 挂载活跃槽 rootfs；overlay=rootfs_data（mtd7）、config（mtd3）
```

**关键规则**：槽头 `+0x90` 必须等于**目标槽自己的** u-boot md5；三台非活跃槽 u-boot 都是 `6a778510…`，
但 r1 非活跃槽是高槽、master/r2 是非活跃低槽，几何不同。`+0xa0` 按 `kernel 4 MiB ‖ rootfs 12 MiB` 重算。
之前误用 master 活跃高槽 `mtd8` 头（`+0x90=f56b29c9…`）构建 r1 高槽镜像，会被一级 u-boot 判 image_2 失败并自动回退原
1.0.12（不会变砖，也进不了 1.0.18）；现已按 r1 自己的 `mtd13` 头重建。详见 [`docs/03-boot-chain.md`](docs/03-boot-chain.md)。

**1.0.18 实机结果**：2026-12-30 已按 `docs/15` 的无拆机流程在四台 WTA301scv1 上全部刷入 1.0.18 并二次冷重启验证，NSS/ECM、2.4G/5G、SSH/root 与 Mesh 控制面正常；原厂 Web 账号/密码等持久配置在共享配置卷 mtd3，刷写流程不写该卷，故保持原值（`docs/15` §4.5）。一级 u-boot 只在槽头/u-boot/payload 校验失败时自动回退；校验通过后的内核 panic、挂载失败、网络不通不会自动回退，无 TTL 时仍有失联风险（残余风险见 docs/13、docs/15）。

---

## 官改研究摘要

详见 [`docs/04-official-mod.md`](docs/04-official-mod.md)。要点：

- 路线：保留原厂 4.4.60 内核 FIT、DTB、两级 u-boot、NSS/ECM/RTL8367S 驱动与固件，**只改 SquashFS rootfs**，重签槽头 `+0xa0`。
- 基线：四台刷前共同的 1.0.12 scv1（含 OTA 取得的官方整包 `firmware/WTA301_scv1_1.0.12_official.bin`，与基线逐字节一致）。1.0.18 原样 kernel+rootfs 已在四台实机验证（`docs/15`、`docs/17`），不是改版本号。
- 1.0.12mod 改动：加 armel/musl dropbear 2017.75-5、`/etc/init.d/dropbear`（`-R -p 22`）与 `S51dropbear`、
  `/etc/profile` 去掉 `psh`、root 密码哈希改为原持久化方案测试口令（公开文档不展示）、`/etc/wta301-mod-release`。
  重打包 SquashFS 4.0/xz/256K：11,608,064 B（used `0xb11c74`），余量 974,848 B。
- 槽镜像：`0x13C0000` 字节（`tphdr 0x20000` + `0x60000` 填充 + `kernel 0x400000` + `rootfs 0xC00000`），
  只改槽头 `+0xa0`；不写 u-boot、不碰活跃槽与 mtd0/1/2/14（切槽前）。
- 1.0.18 加 dropbear 重压缩后 12,685,312 B 超过 12 MiB 槽上限，只能用原样官方 rootfs（12,210,652 B）。
- 无 TTL 方案：root 系统内用 LEDE 17.01.7 armel `mtd` 工具写 `/dev/mtd13`（非活跃聚合区），回读 md5 后再写
  `/dev/mtd14` 切 `boot_flag`；历史离线阶段仅做依赖/符号检查（2026-12-30 已按无 TTL 流程在四台实机完成写入与验收，见 `docs/15`）。

---

## 安全与声明

- 公开资料不含四台设备的唯一数据（`mtd1 factory_info`、`mtd2 art`、`mtd3 config`、`mtd7 rootfs_data` 等）、
  完整 MAC/SN、Wi-Fi 凭据、登录口令、shadow 哈希、overlay 备份与原始日志；角色用 `master` / `r1` / `r2` / `s` 代号。
- 四台设备各有唯一 ART 校准与 factory_info，**严禁跨机混用**；恢复/刷写时按物理槽位/槽头判断，不要只看 `mtdX` 编号。
- 本档案不是刷机建议。任何 NAND 写入都有风险，需自行备份并准备 TTL 恢复手段；禁止 `dd of=/dev/mtd*`。

原厂固件包由用户提供（哈希、来源见 `firmware/`），scv1 1.0.12 官方整包由设备 OTA 渠道缓存取得；三台只读调查、全分区备份、
mtd0 反汇编与 1.0.18 兼容性核对于 2026-12-25 完成；第四台节点 `s` 与四台 1.0.18 实机写入于 2026-12-30 完成并独立复核。
外部交叉参考：HeRockOne 的 WTA301 移植文档、`kuncy7` 的 IPQ5018 NSS 树（旧路线，仅复盘）。
