# 19 2.0.2 适配版多角度验证与单台试验流程（2026-12-30，离线验证完成，未上机）

对象：以电信 WTA301v1 2.0.2（prodId `0x30101041`）为基础、FIT 内 3 个 FDT 换成
1.0.18 的 A 组 DTB 并重算哈希、rootfs 打一处校准补丁的适配版（构建脚本
`official-mod/scripts/build_slot_202adapted.py`；rootfs 补丁脚本
`official-mod/scripts/patch_rootfs202_radio_scheme.sh`）。**当前有效镜像（fix2，2026-12-30）**：
高槽 md5 `25f6c4951e4d635f74b26f2d71a5f176`、低槽 `a1015b215e3f8a20ca1f179e491aa209`，
payload(+0xa0) `fd194b0c6e37df947d7d50f99a2398c8`；patched rootfs md5 `b50c42d0aa7d4e05c99eaba6a186d5be`
（sha256 `cba41bf72cee1fc2eaca38789b2051db3b5ff3c52b89059241bb3d32ff646492`）。

> **重要修正记录（2026-12-30 复核发现）**：早先“仅换 DTB、rootfs 原样”的镜像
> （旧高槽 `e90ecf14…`/低槽 `eea3a31c…`）存在一个校准缺陷：2.0.2 内核内置 cmdline 没有
> `radioScheme=IPQ5018,qcn6122`（1.0.18 有），而 2.0.2 的 `lib/read_caldata_to_fs.sh` 在
> `ap-mp03.1)` 分支遇到空 radioScheme 时会默认按 qcn9000 提取校准、不创建 qcn6122 的校准软链，
> 5G 有失效风险。已在 rootfs 的该脚本中加默认值补丁（`[ -z "$radioScheme" ] && radioScheme="IPQ5018,qcn6122"`）
> 并用 `mksquashfs -comp xz -b 262144 -Xbcj arm` 重打包（12,382,208 B ≤ 0xC00000），
> 重建双槽镜像并全部复验。**旧镜像已从 OpenList 试验包撤下，请只用上面的 fix2 哈希**。
配套回滚镜像：1.0.12 原厂恢复槽（`build_slot_1012restore.py`，payload 与原厂一致
`7f8499219e4133982c8975f7c9fdce41`），见 `docs/04` §11。
可执行手册（给设备侧 agent 照着做）：[`20-trial202-agent-runbook.md`](20-trial202-agent-runbook.md)；
试验包已上传私有 OpenList `/WTA301-build/stock-mod/trial202/`（含 `trial202-bundle-20261230.tar.gz`，
sha256 `08672ac8…`，2026-12-30 fix2 替换后），细节见 §3。

> **2026-12-30 写入前复核修正（重要）**：四台设备刷完 1.0.18 后活跃/非活跃槽已互换，四台非活跃槽当前
> u-boot md5 都是 `f56b29c93db4192e44c7f0fc462fca5c`；原 trial202 镜像头部 `+0x90=6a7785…` 与目标槽不匹配，
> 已移入 OpenList 备份目录 `trial202-orig-6a77-20261230/`。修正版镜像、逐节点 `by-node/` 镜像、新校验值与
> 写入前 `verify_slot_image.py` 预检步骤见 [`docs/21-trial202-header-fix.md`](21-trial202-header-fix.md)，
> 手册已同步更新为 [`docs/20-trial202-agent-runbook.md`](20-trial202-agent-runbook.md)；原 fix2 高槽
> `25f6c495…`/低槽 `a1015b21…` 哈希已作废，实机请用 docs/21 中的新哈希。

## 1. 六个角度的验证结果

证据等级：**[实测]** = 本机对二进制/镜像实际计算比对；**[推断]** = 由前人实机结论推导。

| # | 角度 | 查了什么 | 结果 |
|---|---|---|---|
| 1 | 启动一级校验 | 槽头几何、`+0x90` 目标槽 u-boot md5、`+0xa0` payload、高/低两几何各一遍 `verify_slot_image.py` | **PASS×2**（payload `fd194b0c…`，totalsize `0x285e44`，rootfs used `0xbce229`）[实测] |
| 2 | FIT 结构完整性 | `fdtdump` 解析、`/configurations` 三配置的 kernel/fdt 引用、image 节点 description/type/arch/os/compression/load/entry 与原版逐项比 | 解析 rc=0；三配置引用完整；非 data/hash 属性与原版**逐项相同** [实测] |
| 3 | FIT 哈希 | 4 个 image 节点 ×（crc32+sha1）共 8 个 hash 节点重算比对（属性名为 `algo`） | **8/8 MATCH** [实测] |
| 4 | DTB 正确性 | 适配 FIT 的 `fdt@mp03.1` 反编译与真机记录（`docs/01`）核对 | model=`IPQ5018/AP-MP03.1`、compatible=`qcom,ipq5018-mp03.1`；switch-reset **GPIO29**、PHY reset **GPIO39**、WPS **GPIO31** / Reset **GPIO32**；Wi-Fi board_id **0x10+0x50** 双 userpd、QCN9000 节点 disabled——与 A-MP03.1 真机逐项一致。原版 B 组为 GPIO27/board_id 0x24/单 userpd/QCN9000 ok [实测] |
| 5 | 内核与模块配套 | kernel@1 与原版 2.0.2 md5 对比；模块清单 vs 1.0.18；NSS 固件版本 | kernel@1 **逐字节未改**（md5 `5faad7d8…`）；`.ko` 清单与 1.0.18 完全相同的 42 个；NSS 固件保持 2.0.2 原配（`aee6d596…`，与它自己的内核是一套出厂组合）[实测] |
| 6 | rootfs 完整性与板型逻辑 | `unsquashfs` 全量解包；解包树与官方 2.0.2 rootfs 对比；init 脚本板型匹配；`oem.xml` 端口布局 | 解包 1090 文件无损坏（rc=1 仅因非 root 无法建 `/dev/console` 设备节点）；**相对官方 2.0.2 rootfs 仅 `lib/read_caldata_to_fs.sh` 增加 2 行默认 radioScheme 补丁**（其余文件/权限/属主相同，SquashFS 全 root 属主、`etc/shadow` 600）；注释/补丁使补丁脚本从 16,798→17,009 B；`sh -n` 语法检查通过；打包使用 `-comp xz -b 262144 -Xbcj arm -all-root -no-xattrs`，`bytes_used=0xbce229`（余 209,743 B）；`wireless_start/qrtr` 按 `ap-mp*` 通配命中 A 组机型；`etherPortLayout=3-3-3-3` 与 1.0.18 相同 [实测] |
| 7 | 可复现性 | 换输出目录重跑仓库脚本，与首次构建哈希对比 | fix2 复跑 `verify_slot_image.py` 均 PASS；脚本化补丁（`patch_rootfs202_radio_scheme.sh`）+ 构建（`build_slot_202adapted.py`）可重建（rootfs mtime 等非内容字段可能使 squashfs 哈希波动，校验以 bytes_used/内容与槽头 PASS 为准）[实测] |

补充排除项：解压后的 2.0.2 内核里 DTB magic（`d00dfeed`）的两次出现均为代码内偶合
（totalsize 不可解析、无 model 字符串），不存在会被误用的 appended DTB [实测]；
内核无 IKCONFIG（`IKCFG_ST` 计数 0），故配置级差异只能靠模块清单与版本字符串旁证，
两点均已核（同 gcc 5.2.0、同 `jenkins@wlcilnx1`、同 4.4.60）[实测]。

### 1.1 「2.0.2 内核认不认 A 组板」的对照实验（2026-12-30 补测）

拿已在咱硬件上实测跑通的 1.0.18 内核作对照组，逐项比 2.0.2 内核对 A 组 DTB 的覆盖：

| 检查 | 1.0.18 内核（对照） | 2.0.2 内核 | 结论 |
|---|---|---|---|
| 内核二进制里的 `qcom,*` compatible 字符串集合 | 243 个 | 243 个 | **两集合完全相等**（无一增减）[实测] |
| A 组 DTS 的 79 个 compatible（含 `arm,*` 等）在「内核+全部 .ko」中找不到驱动字符串的个数 | 28 个 | 28 个 | **缺失集合完全相同**——28 个都是两边都没有驱动的禁用/无驱动节点（如 lpass/pwm/coresight），证明 2.0.2 对 A 组 DTB 的驱动覆盖与已验证内核一字不差 [实测] |
| 关键节点驱动归属 | — | `qcom,ess-switch-ipq50xx` 在 `qca-ssdk.ko`、`qcom,nss-dp` 在 `qca-nss-dp.ko`、`rtk-gsw` 在 1 个模块、`qcom,cnss-qcn6122` 在内核本体 | 交换/NSS-GMAC/5G 三大关键驱动都在 2.0.2 包里 [实测] |
| `.ko` 清单 | 42 个 | 42 个，清单完全相同（仅 5 个字节级完全一致，其余为重编译差异，大小基本相同，如 ecm/qca-nss-drv 同为 1,048,888/770,728 B） | 同一套驱动集 [实测] |

即：2.0.2 内核不是为另一块板特调的魔改内核，而是同一 QSDK 4.4.60 平台内核的后期构建，
其设备树驱动覆盖面与在咱硬件上验证过的 1.0.18 内核**等价**。机器级匹配走 `qcom,ipq5018`
通用描述（两内核均含），板级差异全部由 DTB 决定——而 DTB 已换成真机同款。

### 1.2 配置迁移兼容性（mtd3 现有配置 → 2.0.2）

`conf/template` 逐文件比对（1.0.18 vs 2.0.2）：`uhttpd.json`、`system.json`、`network.json`、
`administration.json` **逐字节相同**——Web 账号/密码、系统、网络的持久配置结构无变化，
mtd3 中的现有值可直接被 2.0.2 的 `dms` 读取（与 §4.5 的结论一致）。`cloud_config.json`
仅两处变化：短连接默认间隔 259200→86400 秒、推送区新增 `fw_update_method` 字段（默认 0，
不影响已有字段）；2.0.2 另多 `online_check.json` 模板（新增功能项，走默认值）[实测]。

至此离线可查项清零；剩余全部是运行期问题（§2），只能由单台试验回答。

## 2. 剩余不确定性（按风险排序，均无法离线归零）

1. **内核 panic/卡死在 init 之前**：一级校验通过后不自动回退、用户态看门狗不运行的窗口。
   概率判断：低——内核与 rootfs 是官方原配组合，唯一变量是 DTB 已换成同板已验证组合 [推断]；
   但 2.0.2 内核驱动若期望 A 组 DTB 没有的某新属性，可能某外设探测失败（降级）而非死机 [推断]。
2. **冷门功能正确性**：双 WAN/游戏口/IPTV 入口在该 rootfs 属既有功能，但与本机端口布局的实际控制关系未测 [推断]。
3. **云/电信面**：身份仍是 scv1（见 `docs/18`），2.0.2 的云客户端对 scv1 token 的应答与 1.0.18 相同机制 [推断]；
   e-Link 默认在该版为开（与 2.1.2 的 off 不同），行为以验收时实测为准。
4. **长期稳定性**：NSS 新固件在 RTL8367S+单 QCN6122 上的吞吐/发热未测；需至少 24–48h 观察再推广。

## 3. 单台试验流程（正式上机时按此执行；本机离线已备齐镜像）

对象选择：先一台（建议新节点 `s`，其余三台保持已验证的 1.0.18）。四台当前映射：

| 设备 | 当前 flag/活跃槽 | 试验写入（非活跃槽） | 适配镜像 | 切后 flag | 看门狗回滚目标 |
|---|---|---|---|---|---|
| `r1` | 02 / 高槽 1.0.18 | 低槽 `0x800000` | 低槽适配版（`a1015b21…`） | 01 | 高槽 1.0.18 |
| `r2`/`s`/`master` | 01 / 低槽 1.0.18 | 高槽 `0x4800000` | 高槽适配版（`25f6c495…`） | 02 | 低槽 1.0.18 |

步骤（骨架同 `docs/15` §3，从当前 1.0.18 状态出发，`prepare_overlay_1018.sh` 的
“当前系统→种子”逻辑通用）：

1. **全量只读备份**：`dd if=/dev/mtdX` 读出 mtd0–mtd14、mtd16 离机并核对哈希；
   overlay 备份 tar 离机（同 `docs/15` §3.3）。
   注意：试验会覆盖非活跃槽现有的 1.0.12，恢复镜像已备好（§首），但仍以设备自身备份为准。
2. **种子与演练**：跑 `prepare_overlay_1018.sh`（dry-run → `--apply`）→ 同值 flag 重启演练，
   确认 1.0.18 在种子 overlay 下 SSH/IP 正常、`confirmed` 不存在。
3. **写非活跃槽并回读**：`mtd -f -e /dev/mtd13 write <适配镜像> /dev/mtd13`，
   回读前 `0x13C0000` 字节 md5 必须等于对应镜像全量 md5；不一致禁止切 flag。
   （修正后哈希见 docs/21：s 高槽 `58a11ee90896c0c1bf5c68229e72d896`，r1 低槽 `e142b35c422eaf7f8185aa71b5652088`；
   r2/master 使用各自 `by-node/<节点>/` 镜像；旧 fix2 的 `25f6c495…`/`a1015b21…` 已作废。）
4. **切 flag、确认**：写新 flag（如 `s` 写 `bootflag_02.bin`）→ `sync; reboot` →
   浏览器/SSH 可达后在 **900 秒内**执行 `wta301-confirm.sh`（强烈建议同时挂串口日志留档）。
5. **验收清单**（新增项在前）：`uname` 为 Dec 4 2024 构建；`/proc/device-tree/model`
   = `AP-MP03.1`；`build_info` 230608 以外不能再出现（应为 241204）；
   `/lib/firmware/qcn6122/caldata_1.bin -> /tmp/qcn6122/caldata_1.bin` 存在（验校准补丁生效）；
   `iw dev` phy#0/phy#1 均在、2.4G/5G 接口 UP 且有广播；`lsmod` NSS/ECM 齐全；
   LAN/WAN 口逐口 link；Web 200/403 符合角色；Mesh `status=yes`；
   外网 ping；二次冷重启后 `confirmed` 与配置仍在；观察系统时间/NTP。
6. **回滚路径**：900 秒未确认 → 看门狗写回旧 flag 并恢复旧 overlay；
   能进系统但功能异常 → `wta301-rollback-now.sh`；
   完全进不了用户态 → 只能 TTL 改 flag（本试验唯一“救砖”路径，见 §2 第 1 条）；
   恢复槽重建（把 1.0.12 恢复镜像刷回空槽）在能进任一现有系统时随时可用。
7. **推广门槛**：单台验收全过 + 24–48h 稳定，再逐台推广；任何一台异常先停、复盘后再决定。