# 02 原厂固件逐包分析、OEM 分支与 DTB 矩阵

本文基于 5 个官方 `.bin`（用户提供 4 个 + 由设备 OTA 缓存取得的 scv1 1.0.12 官方整包 1 个）、
四台 `WTA301scv1`（`r1`、`r2`、新节点 `s`、`master`）的 1.0.12 原厂基线/实机结果，以及从各包 rootfs 中读出的
`conf/oem.xml`、`conf/custom_model.xml`、`etc/build_info.conf` 和 FIT 内的 DTB。

## 1. 固件清单

5 个官方包大小均为 17,302,016 B（`0x1080200`），都是 `55 AA 4C 5E` 易展工厂容器。

| 仓库文件 | 版本 | OEM / DTB 组 |
|---|---|---|
| `firmware/WTA301_scv1_1.0.12_official.bin` | 1.0.12 / 231228（2024-01-17） | `WTA301scv1` 官方整包；A 组 |
| `firmware/WTA301_telecom_v1.1_1.0.18.bin` | 1.0.18 / 230608 | `WTA301v1`；A 组 |
| `firmware/wta301e3tyv1_1.0.10.bin` | 1.0.10 / 240415 | `WTA301v1`；B 组 |
| `firmware/wta301e3tymesh3v1_2.0.2.bin` | 2.0.2 / 241204 | `WTA301v1`；B 组 |
| `firmware/wta301shv1_2.1.2_xiaoyi.bin` | 2.1.2 / 241204 | `WTA301v1`；B 组 |
| `firmware/scv1-1.0.12-baseline/kernel-1.0.12.fit` | 1.0.12 | `WTA301scv1`（4 MiB mtd5） |
| `firmware/scv1-1.0.12-baseline/rootfs-1.0.12.squashfs` | 1.0.12 | `WTA301scv1`（12 MiB mtd6） |

其中 `WTA301_scv1_1.0.12_official.bin` 来自 1.0.18 设备的在线更新缓存 `upgrade_info.download_url`
（TP-Link 官方下载地址，见 `11-ota-cloud-endpoints.md`）；拆包出的 kernel FIT、rootfs 前 12 MiB 与
`scv1-1.0.12-baseline/` 逐字节一致。完整校验值（路径相对仓库根；由 `firmware/{MD5SUMS,SHA256SUMS}.txt` 维护）：

```text
MD5:
8427feedd77c3b481c0a46fc8d1cbbab  WTA301_scv1_1.0.12_official.bin
089f6d2a9ca3eb752274c6af3f469006  WTA301_telecom_v1.1_1.0.18.bin
8fd62b68fc0d25d8bfe10d29300bec2f  wta301e3tyv1_1.0.10.bin
412eed6d132639db3f403844c1f53831  wta301e3tymesh3v1_2.0.2.bin
01b2ce9ed80c5edfbba7c7a55727c16c  wta301shv1_2.1.2_xiaoyi.bin
a81120599dc96e4107f0070ee8835207  kernel-1.0.12.fit
2c36e5412ed799d9517bdd7c099c0645  rootfs-1.0.12.squashfs

SHA-256:
afb88316e201318488c92d79b2f5fecec637d857e605a836fe6cfcb8f81d2356  WTA301_scv1_1.0.12_official.bin
9d0b56bb716823c419accc051165fd488510e906b60ef1ae1ee4f6e1a0e373bb  WTA301_telecom_v1.1_1.0.18.bin
93e2124da51ce9fb71778e3b56c1fcdec03b81c6e9f841b8d54968bcfab49b4c  wta301e3tyv1_1.0.10.bin
80f16358051c8262f494d8b1168dfd346432085f32d421e4b3e4507e6909d373  wta301e3tymesh3v1_2.0.2.bin
e6795a6a6cc6d2e9d7052d7a6e6fd9addc76f25b1ee41d9aafd58c4d8bf6bd85  wta301shv1_2.1.2_xiaoyi.bin
514bd40bf80d39cb646c659d7be4935f457ca0f9f351ff63ee4036197fe7cc5e  kernel-1.0.12.fit
04db547b64dbdac3dce16378c7e013de87aac41d392d7a30f3b61fcc3100e347  rootfs-1.0.12.squashfs
```

## 2. 官方 `55 AA 4C 5E` 容器格式

5 个包的布局一致：

```text
偏移         大小/内容
0x000000     0x200    容器头（magic 55 AA 4C 5E；不是 Flash 槽头 55 AA 9D D1）
0x000200     0x60000  LZMA-Alone 二级 u-boot（解压 372,268 B = 0x5AE2C）
0x060200     0x40000  kernel FIT（实际长度 totalsize ≤ 0x285e10，后补 0xFF 到 0x460200）
0x460200     …        rootfs SquashFS 4.0 / xz / 256 KiB block；尾部 0xFF 填充
```

容器头观察（16 字节对齐差异）：

| 偏移 | 观察 |
|---|---|
| `0x00..0x1f` | 5 个包完全相同（`00000100 55aa4c5e 831f534b a1f8f7c9 18df8fbf 7da1aa55 02000000 0000000f`） |
| `0x20..0x9f` | 每包不同（32 字节 ×4 的摘要/签名类数据，未逐字段命名） |
| `0xa0..0xaf` | 每包不同的小版本/标志类数据（如 `0001000d fff80000…`；完整表见 `09-appendix-data.md` §5） |
| `0xb0..` | 签名/证书/保留区；1.0.18 数据延伸超过 0x190，2.1.2 在 0xf0 后为 0；具体编码未完全逆向 |

拆包/查看命令：

```bash
python3 tools/firmware_inspect.py firmware/WTA301_scv1_1.0.12_official.bin
python3 tools/firmware_inspect.py firmware/WTA301_telecom_v1.1_1.0.18.bin
python3 tools/firmware_inspect.py firmware/wta301e3tymesh3v1_2.0.2.bin --extract /tmp/wta301-2.0.2
# 得到 u-boot.lzma / kernel.fit / rootfs.squashfs；rootfs 用 unsquashfs 解开
```

注意：官方包里的 u-boot 是**二级 u-boot（normal_boot）**的 LZMA 压缩体；容器中的 rootfs 是完整 SquashFS。
把官方包整包写 Flash 一定错误——必须拆出 kernel/rootfs 再按槽几何拼槽镜像并重算槽头。

## 3. 逐包技术数据

```text
版本   u-boot 版本串（解压 md5）                               FIT totalsize  rootfs bytes_used
1.0.12 U-Boot 2016.01 (Dec 28 2023 12:39:19) / 4ae4df01…       0x27a034       0xaadfda (1390 inodes)
1.0.18 U-Boot 2016.01 (Jun 08 2023 18:06:09) / a428942b…       0x285e10       0xba51dc (1421 inodes)
1.0.10 U-Boot 2016.01 (Apr 15 2024 10:09:58) / fa019fc0…       0x278ba8       0xa817c6
2.0.2  U-Boot 2016.01 (Dec 04 2024 17:42:55) / 442955ce…       0x2859f8       0xbae8a5
2.1.2  U-Boot 2016.01 (Dec 04 2024 16:23:04) / 26e1c404…       0x2859c0       0xbc0d41
```

完整 u-boot 解压 md5：

```text
1.0.12  4ae4df017ec73002ccfd69eff0c681b4
1.0.18  a428942bb19166d83a9cca6194e4dd19
1.0.10  fa019fc052acdac3ee220b5f231880e8
2.0.2   442955cea38dcd0e42a632927ab9a1a2
2.1.2   26e1c4048610de8d373d717043a634c0
```

- 所有包内核都是 Linux 4.4.60 arm32 QSDK；rootfs 都是 SquashFS 4.0 / xz / 256 KiB；都含 NSS 栈
  （`qca-nss-drv.ko`、`qca-nss-dp`、`ecm`、`rtl8367sc_gsw.ko`、`qca-ssdk`、`qca-nss0-retail.bin`）和
  `IPQ5018/bdwlan.b10`、`qcn6122/bdwlan.b50`。
- 1.0.12（官方整包与基线逐字节一致）rootfs mkfs 时间 2023-12-28；1.0.18 为 2023-06-08；1.0.10 为 2024-04-15；2.0.2/2.1.2 为 2024-12-04。
- 1.0.18 的 FIT 内 `kernel@1` 长度 2,467,798 B，LZMA 解压后约 6.88 MB；1.0.12 `kernel@1` 长度 2,419,194 B。
- 1.0.12 官方整包拆包：u-boot 解压 md5 `4ae4df017ec73002ccfd69eff0c681b4`（U-Boot 2016.01 Dec 28 2023 12:39:19）、
  kernel FIT md5 `a81120599dc96e4107f0070ee8835207`、rootfs 前 12 MiB md5 `2c36e5412ed799d9517bdd7c099c0645`，
  `bytes_used=0xaadfda`，与 `scv1-1.0.12-baseline/` 一致；它是 `WTA301scv1` 官方整包。

## 4. OEM 分支与 `oem.xml`

| 版本 | `oem.xml` device | prodId |
|---|---|---|
| 1.0.12（四台 scv1 / 官方整包） | `WTA301scv1` | `0x30101151` |
| 1.0.18 | `WTA301v1` / `wta301v1`（WMA301 包） | `0x30101141` / `0x30101061` |
| 1.0.10 | `WTA301v1` | `0x30101041` |
| 2.0.2 | `WTA301v1` | `0x30101041` |
| 2.1.2 | `WTA301v1` | `0x30101071` |

> **WMA301 两包核对注记（2026-12-30，用户提供，未入仓）**：
> `wma301fjv1_cn_1_0_8_up_boot(230407)_2023-04-07_16.07.48.bin`（md5 `b1fc1d4d73a5dd2676d815605a9640fd`）
> 与 `wma301shav1_cn_1_0_12_up_boot(240119)_2024-01-19_10.50.41.bin`（md5 `e0fc72ffa57c37ceaee221c27fa1ee47`）：
> `oem.xml` device=`wma301v1`、modelName=`WMA301`、prodId=`0x30101061`、`modelVer=1.1`（`custom_model.xml`
> 的 hwVersion 同为 1.1、cpuModel 同写 `IPQ0509`，与 WTA301 一样不能区分硬件）；`domainName=tplogin.cn`、
> `multiDomainName` 含 `cmcc.wifi`，即中国移动定制。FIT 的 3 个 FDT md5 为 B 组
> （`mp03.1=7b5f60d9818c…`、`mp02.1=a82f281822e4…`、`mp03.3=2b963921f063…`），与 WTA301 电信魔方 v1.1
> 实机（A 组 `A-MP03.1`：IPQ5018 内置 2.4G + 单 QCN6122 5G）**不是同一板级配置**，不能互刷；其内核构建时间
> 分别为 Apr 7 2023 与 Jan 19 2024。

`custom_model.xml` 与 OEM 配置差异：

- `custom_model`：1.0.12 = `wta301scv1`；1.0.18 / 1.0.10 / 2.0.2 = `wta301e3tyv1`；2.1.2 = `wta301shv1`。
- 1.0.12：`oem.xml` 无 `facIp`；reboot/reset/upgrade 超时 45/50/125。
- 1.0.18：新增 `facIp=192.168.2.1`、`facMask`、`etherPortLayout`、`wanPort*`、`smbCloud*`；超时 105/110/185。
- 1.0.10：超时 45/50/125；无 `facIp`。
- 2.0.2 / 2.1.2：`facIp=192.168.2.1`；超时 105/110/185。

- 四台实机（刷前）`oem.xml` 的 `prodId=0x30101151`；5 个官方包中只有 `WTA301_scv1_1.0.12_official.bin`
  （`WTA301scv1`）与它相同，其余 4 个（1.0.18/1.0.10/2.0.2/2.1.2）都不等于它。官方 Web 升级器（`dms`）会做
  productId/HwID/FwID/RSA 等校验，所以这 4 个分支包在官方 Web 都会被拒（scv1 1.0.12 官方包也仍受官方升级流程约束）。
- 1.0.18 相对 1.0.12 在 `oem.xml` 中只新增/改动了上表这些字段，`fullName/modelName/modelVer/domainName/oemId` 一致：

```text
prodId: 0x30101151 → 0x30101141
rebootTime/resetTime/upgradeTime: 45/50/125 → 105/110/185
only in 1.0.18: etherPortLayout, facIp=192.168.2.1, facMask,
                smbCloudSefDomain, smbCloudSrvDomain,
                wanPortIndexList, wanPortRateDescList, wanPortRateList
only in 1.0.12: (无)
```

- `custom_model.xml` 里各包 `hwVersion=1.1`、`cpuModel=IPQ0509`；实际硬件是 IPQ5018（`oem.xml` 的 cpuModel 与实机 SoC 名称不一致是原厂写法/料号差异）。

## 5. DTB 矩阵（决定兼容性的核心）

每个 kernel FIT 含 3 个 FDT：`fdt@mp03.3`、`fdt@mp03.1`、`fdt@mp02.1`，`default=config@mp02.1`。
实际运行的是 `config@mp03.1`（原厂二级 u-boot 按板型选，不是 FIT default）。

| 节点 | A 组：1.0.12 scv1 / 1.0.18 | B 组：1.0.10 / 2.0.2 / 2.1.2 |
|---|---|---|
| `fdt@mp03.3` | `2b963921f063` | `2b963921f063`（各组相同） |
| `fdt@mp03.1` | `41c65dea7125` | `7b5f60d9818c` |
| `fdt@mp02.1` | `3dfa08fa5913` | `a82f281822e4` |

完整 md5：

```text
MP03.3（全部相同） 2b963921f0630a2363a4b12d054e4a81
A 组 MP03.1        41c65dea7125798c3ad273f2d1136e41
A 组 MP02.1        3dfa08fa59137b3b2ffd00561895dbf1
B 组 MP03.1        7b5f60d9818c248995c55ac33bf44f85
B 组 MP02.1        a82f281822e4ddd9f808e967e9bb0e04
```

- **1.0.18 的 3 个 DTB 与 1.0.12（官方整包/基线）逐字节相同**，是用户提供的 4 个分支包中唯一与 scv1
  硬件描述匹配的官方包；2026-12-30 四台实机均已刷入并运行 1.0.18（见 `15`、`17`）。
- 1.0.10 / 2.0.2 / 2.1.2 的 DTB 彼此一致，但属于另一套板型配置。

### 5.1 scv1 `MP03.1` 与 2.0.2 `MP02.1` 的主要差异

2.0.2 三个 DTB 都不同于 scv1；其中 `MP02.1` 与实机功能骨架最接近，但仍有 GPIO/PHY 等差异：

| 项目 | 实机 1.0.12 MP03.1 | 2.0.2 MP02.1 |
|---|---|---|
| 根 model | `...IPQ5018/AP-MP03.1` | `...IPQ5018/AP-MP02.1` |
| switch-reset-gpio | GPIO29 | GPIO26 |
| WPS / Reset 键 | GPIO31 / GPIO32 | GPIO17 / GPIO20 |
| PHY reset（mdio@90000） | GPIO39 | 无该属性 |
| PHY 节点 | phy@0..3（reg 0..3） | 仅 phy@0（reg 4） |
| UART pinctrl | GPIO20/21（uart0） | GPIO28/29（uart1） |
| `q6_mem_regions` | `0x4500000`（含第二颗 QCN6122 预留） | `0x3400000`（仅一套） |
| 额外 pinctrl | 无 btss/audio | `btss_pins`（GPIO4–7）、audio、I2C 改动 |
| switch LED 极性 | low | high |

而 2.0.2 的 `MP03.1`（u-boot 实际会选中的）错配更严重：`wifi1` disabled、wifi board_id `0x24`、仅 userpd1、
QCN9000 PCIe 开启、switch-reset GPIO27、WPS/Reset 23/24、无 mesh LED 19、reserved-memory 仅两块。
因此 **2.0.2 原包不能直接刷 scv1**；要适配需替换 FIT 的 `fdt@mp03.1` 并重算 FIT hash（本次未做）。

### 5.2 其他 DTB 观察

- `MP03.3` 在所有 5 个固件中唯一，特征是 `wifi3@f00000` ok、board_id 0x23/0x60（另一板型），不是 scv1。
- 1.0.12 的 `MP02.1` 也不是实机板型：双 QCN6122 都 ok、userpd3、dp1+dp2、macmode 0x0f、WPS34/LED30；
  它只是旧分析报告误当作“实机 A 套”的节点。

### 5.3 全部 DTB 硬件配置速查（5 种）

从 5 个官方包 + 1.0.12 备份里共能解出 5 个**互不相同**的 DTB（MP03.3 在两组里完全相同；1.0.12 官方整包与
基线/实机 DTB 相同）。它们代表固件覆盖的板级硬件配置，不等于零售型号数；具体市售硬件批次/料号无法仅凭这些包
给出完整总数。四台实机只验证了 `A-MP03.1` 这一种。

- **`A-MP03.1`**（1.0.12/1.0.18；四台实机）：wifi 0x10 + 单 QCN6122 0x50；单 dp；switch-reset GPIO29；
  macmode 0x0c；PHY reset GPIO39；4 个 PHY 节点；WPS31/Reset32/LED19。
- **`A-MP02.1`**（1.0.12/1.0.18）：双 QCN6122（wifi1 0x90 + wifi2 0x50 均 ok，userpd3）；dp1+dp2；
  macmode 0x0f；无 rtl-instace；PHY reset GPIO26；仅 1 个 PHY 节点；WPS34/LED30。
- **`A-MP03.3`**（全部固件）：QCN6122 0x60 + QCN9000（wifi3@f00000 ok，PCIe）；userpd1/2；dp1+dp2；
  macmode 0x0f；q6 region 0x3000000；有 qcn9000 PCIe 预留。
- **`B-MP03.1`**（1.0.10/2.0.2/2.1.2）：QCN6122 wifi1 disabled；QCN9000 wifi3 ok；wifi board_id 0x24；
  userpd1；单 dp；switch-reset GPIO27；macmode 0x0c；PHY reset GPIO39；4 个 PHY 节点；WPS23/Reset24；
  无 q6_mem_regions。
- **`B-MP02.1`**（1.0.10/2.0.2/2.1.2）：wifi 0x10 + 单 QCN6122 0x50；userpd1/2；单 dp；switch-reset GPIO26；
  macmode 0x0c；无 PHY reset；仅 1 个 PHY 节点；WPS17/Reset20/LED19；q6 region 0x3400000。

注意：

- 这些配置描述的是 DTB 里的硬件连接/使能（无线组合、GMAC 数、交换复位脚、PHY 节点、按键等），
  不能单凭一个属性就下结论“某种零售硬件一定存在/不存在”，但足以说明 **WTA301 不是单一硬件**。
- `oem.xml`/`custom_model.xml` 中的 `WTA301scv1`、`WTA301v1`、`wta301e3tyv1`、`wta301e3tymesh3v1`、`wta301shv1`
  是运营商/项目定制与软件分支，**不是硬件型号**；`cpuModel=IPQ0509` 在全部包里都写同样值，也不能用来区分硬件。
- 社区常说的“1.1 单/双屏蔽罩、IPQ0509/IPQ0518”等属于硬件批次/版本传闻；本档案能证实的是上述 5 种 DTB 配置
  以及四台实机属于 `A-MP03.1`（IPQ5018 + 单 QCN6122 + RTL8367S + 单 GMAC）。

## 6. 1.0.18 专题

### 6.1 与 1.0.12 的主要差异

| 项目 | 1.0.12 scv1（官方整包/基线） | 1.0.18 |
|---|---|---|
| 分支 | `WTA301scv1` / `0x30101151` | `WTA301v1` / `0x30101141` |
| 构建日期 | 2023-12-28（231228） | 2023-06-08（230608，更早） |
| 默认管理 IP | 无 `facIp`（实机由配置决定） | `oem.xml` 写 `facIp=192.168.2.1` |
| rootfs 文件 | 1390 inodes，used `0xaadfda` | 1421 inodes，used `0xba51dc`（12,210,652 B） |
| 文件变化 | 基线 | 337 个文件不同，另有 63 个仅 1.0.12、99 个仅 1.0.18 的条目（`diff -rq`） |
| 内核模块 | 34 个 `.ko` | 42 个 `.ko` |
| 插件 | 12 个，2020–2021，含 `wds` | 13 个，2022，含 `multiband_wds` 1.1.8、`wired_extender` 1.0.10 |
| NSS 固件 | `qca-nss0-retail.bin` md5 `1010192e…` | md5 `0a0d05f0…` |
| u-boot（包内） | 2023-12-28 / `4ae4df01…` | 2023-06-08 / `a428942b…`（更老，不刷它） |
| DTB | A 组 | A 组（3 个完全相同） |

### 6.2 1.0.18 根文件系统差异分布

```text
diff -rq 1.0.12 1.0.18：
Files differ 337（bin 59, conf 14, ctcap 9, etc 15, ini 2, ipks 3, lib 32, sbin 19, usr 167, web 17）
Only in 1.0.12：63 项（插件 10 个旧版、旧模块 br_guest_mark/iptv_port_detect/port_bind/
                sc_iptv_port_detect/url_redirect/wlan_access_mng_notify、旧 iptables 插件等）
Only in 1.0.18：99 项（新插件 2 个、新模块 8 个、新脚本 telnet_check.sh/eos_enable.sh、
                新配置模板等）
```

新增/删除的内核模块（`lib/modules/4.4.60`）：

```text
仅 1.0.18：br_ap_iptv, br_arp_defense, br_dhcp_filter, br_dhcpv6_filter, br_nd_filter,
           br_router_iptv, br_storm_control, front_vlan_filter, k_capwap, k_eventMngt,
           k_mwan_load_balance, k_wlan_assoc_info, wportal ...
仅 1.0.12：br_guest_mark, iptv_port_detect, port_bind, sc_iptv_port_detect,
           url_redirect, wlan_access_mng_notify ...
```

`/etc/modules.d/` 新增：`19-k_eventMngt`、`19-k_wlan_assoc_info`、`99-k_mwan_load_balance`；
去掉 `80-url_redirect`。

插件清单（文件名 `data/plugin/`）：

```text
1.0.12（12 个）：
ddns 1.0.8, dmz 1.0.6, guest_network 1.0.10, ip_mac_bind 1.0.10, permission 1.0.6,
reboot_timer 1.0.6, virtual_server 1.0.6, wds 1.0.0, wlan_access 1.0.10,
wlan_isolate 1.0.6, wlan_power 1.0.6, wlan_timer_switch 1.0.6

1.0.18（13 个）：
ddns 1.0.12, dmz 1.0.12, guest_network 1.1.4, ip_mac_bind 1.0.16,
multiband_wds 1.1.8, permission 1.0.8, reboot_timer 1.0.6, virtual_server 1.0.14,
wired_extender 1.0.10, wlan_access 1.1.6, wlan_isolate 1.0.6,
wlan_power 1.1.2, wlan_timer_switch 1.1.2
```

### 6.3 “支持易展 2.0”的证据

1.0.18 `bin/dms` 中有 1.0.12 没有的字符串：

```text
New re is mesh2.0 device, do not send joinRequest for it!
error code CW_ERROR_MESH2_QUIT
error code CW_ERROR_MESH2_REJECT
get mesh2 join type failed
```

1.0.12 的 `dms` 中没有这些字符串；加上插件差异（`multiband_wds`、`wired_extender`），
可以认为“1.0.18 属于带易展/Mesh 2.0 逻辑的分支”。另外 1.0.18 仍保留 mesh1.0 兼容分支：

```text
cap is mesh1.0 dev, do not support client ucast key
```

外部资料（TP-Link/电信“WTA301 搭配 AC 一体机易展 2.0 配置指导”，2024）也明确写明
WTA301 电信 1.1 升级到 1.0.18 后支持易展 2.0（搭配 AC 一体机）。2026-12-30 的实测/复核结果：

- **1.0.18 在 scv1 硬件上运行正常**：四台（`r1`、`r2`、`s`、`master`）均完成无拆机刷入、确认与二次冷重启；
  `WTA301v1` 用户态在 scv1 的 `factory_info`/prodId 下可正常启动，LAN IP、SSH/root、Web 服务端口、NSS/ECM、
  2.4G/5G 与 Mesh 控制面（master controller + 三台 agent）均正常，详见 `15-no-teardown-field-report.md`。
- **不是“只改版本号”**：内核版本串 `Thu Jun 8 18:23:11 CST 2023`、写入槽与官方 1.0.18 `kernel.fit`+`rootfs.squashfs`
  逐字节一致、模块大小/系统时间/OEM/业务进程均切换到 1.0.18，详见 `17-1018-independent-verification.md`。
- **overlay 兼容性**：原厂旧 1.0.12 overlay 需先备份并隔离，使用干净种子 overlay（passwd/shadow/group/profile +
  dropbear + 看门狗）启动 1.0.18；不能把旧 1.0.12 的 `libubox.so` 覆盖到 1.0.18 自带版本。实际路径/流程见 `15`。
- **仍然未知/需观察**：1.0.18 节点与 1.0.12 节点混合组网（本次四台全部升到 1.0.18，未测混网）；
  新 NSS 固件在长期高负载下的吞吐/稳定性；NTP 未生效（系统时间停在 1.0.18 构建日 2023-06-08）。

### 6.4 rootfs 体积限制

1.0.18 rootfs `bytes_used=0xba51dc`（12,210,652 B），距 12 MiB 槽上限（12,582,912 B）约 372 KB 余量。
用 `mksquashfs 4.6.1` 加入 dropbear 重压缩后为 12,685,312 B，超出槽上限 102,400 B。
因此 1.0.18 槽镜像采用**原样官方 rootfs**，未改内容；SSH 访问依赖干净种子 overlay（保留 dropbear/账号）。
实机写入的槽镜像与官方 1.0.18 `kernel.fit`/`rootfs.squashfs` 逐字节一致（见 `17`）。

### 6.5 2.1.2（小翼）与 2.0.2（电信）逐项对比（2026-12-30 本机实测）

结论先行：**2.1.2 不是 2.0.2 的大版本升级，而是同一天构建的另一 OEM 定制版**
（prodId `0x30101071`，文件名 `wta301shv1`）；内核、模块、NSS 固件与功能集基本相同，
多的是小翼/上海电信相关的用户态模块。

| 项 | 2.0.2 | 2.1.2 | 说明 |
|---|---|---|---|
| BUILD_DATE | 241204（17:38） | 241204（16:19） | 同一天构建，2.1.2 还早约 80 分钟 |
| SYS_SOFTWARE_REVISION | `0x50020002` | `0x50020102` | 仅尾部修订号不同 |
| 内核版本串 | Dec 4 18:00:10 2024 | Dec 4 16:40:10 2024 | 同 gcc/同主机；解压后同为 6,880,324 B，仅 28,201 B 不同（约 0.4%） |
| DTB（3 个） | B 组 `7b5f60d9…/a82f2818…/2b963921…` | **完全相同** | 同一块 B 板描述 |
| `.ko` 模块清单 | 42 个 | **完全相同** | NSS/无线驱动无变化 |
| NSS 固件 `qca-nss0-retail.bin` | `aee6d596…` | **完全相同** | 无新固件 |
| 插件（13 个） | 同名单同版本 | **完全相同** | 无增删 |
| `oem.xml` | prodId `0x30101041` | prodId `0x30101071` | **全文只差这一行** |
| rootfs 文件树 | — | 与 2.0.2 无增删文件（`diff -rq` 共 216 个文件内容不同，以 busybox 重编译噪声为主；`usr` 134、`bin` 51） | — |
| `bin/dms` 大小 | 5,146,400 B | 5,373,608 B（+227,208 B） | 新增模块主要在 dms 内 |
| 新增用户态模块（`custom_model.xml`） | — | `sh_tel_client`（上海电信远程维护客户端，字符串 `[SH_TEL_LOG]`）、`speedtest`（测速）、`wps_config/status`、`wifi_switch`、`channel_utility`、`web/login_info` | `apdb.json` 仅产品 id 一个数不同 |
| Web 默认值 | `ELINK_DEFAULT_STATUS="on"` | `"off"`（`settings.js` 唯一差异） | 小翼版默认关 e-Link 展示 |
| 游戏口 / IPTV / 双 WAN 相关字符串 | `PORT_MNG_GAME_SECTION`、`gameConfigComplete`、`br_router_iptv` 等已存在 | 同样存在 | 论坛说的双 WAN/游戏口不是 2.1.2 独有，2.0.2 已带 |

适配构建（同 `build_slot_202adapted.py`，只是换输入包）：2.1.2 适配版双槽镜像离线构建并
`verify_slot_image.py` PASS（高槽 md5 `9c3271d8…`、低槽 `6adc0911…`，payload `de92939c…`），
**未上机**。因其多出上海电信客户端且无内核/驱动收益，试验优先级低于 2.0.2 适配版（见 `docs/04` §11）。

## 7. 官方 Web 升级器（`dms`）的校验

从 1.0.12 `bin/dms` 的字符串/逻辑确认存在：

```text
flashCheckRsaSign / rsaVerifySignByBase64EncodePublicKeyBlob
HTTPD: RSA SIGN is error / Rsa sign check error. / Rsa sign check pass.
Check product id failed. / Check firmware version error:%d
checkHwID / firmware support my HwID
checkFwID / getFwID / FwID return error / checkFwID return error   (1.0.18 dms 新增/更明确)
```

- `conf/flash_sign_pk.pem` 为 148 字节的 Microsoft `PUBLICKEYBLOB`：类型 RSA1、bitlen=1024、pubexp=65537；
  私钥不在设备里。`conf/priv-key.pem` 是 512-bit 设备身份密钥，不是固件签名私钥。
- **更正**：`dms` 中的 `Check pn failed.` 出现在 EasyMesh 加密报文（packet number / PN）上下文，并不是
  OEM PN 校验；此前文档把它列进固件升级校验是不准确的。固件升级相关的是 RSA 签名 + productId +
  `checkHwID`/`checkFwID`（HwID 为产线写入 `factory_info` 的数据，`MacTool` 字符串可见写入
  `PIN/DevID/hwIDDes/FlashSign` 等）。
- 结论：官方 Web 升级和原厂 failsafe 都要求 TP RSA-1024 签名 + productId/HwID/FwID 等匹配。
  **自编/官改包不可能从官方 Web 升级**；“免拆刷机”只能靠已 root 系统内的 mtd 或 TTL u-boot 写非活跃槽。
- **刷到 1.0.18 后机制未变，只是比对基准换了**：当前 rootfs 自报 prodId 为 `0x30101141`（`WTA301v1`），
  Web 升级仍查「RSA 签名 + prodId + HwID/FwID + 版本」。2.0.2（`0x30101041`）、2.1.2（`0x30101071`）
  与当前基准也不匹配，**不能从网页更新到 2.0.x**；唯一 prodId 对得上的官方包就是 1.0.18 本身。
  另 HwID/FwID 来自产线 `factory_info`，不会因刷 rootfs 而改变（见 FAQ「强刷 1.0.18 后能切换 OEM…」）。
  即使绕过校验写槽，2.0.x 的 B 组 DTB 在本机（A 组板）上启动也会错配（见 §5）。

## 8. 兼容性结论

| 目标 | 结论 | 关键依据 |
|---|---|---|
| 四台 scv1 刷前原厂 1.0.12 | 基线（现均已切到 1.0.18） | 2026-12-23 三台备份 kernel/rootfs/u-boot 逐字节一致；新节点 `s` 同分支；scv1 1.0.12 官方整包拆包与基线一致 |
| 1.0.18 原样 kernel+rootfs → 非活跃槽 | **2026-12-30 四台实机验证通过** | DTB 完全相同；槽镜像 = 官方 kernel+rootfs；四台二次冷重启/SSH/NSS/Wi-Fi/Mesh 正常（`15`、`17`） |
| 1.0.10 / 2.0.2 / 2.1.2 原包 | 不可直接用于 scv1；网页升级到 2.0.x 亦不可行 | DTB 为 B 组；MP03.1 错配；MP02.1 有 GPIO/PHY 等差异；prodId 与 scv1(0x…151) 及现 1.0.18(0x…141) 均不匹配 |
| WMA301 两包（1.0.8 fj / 1.0.12 sha，2026-12-30 核对） | 不可直接用于本机 | 另一型号 `wma301v1` / prodId `0x30101061`（移动定制，`domainName=tplogin.cn`、`multiDomainName` 含 `cmcc.wifi`）；hwVersion 虽同为 1.1，但 DTB 为 B 组（与 1.0.10/2.0.2/2.1.2 相同），与本机 A-MP03.1 板不一致，详见 §4 表下注 |
| 2.0.x + 适配 DTB | **离线已构建并自检通过，未上机**（2026-12-30） | 2.0.2 FIT 的 3 个 FDT 全部换成 1.0.18 的 A 组并重算 crc32+sha1 哈希（`official-mod/scripts/build_slot_202adapted.py`，双槽镜像 `verify_slot_image.py` PASS）；kernel@1 与 2.0.2 rootfs 原样。网页升级不行（prodId `0x30101041` ≠ 当前 `0x30101141`），只能槽刷；上机风险见 `docs/08` FAQ |
| 官方 Web 刷自编/官改包 | 不可能 | RSA-1024 + productId/HwID/FwID |
| scv1 1.0.12 官方整包 | 分支匹配、与基线一致 | 由 OTA 缓存取得，prodId `0x30101151`；在线更新会提示安装它（1.0.18 上不要点） |

数据来源：`firmware/` 的 5 个官方包拆包结果、四台实机/1.0.12 备份、`tools/firmware_inspect.py` 输出、各包 rootfs 的
`conf/oem.xml` 与 `etc/build_info.conf`、`15-no-teardown-field-report.md`、`17-1018-independent-verification.md`。
未验证/开放项见 [`07-evidence-index.md`](07-evidence-index.md) §6。
