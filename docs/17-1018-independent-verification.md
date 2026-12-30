# 17 1.0.18 实机结果独立复核（2026-12-30）

目的：独立核对四台 WTA301scv1（`r1`、`r2`、新节点 `s`、`master`）的无拆机刷写结果，
确认设备**真的运行官方 1.0.18 kernel + rootfs**，而不是只改了 `/etc/build_info.conf`、`oem.xml` 等版本字符串。

证据来源：

- 私有 OpenList `/WTA301-backup/no-teardown-run/` 下四台的 stage0–stage6 日志、apply.log、acceptance 日志与 overlay tar（含 `.sha256`）；
- 官方 `firmware/WTA301_telecom_v1.1_1.0.18.bin` 拆出的 `kernel.fit` / `rootfs.squashfs`；
- 官方 1.0.12 scv1 基线 `firmware/scv1-1.0.12-baseline/` 与 1.0.12 拆包结果；
- 槽镜像 `op_single_{high,low}_1.0.18_*.bin`（由官方 1.0.18 kernel/rootfs 封装，md5 见下）。

## 1. 逐台结果（来自原始日志）

| 节点 | 刷前 flag / 活跃槽 | 写入的非活跃槽 | 回读 md5（`mtd13` 前 0x13C0000） | 刷后 flag | 二次冷重启后 |
|---|---|---|---|---|---|
| `r1` | `01` / 低槽 | 高槽 `0x4800000` | `c8094208375bfacfab286b0dcbc47043`（高槽 1.0.18 镜像） | `02` | flag `02`，仍 1.0.18 |
| `r2` | `02` / 高槽 | 低槽 `0x800000` | `affec9f9d375040340d3fc4b86ee663a`（低槽 1.0.18 镜像） | `01` | flag `01`，仍 1.0.18 |
| `s` | `02` / 高槽 | 低槽 `0x800000` | `affec9f9d375040340d3fc4b86ee663a` | `01` | flag `01`，仍 1.0.18 |
| `master` | `02` / 高槽 | 低槽 `0x800000` | `affec9f9d375040340d3fc4b86ee663a` | `01` | flag `01`，仍 1.0.18 |

四台 acceptance 日志共同项：

- 内核：`Linux (none) 4.4.60 #1 SMP PREEMPT Thu Jun 8 18:23:11 CST 2023 armv7l`
- `BUILD_DATE=230608`，`SYS_SOFTWARE_REVISION=0x50010012`
- `oem.xml`：`<device name="WTA301v1">`，`prodId=0x30101141`，`facIp=192.168.2.1`
- `boot_flag` 与上表一致；`/etc/wta301-trial/confirmed` 存在且二次重启后保留
- Dropbear 22 监听并可 root 登录；80/443 监听；`/etc/profile` 中 `psh` 计数 0
- `lsmod`：`ecm 810712`、`qca_mcs 47191`、`qca_nss_pppoe 6505`、`qca_nss_drv 724818`、
  `qca_nss_dp 42088`、`rtl8367sc_gsw 401905`、`qca_ssdk 415567`
- 2.4G/5G 接口 UP；默认网关与 `223.5.5.5` ping 通；Mesh：`master=controller`，其余三台 `agent`，`status=yes/roaming=yes`
- overlay 状态：`/tmp/overlay/root/etc/config` 为空；旧 1.0.12 配置/脚本位于隔离目录
  `/tmp/overlay/root/wta301-1012-backup/<ts>/`；旧 `noelink/nocloud/safety` 未运行；`elinkclt/appd/qlink` 由 1.0.18 启动
- 四台 overlay tar 的 sha256 与随附 `.sha256` 文件逐一核对通过（私有归档中）

## 2. 为什么不是“只刷版本号”

### 2.1 内核编译时间与官方 1.0.18 完全一致，且不同固件分支不同

从官方包内的 FIT `kernel@1`（LZMA）解压得到的内核版本串：

| 官方包 | 内核版本串 |
|---|---|
| 1.0.18（`WTA301_telecom_v1.1_1.0.18.bin`） | `Linux version 4.4.60 ... #1 SMP PREEMPT Thu Jun 8 18:23:11 CST 2023` |
| 1.0.12（scv1 基线） | `Linux version 4.4.60 ... #1 SMP PREEMPT Thu Dec 28 12:53:19 CST 2023` |

四台刷后 `uname -a` 均为 **Jun 8 18:23:11 CST 2023**，与官方 1.0.18 内核逐字一致；
`uname` 来自运行中的内核，改 `/etc` 或 `oem.xml` 改不了它。

### 2.2 槽镜像 = 官方 1.0.18 kernel.fit + rootfs.squashfs 原样封装

- `op_single_high/low_1.0.18_*.bin` 的 `+0x80000` 起与官方 1.0.18 `kernel.fit`
  （md5 `7e86e922a6fa83ae35bbfccb8a058667`，2,645,520 B）**逐字节相同**；
  `+0x7c0000` 起与官方 1.0.18 `rootfs.squashfs`
  （md5 `617ab93e8e291f862ca01dbaa5992af1`，12,320,768 B）**逐字节相同**；
- 高/低镜像整体 md5 分别为 `c8094208375bfacfab286b0dcbc47043` / `affec9f9d375040340d3fc4b86ee663a`；
- 四台设备在切 flag 前都执行了 `dd if=/dev/mtd13 bs=65536 count=316 | md5sum` 回读，
  结果与对应镜像 md5 **完全一致**；随后切 flag 并启动成功。
  → 写入非活跃槽并启动的确实是官方 1.0.18 的 kernel+rootfs 载荷，不是改过字符串的 1.0.12。

### 2.3 rootfs 侧的非版本号特征也全部变为 1.0.18

- 系统时间：四台 1.0.18 启动后均为 **2023-06-08 18:02:xx**（1.0.18 rootfs 文件时间戳），
  而 1.0.12 原厂为 2023-12-28；`confirmed` 文件时间也落在 2023-06-08。
- 模块：`lsmod` 的运行时 size 从 1.0.12 的 `ecm 794182` / `qca_nss_dp 40808` / `rtl8367sc_gsw 400760`
  变为 **`ecm 810712` / `qca_nss_dp 42088` / `rtl8367sc_gsw 401905`**，
  与官方 1.0.18 的 `.ko` 文件相对 1.0.12 均增大一致
  （文件大小：ecm 1,048,888 vs 1,028,360；qca-nss-dp 52,684 vs 51,300；rtl8367sc_gsw 491,560 vs 490,412；
  qca_ol 1,657,392 vs 1,656,992；umac 4,106,864 vs 3,961,896；wifi_3_0 1,018,008 vs 1,014,944）。
- 业务进程/默认行为：1.0.18 的 `appd`/`elinkclt`/`qlink`/`dms` 正常运行，旧 overlay 的
  `noelink`/`nocloud`/`safety` 未生效，`/etc/config` 为空（1.0.18 默认配置体系）；
  这不可能由只改 `build_info.conf`/`oem.xml` 得到。

### 2.4 OEM/版本元数据

`BUILD_DATE=230608`、`SYS_SOFTWARE_REVISION=0x50010012`、`WTA301v1` / `prodId=0x30101141` / `facIp=192.168.2.1`
与官方 1.0.18 的 `oem.xml`、`custom_model.xml`、`build_info.conf` 一致。
单这一项可以被伪造，但与 2.1–2.3 联合后不可能是仅改版本号。

## 3. 结论与遗留说明

- **结论：四台是真实刷入并运行官方 1.0.18 kernel + rootfs（A 组 DTB，与 scv1 硬件匹配），不是版本号伪装。**
- 小提示：
  - `r1/RESULT.md` 里“r2/master 未操作”是在 r1 完成当时写的；后续日志显示 `r2`、`s`、`master`
    已按同一流程完成并验收，以最新日志为准。
  - 1.0.18 是 `WTA301v1` 分支、构建 230608，早于 scv1 1.0.12（231228）；在 1.0.18 设备上做在线检查
    时云端仍按 scv1 通道下发 1.0.12 官方包，**不要点安装**（见 `docs/15` §4.3）。
  - 四台当前系统时间停在 1.0.18 rootfs 的 2023-06-08，NTP 尚未生效；属于观察项，不影响本次版本真实性判断。
  - 旧槽 1.0.12 未被改写；在未恢复出厂/未删除隔离目录前，仍可用 `/usr/local/sbin/wta301-rollback-now.sh` 回退。
