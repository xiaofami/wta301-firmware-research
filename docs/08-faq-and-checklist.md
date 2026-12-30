# 08 FAQ、刷机检查清单、故障排查与术语表

本文把散落在各文档中的常见问题集中回答，并给出可执行的检查清单。文中刷机步骤已在 2026-12-30 按无拆机方案
在四台 `WTA301scv1`（`r1`、`r2`、`s`、`master`）上完成 1.0.18 实机写入、确认与二次冷重启验收，详见
[`15-no-teardown-field-report.md`](15-no-teardown-field-report.md) 与 [`17-1018-independent-verification.md`](17-1018-independent-verification.md)。

## 1. 常见问题（FAQ）

### 1.1 固件与版本

**问：五个官方包能直接刷吗？**
不能整包刷。它们都是 `55 AA 4C 5E` 易展工厂容器，不是 Flash 槽镜像；官方 Web 还会因 productId/HwID/FwID 与
RSA-1024 签名拒绝不匹配的包。必须先拆出 kernel/rootfs，按槽几何拼槽镜像并重算槽头 md5。五个包中只有
`WTA301_scv1_1.0.12_official.bin` 是 `WTA301scv1` 分支（prodId `0x30101151`）；1.0.18 是 `WTA301v1` 分支
（prodId `0x30101141`），但 2026-12-30 已通过非活跃槽写入在四台实机上验证成功。

**问：哪个官方包跟四台 WTA301scv1 最接近？**
scv1 1.0.12 官方整包（`WTA301_scv1_1.0.12_official.bin`）分支/prodId 完全匹配，拆包与四台刷前 1.0.12 基线逐字节一致；
1.0.18 则是唯一与 scv1 1.0.12 的 3 个 DTB（MP03.3/MP03.1/MP02.1）逐字节相同的分支包，已实机验证。
注意 1.0.18 构建日期 2023-06-08 早于 1.0.12 的 2023-12-28；在 1.0.18 上点在线更新会提示/下发 scv1 1.0.12，
不要点安装（见 `15` §4.3）。

**问：1.0.18 真的支持易展 2.0 吗？同时支持易展 1 和 2 吗？**
有证据支持：1.0.18 的 `bin/dms` 含 1.0.12 没有的 `mesh2.0` 字符串（`New re is mesh2.0 device…`、
`CW_ERROR_MESH2_QUIT/REJECT`、`get mesh2 join type failed`），插件为 2022 版并新增 `multiband_wds`、
`wired_extender`。同时 1.0.18 的 `dms` 保留了 mesh1.0 兼容分支
（`cap is mesh1.0 dev, do not support client ucast key`），说明代码层面对 1.0/2.0 设备都有处理。
外部资料（TP-Link/电信“WTA301 搭配 AC 一体机易展 2.0 配置指导”，2024）写明：
**WTA301 电信 1.1 需升级到 1.0.18 才支持易展 2.0**。
2026-12-30 四台（`r1`、`r2`、`s`、`master`）均已升级 1.0.18 并组成 master controller + 三台 agent 的 Mesh
（`status=yes`、`roaming=yes`，有线回传 1000M）；与 1.0.12 节点混网仍未实测。

**问：2.0.2 / 2.1.2 / 1.0.10 能刷吗？**
不能直接刷。它们是另一组 DTB（B 组），原厂 u-boot 会选的 `config@mp03.1` 在这三个包里对应另一块板
（wifi1 disabled、QCN9000、switch-reset GPIO27、WPS23/Reset24 等）；其中 2.0.2 的 `MP02.1` 最接近实机，
但仍有 44 项 GPIO/PHY/保留内存差异。若要做 2.0.x，需替换 FIT 的 FDT 为 A 组并重算 hash；
适配版已离线构建自检通过但**未上机**（脚本与哈希见 `docs/04` §11）。网页升不了：2.0.2 是
`0x30101041`，咱们现在是 1.0.18 的 `0x30101141`（刷前 scv1 是 `0x30101151`），三个码互不相同，
同名 `WTA301v1` 只是大类；同 prodId 的网页升级只在真 B 组硬件设备上成立（如 1.0.10 机升 2.0.2）。

**问：1.0.12 官方 scv1 包在哪里？**
已入仓：`firmware/WTA301_scv1_1.0.12_official.bin`（17,302,016 B，md5 `8427feedd77c3b481c0a46fc8d1cbbab`，
sha256 `afb88316…`），由 1.0.18 实机的在线更新缓存 `download_url` 取得，拆包与三台原设备 1.0.12 基线
（`firmware/scv1-1.0.12-baseline/`）逐字节一致。它是 `WTA301scv1` 官方整包，但原厂 Web 升级仍会走签名校验/整包拆装流程。
完整的原厂槽镜像请使用各台自己的备份。

**问：官方 Web 能不能刷官改包？**
不能。dms 校验 RSA-1024 签名（公钥在 rootfs，私钥不在设备）+ productId/HwID/FwID。即使包内容来自官方
（如 1.0.18），只要 prodId 不匹配也会被拒。

### 1.2 启动与刷机

**问：root 能直接刷吗？**
已有 root 且非活跃槽的 u-boot 与目标槽头匹配时，可以从系统内用 `mtd` 写 `/dev/mtd13`（非活跃聚合区），
回读 md5 后再写 `/dev/mtd14` 切 `boot_flag`（见 `04-official-mod.md` §7）。不是官方 Web 升级，也不是刷
整个 `firmware_bak` 之外的分区。

**问：会不会变砖？**
- 如果新槽**一级校验失败**（槽头几何/u-boot md5/payload md5 不匹配）而原活跃槽完好：一级 u-boot 自动回退原槽并
  改写 `boot_flag`，通常可恢复；
- 如果新槽**通过一级校验**但内核 panic、rootfs 挂载失败或启动后网络不通：不会自动回退；无 TTL 时需要提前准备
  软件看门狗（仅对用户态可运行的情况有效），否则可能需要 TTL/编程器。
- 写入活跃槽、mtd0、mtd1、mtd2、mtd14（在验证前）或 `dd of=/dev/mtd*` 才会造成更大风险。

**问：为什么不能直接刷高槽？**
四台刷前（1.0.12）的非活跃槽不同：r1 低槽活跃 → 非活跃槽是高槽；r2/s/master 高槽活跃 → 非活跃槽是低槽。
写非活跃槽的物理位置不同，槽头也必须用各自 `/dev/mtd13` 的模板。若给 r2/s/master 写高槽就会覆盖当前活跃槽。
2026-12-30 四台已全部切到 1.0.18（r1 flag=02 高槽；r2/s/master flag=01 低槽；旧 1.0.12 在另一槽）。

**问：为什么 `mtd13` 在 r1 是高槽，在 r2/s/master 是低槽？**
`/proc/mtd` 的逻辑编号按当前活跃槽摆放。r1 活跃低槽时 mtd8 是低槽聚合区（低槽几何头），mtd13 是高槽聚合区；
r2/s/master 活跃高槽时反过来。证据见 `01-hardware.md` §5.3。

**问：没有 TTL 能刷吗？**
可以。2026-12-30 已用无拆机方案（只写非活跃槽 + 回读 md5 + 干净种子 overlay + 900s 看门狗 + 二次冷重启验收）
在四台实机上完成 1.0.18 写入（`15`）。残余风险仍在：校验通过后内核 panic/卡在 init 前时用户态看门狗不执行，
无 TTL 无法自动回滚；本档案不是通用刷机建议。若愿意拆机，TTL 方案见 `12`（未实机演练）。

**问：可以用 `dd` 写 `/dev/mtd*` 吗？**
不可以。`dd of=/dev/mtd*` 绕过 NAND ECC/坏块处理，可能写废分区。只能用 `mtd`/`nandwrite`/u-boot `nand write`。
`dd if=/dev/mtd*` 只读是可以的。

**问：清空 overlay 会怎样？**
1.0.12 官改 rootfs 已内置 dropbear，清空 overlay 后仍可用测试口令 SSH；1.0.18 原样 rootfs 没有 dropbear，
  清空 overlay 后会失去 SSH/原口令/看门狗；恢复出厂也会清 overlay 与账号/网络/Mesh 配置，但 `boot_flag` 不变，
  仍启动当前 1.0.18 槽（`15` §4.1）。刷前备份 `mtd7_rootfs_data`/overlay；原厂 Web 密码/配置在共享配置卷 mtd3，
  刷写脚本不写 mtd3（见 `15` §4.5）。

**问：刷 1.0.18 后 Web 登录密码还在吗？**
在。原厂 Web 密码/账号等配置保存在共享 UBI 配置卷 `mtd3 config`（`/dev/ubi1_0`），不在 per-slot overlay；
`prepare_overlay_1018.sh` 只清理 overlay（mtd7）并保留账号，不写 mtd3，1.0.18 也使用同一配置卷与相同的
`uhttpd`/`webPwd` 配置结构。四台切槽后 LAN IP/网关保持原值，也说明 1.0.18 正常读取了原配置卷。
注意：RE/agent 模式下 Web 返回 403 是原厂角色行为，不是密码丢失；master 应返回 200 并可用原 Web 密码登录。

**问：刷 1.0.18 后，网页升级的校验变了吗？能从网页更新到 2.0.x 吗？**
机制没变：仍是 `dms` 的 RSA-1024 签名 + productId + HwID（产线 `factory_info`）+ FwID + 版本检查。
变化的只是当前 rootfs 自报的 prodId：从 scv1 的 `0x30101151` 变成了 1.0.18 的 `0x30101141`。
2.0.2 是 `0x30101041`、2.1.2 是 `0x30101071`，都对不上这个基准，网页上传会被拒；唯一对得上的官方包是 1.0.18 本身。
且 2.0.x 是 B 组 DTB，硬件上与本机 A 组板也不匹配（见下问）。不要点 1.0.18 上的在线更新（会提示 scv1 1.0.12）。

**问：都刷 1.0.18 了，为什么在线检测还推 1.0.12？和原生 1.0.18 差在哪？能解决吗？**
云端认的是服务器上按 SN/token 登记的身份（请求带 `deviceToken/fwId/hwId/deviceModel` 等），咱们的机器
登记为 scv1，所以下发 scv1 通道最新包 1.0.12（构建 231228 比 1.0.18 的 230608 晚）；且根文件系统里的
`oem.xml` 已经是原生 v1 文本仍推 scv1 包，证明改文本改不了通道。差别只在三层：`factory_info` 身份仍是
scv1、共享配置卷 mtd3 延续原配置、overlay 是干净种子（+dropbear/看门狗）；kernel/rootfs 与原生 1.0.18
逐字节相同，核心功能无差别。处理：不管它（别点安装）最稳；想消提示可屏蔽云域名（代价是 App 远程/云功能）；
改 `factory_info` 换身份不做、风险不可控。完整对比见 `15` §4.7。

**问：WMA301（移动版）的固件能用吗？硬件一致吗？**
不能。2026-12-30 核对用户提供的两包（fj 1.0.8 / sha 1.0.12）：`oem.xml` 为 `wma301v1`、prodId
`0x30101061`、移动域名（`cmcc.wifi`），是另一型号；hwVersion 虽然同为 1.1，但 FIT 的 DTB 是 B 组
（与 1.0.10/2.0.2/2.1.2 相同），与咱们电信魔方 WTA301 v1.1 实机的 A 组板（IPQ5018 内置 2.4G + 单 QCN6122 5G）
不是同一板级配置。详见 `02-firmware-branches.md` §4 注记。

### 1.3 硬件/备份/数据

**问：四台的 ART / BDF 通用吗？**
不通用。ART（mtd2）含每台唯一的 Wi-Fi 校准，factory_info 含唯一 MAC/SN/密钥；禁止跨机混用备份的 mtd1/mtd2。
rootfs 基线里只有公共固件，运行期校准从本机 mtd2 读取。

**问：为什么仓库没有四台全分区备份和官改成品？**
它们包含逐台唯一数据（factory_info/art/config/rootfs_data）、登录口令哈希或测试口令哈希，公开仓库不适合分发。
公开仓库只保留原厂升级包（含 scv1 1.0.12 官方整包，均不含设备唯一数据）与三台逐字节一致的 1.0.12 kernel/rootfs
基线及公共手册/文档。

**问：四台的非活跃槽原来是 1.0.8，会丢吗？**
会，写入非活跃槽（mtd13 聚合区）会覆盖旧 1.0.8 备份槽；现在四台原 1.0.12 槽在另一槽、非活跃槽是已写入的 1.0.18。
刷前原活跃槽（1.0.12）不动，是真正的回退目标（四台都保留了 overlay tar 与旧槽）。

**问：1.0.12mod 与 1.0.18 的槽头 `+0x90` 是多少？**
非活跃槽 u-boot 都是 `6a7785105b00d32ebf174f095ea51f32`；刷前活跃槽是 `f56b29c93db4192e44c7f0fc462fca5c`。
给非活跃槽做镜像时 `+0x90` 保持非活跃槽 u-boot md5 `6a77…`，不能抄 master 活跃 `mtd8` 头的 `f56b…`。

**问：`boot_flag` 写 01/02 分别是什么？**
01 = 首选物理低槽（0x0700000 起）；02 = 首选物理高槽（0x4700000 起）。它只是“首选”，一级校验失败会切到另一槽并改写它。

**问：备份/恢复时直接用备份文件名里的 mtd 编号可以吗？**
不要跨设备照搬。备份里的 mtd8/mtd5/mtd6 是当时活跃槽的逻辑编号；物理位置随活跃槽不同。按物理偏移/槽头判断更可靠。

### 1.4 硬件型号与 root 升级

**问：WTA301 到底有几种硬件型号？**
按现有 5 个官方包 + 1.0.12 备份能解出 **5 种互不相同的 DTB 硬件配置**（`A-MP03.1`、`A-MP02.1`、`A-MP03.3`、
`B-MP03.1`、`B-MP02.1`）；四台实机只验证了 `A-MP03.1`（IPQ5018 + 单 QCN6122 + RTL8367S + 单 GMAC）。
这 5 种是“固件覆盖的板级配置”，不等于零售型号总数；是否还有未流出的板型无法从现有材料证明。
`WTA301scv1`/`WTA301v1`/`e3tyv1`/`e3tymesh3v1`/`shv1` 是 OEM/运营商软件分支，不是硬件型号。

**问：有 root 后能“解除固件更新校验”升级 1.0.18 吗？**
- 不需要破解官方 Web 的 RSA/HwID 校验：有 root 就可以直接用 `mtd` 写非活跃槽里的 1.0.18 槽镜像，再写
  `boot_flag` 切换（见 `04-official-mod.md` §7）。这是绕过官方升级器，而不是把官方升级器改造成能刷自编包。
- 若指修改 `dms` 里的 productId/HwID/FwID/RSA 检查让官方 Web 接受 1.0.18：技术上可行但复杂且没必要；官方 bin 是
  工厂容器，仍需经平台升级逻辑拆包写槽；改坏了还可能破坏当前系统。一级 u-boot 的槽头 md5/几何校验无法跳过，
  但可按规则重算槽头通过。
- 1.0.18 已升级成功：2026-12-30 按无拆机方案在四台（`r1`、`r2`、`s`、`master`）完成写入、确认与二次冷重启，
  运行官方 1.0.18 kernel+rootfs（`15`、`17`）；它是 `WTA301v1` 分支、构建早于 1.0.12，OEM 不匹配、旧 overlay 等
  已通过清理/隔离旧 overlay 适配。校验通过后启动失败的残余风险仍在；不建议在无备份/无准备的情况下扩到其他设备。

**问：强刷 1.0.18 后能切换 OEM 分支、正常接收后续更新吗？**
- 启动 1.0.18 后，系统侧确实在跑 `WTA301v1`/`wta301e3tyv1` 分支的 rootfs（prodId `0x30101141`、
  `facIp=192.168.2.1` 等）；但逐台唯一的 `mtd1 factory_info`（MAC/SN/PN/HwID/密钥等）仍是原机，
  不能把设备变成官方 v1 设备。
- 仅修改 rootfs 的 `oem.xml`/`custom_model.xml`（如改成 1.0.18 的 prodId）只是“自称”：`dms` 升级还会做
  RSA-1024 签名 + productId + `checkHwID`/`checkFwID` + 版本检查，HwID 来自产线写入的 `factory_info`
  （`MacTool` 的 `PIN/DevID/hwIDDes/FlashSign`），不是 rootfs 文本。改 XML 能否过官方 Web **未验证**，
  很可能仍被 HwID/FwID/签名拒绝；云 OTA 还依赖设备绑定与上报的 `hwId/fwId/deviceModel/deviceHwVer`，
  改 oem.xml 不等于云端变成 v1 设备，不会因此正常收到 v1 分支更新。
- 即使真的收到 v1 分支后续更新，也可能是 B 组 DTB（2.0.x，与本机 scv1 不匹配）或覆盖自改 rootfs/root 权限，
  风险更大；修改/伪造 `mtd1 factory_info` 风险极高，不建议。
- 结论：刷 1.0.18 是“在 scv1 硬件上跑 v1 分支 rootfs”，四台已实机验证可用；但设备身份/云通道仍是原
  `WTA301scv1`，不要把切换 OEM 当作正常接收官方更新的通道。在 1.0.18 上在线更新会提示 scv1 1.0.12，
  不要点安装；未来要回到/更新 scv1 分支可用已入仓的 `WTA301_scv1_1.0.12_official.bin` 经备份/槽流程处理。

## 2. 刷机前检查清单（以后若对其它设备执行）

```text
[ ] 明确目标设备角色（r1 / r2 / s / master）与当前 boot_flag：
      head -c 16 /dev/mtd14 | hexdump -C
[ ] 只读确认目标非活跃槽 mtd13 的槽头：
      +0x50 几何符合（r1 高槽 0x4800000；r2/s/master 低槽 0x800000）
      +0x90 == 6a7785105b00d32ebf174f095ea51f32
      与所用槽头模板前 0x20000 逐字节一致（除 +0xa0）
[ ] 有该设备最新的全分区备份（至少 mtd0–mtd14、mtd16；含 mtd1/mtd2/mtd7）
[ ] 不跨机混用 mtd1/mtd2/ART/factory_info
[ ] 校验槽镜像：verify_slot_image.py PASS；md5/sha256 与清单一致
[ ] 确认 mtd 工具能运行（/tmp/mtd 打印 Usage）；否则停止，不要换 dd
[ ] 确认目标槽镜像与目标槽对应（r1 高槽 / r2,s,master 低槽）与版本（1.0.12mod 或 1.0.18）
[ ] 接好 TTL（推荐）或已接受无 TTL 的失联风险并准备看门狗
[ ] 供电稳定、写入期间不断电
[ ] 原活跃槽与 mtd0/mtd1/mtd2/mtd14 在镜像回读通过前一律不写
```

## 3. 刷后验收清单

```text
[ ] 串口/日志：一级校验通过、二级 bootipq 读 kernel 的 offset/size 正确、FIT 选 config@mp03.1
[ ] /proc/cmdline 为预期 cmdline；/proc/mtd 17 项；挂载 rootfs 与 overlay 正常
[ ] SSH 22（1.0.12mod 或 1.0.18 干净种子 overlay）可登录；1.0.18 首次登录后立刻 `wta301-confirm.sh`
[ ] dmesg 无致命报错；模型 IPQ5018/AP-MP03.1
[ ] 2.4G + 5G 各一路（iw dev：phy#0/phy#1）；VAP 正常
[ ] 4 LAN + 1 WAN 逐口链接/速率；NSS 模块 rtl8367sc_gsw/qca_nss_dp/qca_ssdk/qca_nss_drv 加载
[ ] Web dms 端口 80/443 监听（master 200；RE/agent 403 为原厂角色行为）；云/Mesh/易展 功能按需验证
[ ] 重启与断电重启后配置保留、overlay 数据在；`/etc/wta301-trial/confirmed` 保留
[ ] 回滚演练：写回旧 boot_flag 后能回原槽（本机旧 1.0.12 槽 + 旧 overlay 备份需保留）
```

## 4. 故障排查

故障排查（按现象列）：

- **切槽后仍启动原 1.0.12**：一级判新槽校验失败自动回退（槽头几何、`+0x90`、`+0xa0` 或镜像写错）。
  回读 mtd13 头与镜像 md5；检查槽头模板/是否用错槽几何或活跃槽头。
- **卡在启动、无网络**：一级通过但二级/内核/rootfs 失败。需 TTL 在 u-boot 改回旧 `boot_flag` 或恢复备份；
  无 TTL 时看门狗仅在用户态能运行时有效。
- **5G 不可用 / 网口全挂**：刷了 2.0.x 等 B 组 DTB 固件（GPIO/PHY 不匹配）。不要直接刷原包；回到 1.0.12；
  需要 2.0.x 用适配版（A 组 DTB 替换 + FIT 哈希重算，`official-mod/scripts/build_slot_202adapted.py`，
  已离线构建自检通过但**未上机**，见 `docs/04` §11）。
- **官方 Web 拒升级**：prodId/HwID/FwID 不匹配或包非 RSA 签名。预期行为；只能已 root mtd 或 TTL 写非活跃槽。
- **1.0.18 默认 IP 变了**：`oem.xml` 新增 `facIp=192.168.2.1`，但共享配置卷 mtd3 中的 LAN 配置会继续生效
  （四台实机均保持原 10.89.2.x/24）；只有恢复出厂或清配置后才回到 `192.168.2.1`。
- **刷后 SSH 不通（1.0.18）**：1.0.18 原样 rootfs 无 dropbear，依赖干净种子 overlay；恢复出厂会清掉 overlay 里的
  dropbear/账号/看门狗。保留旧 overlay tar 以便回滚。
- **`/tmp/mtd` 报依赖/格式错误**：依赖的 libc/libubox 被 overlay 覆盖或权限不对。核对原厂库；不要用 `dd` 写 flash；
  改用 TTL。
- **写入后回读 md5 不一致**：写入中断/坏块/写错设备。不要切 flag；原活跃槽仍完好；重新检查或重启回原槽。
- **清 overlay 后无法登录**：1.0.18 无 dropbear/root 口令在 overlay 中；恢复出厂会同时清配置/overlay/账号，
  但 `boot_flag` 不变仍启动 1.0.18。可用原厂恢复/TTL 或重新准备 overlay；1.0.12mod 可用内置测试口令。
  原厂 Web 密码在共享配置卷 mtd3，不在 overlay；执行 `--apply` 不写 mtd3。

## 5. 风险矩阵

| 事件 | 风险 | 处理 / 说明 |
|---|---|---|
| 一级校验失败（头/md5 错） | 低：自动回退原槽 | 用校验脚本降低概率 |
| 写错槽（活跃槽/u-boot） | 高：可能需 TTL/编程器 | 严格按非活跃槽矩阵 |
| 写 mtd13 时断电 | 中：原槽仍在，一级会回退 | 稳定供电，写后回读 |
| 校验通过后内核/rootfs 失败 | 高：无 TTL 时失联 | TTL / 看门狗 / 先在 r1 验证 |
| 1.0.18 用户态/OEM/overlay 异常 | 中：需手动切回 | 四台已实机验证正常；旧覆盖已隔离/可回滚，仍非通用建议 |
| 2.0.x 原包错配 DTB | 高：网口/无线异常且可能不回退 | 不直接刷 |
| ART/factory_info 跨机写错 | 高：不可逆 | 严格逐台备份 |

## 6. 术语表

| 术语 | 含义 |
|---|---|
| 一级 u-boot | mtd0 `factory_boot` 内的引导/校验程序（含 Web failsafe） |
| 二级 u-boot | 槽内 `normal_boot`，执行 `bootipq`/`bootm` |
| 槽 / image_1 / image_2 | 物理低槽（0x700000 起）/ 物理高槽（0x4700000 起） |
| 槽头 / tphdr | 每槽起点 0x20000 的 TP 头（magic `55 AA 9D D1`），含几何与 md5 |
| `boot_flag` | mtd14，0x04000000；前 8 字节决定首选槽（01/02） |
| payload md5 | 槽头 `+0xa0` = md5(kernel 0x400000 ‖ rootfs 0xC00000) |
| 聚合分区 | mtd8 `firmware` / mtd13 `firmware_bak`，覆盖各自槽的组成分区 |
| active-slot mtd mapping | `/proc/mtd` 按当前活跃槽摆放，mtd4/5/6/8 始终是活跃槽 |
| BDF / ART | Wi-Fi 板级数据文件 / 无线校准分区（mtd2） |
| dropbear | 轻量 SSH 服务；1.0.12mod 中为 2017.75-5 armel 版本 |
| 易展 / Mesh 2.0 | TP-Link 组网协议；1.0.18 的 dms 有 mesh2.0 分支逻辑 |
| NSS | Qualcomm Network Subsystem 硬件加速子系统 |
| family C / family D | RTL8367S 芯片家族；WTA301 是 family C（`rtl8367sc_gsw`） |
