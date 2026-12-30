# 15 无拆机 1.0.18 实机执行记录与推广说明（2026-12-30）

> 结论：**无拆机、无 TTL 的 1.0.18 槽写入方案已在四台 WTA301scv1 实机上全部验证通过。**
> 四台设备（`r1`、`r2`、新节点 `s`、`master`）均完成 overlay 备份、同值 flag 演练、
> 非活跃槽写入回读、切 flag、900 秒内确认和二次冷重启验收；最终全部运行 1.0.18，
> SSH/root 保留，NSS/ECM、2.4G/5G Wi-Fi、互联网和 Mesh 控制面正常。

> 本文只记录可复现的方法、哈希与结果，设备唯一标识（MAC/SN/CTEI、口令、哈希、完整备份、
> overlay tar 与原始日志）不进入公开仓库。

---

## 1. 与评估文档（docs/13、docs/14）的实机差异与修正

实机执行前只读核对发现三处与原方案假设不同，已固化进更新的 `tools/prepare_overlay_1018.sh`：

1. **实际 overlay upperdir 是 `/tmp/overlay/root`，不是 `/overlay`**
   - 原厂 1.0.12 的 `40_mount_jffs2` 把 ubi0_0 挂到 `/tmp/overlay`，`70_pivot_jffs2_root`
     以 `/tmp/overlay/root` 为 upperdir；1.0.18 rootfs 的这两个 preinit 脚本与 1.0.12 完全相同。
   - `/overlay` 是空目录。脚本现在从 `/proc/mounts` 的 `upperdir=` 自动解析，并同步修正
     生成的 `wta301-restore-old.sh` 内的 overlay 路径。
2. **原厂 scv1 没有 `/etc/config/network` / `/etc/config/dhcp`**
   - 原厂配置是 JSON 体系（运行时在 `/tmp/etc/config/*.json`），LAN/IP/工作模式持久化在共享
     UBI 配置卷 `/dev/ubi1_0`（mtd3 `config`，253,952 字节），不在 per-slot overlay 中。
   - 切槽不写 mtd3，四台切到 1.0.18 后 LAN IP、网关、DNS 保持不变；新槽 rootfs 仍生成
     同样的网络配置。准备脚本在 `/etc/config` 不存在时不再视为异常。
3. **不能把 1.0.12 的 libubox 复制进共享 overlay 覆盖 1.0.18 自带版本**
   - 1.0.12 与 1.0.18 的 `/usr/lib/libubox.so` 大小同为 38,200 B 但 md5 不同；两者均导出
     `md5_begin/md5_hash/md5_end/md5sum`。脚本跳过 `*/libubox.so*`，各槽使用自己 rootfs 的库，
     `mtd` 在 1.0.18 下可正常工作。

## 2. 实机结果总览

| 节点 | 刷前 `boot_flag` / 活跃槽 | 写入的非活跃槽 | 使用镜像（md5） | 刷后 `boot_flag` | 最终版本 |
|---|---|---|---|---|---|
| `r1` | 01 / 低槽 1.0.12 | 高槽 `0x4800000` | `op_single_high_1.0.18_0x4800000.bin`（`c8094208375bfacfab286b0dcbc47043`） | 02 | 1.0.18 / 230608 |
| `r2` | 02 / 高槽 1.0.12 | 低槽 `0x800000` | `op_single_low_1.0.18_0x800000.bin`（`affec9f9d375040340d3fc4b86ee663a`） | 01 | 1.0.18 / 230608 |
| `s`（新节点） | 02 / 高槽 1.0.12 | 低槽 `0x800000` | 同上（`affec9f9d375040340d3fc4b86ee663a`） | 01 | 1.0.18 / 230608 |
| `master` | 02 / 高槽 1.0.12 | 低槽 `0x800000` | 同上（`affec9f9d375040340d3fc4b86ee663a`） | 01 | 1.0.18 / 230608 |

公共结果：

- 内核 `4.4.60 #1 SMP PREEMPT Thu Jun 8 18:23:11 CST 2023 armv7l`；`BUILD_DATE=230608`；
  `SYS_SOFTWARE_REVISION=0x50010012`；OEM `WTA301v1` / prodId `0x30101141` / facIp `192.168.2.1`。
- 每台写入后回读 `dd if=/dev/mtd13 bs=65536 count=316` 的 md5 均与所用镜像一致。
- 每台首次登录 1.0.18 后立即执行 `/usr/local/sbin/wta301-confirm.sh`，`/etc/wta301-trial/confirmed`
  已写入并在二次冷重启后保留。
- 四台最终均保留 Dropbear 22 端口与 root 原口令登录，`/etc/profile` 中 `psh` 计数为 0；
  80/443 监听（RE/agent 模式 Web 返回 403，master Web 200）；23/2323 不再监听。
- 四台均加载 `ecm`、`qca_mcs`、`qca_nss_pppoe`、`qca_nss_drv`、`qca_nss_dp`、`rtl8367sc_gsw`、`qca_ssdk`；
  2.4G/5G 接口 UP，默认网关和 `223.5.5.5` ping 正常。
- Mesh：`master` 为 controller，其余三台为 agent，四台 `ctcapd.wifi.mesh get` 均为
  `status=yes`、`roaming=yes`；有线回传 1000M；master 能看到其余三台桥 MAC 且互 ping 正常，
  master 拓扑中 2.4G 有已连接客户端。

## 3. 单台标准流程（四台均按此执行）

### 3.1 前置只读确认

```sh
head -c 8 /dev/mtd14 | hexdump -C
# 01 = 低槽活跃，目标高槽（写 02）；02 = 高槽活跃，目标低槽（写 01）
dd if=/dev/mtd13 bs=1 count=224 2>/dev/null | hexdump -C
# +0x50 必须与目标槽几何一致：低槽 00 80 00 00，高槽 04 80 00 00
# +0x90 必须等于目标槽 u-boot md5：三台非活跃槽均为 6a7785105b00d32ebf174f095ea51f32
awk '/overlay/ && /upperdir=/{print}' /proc/mounts      # upperdir 应为 /tmp/overlay/root
ls -l /usr/sbin/dropbear /etc/init.d/dropbear /etc/passwd /etc/shadow
```

另外确认：目标槽镜像、`mtd`、`bootflag_01.bin`、`bootflag_02.bin` 的 md5/sha256 与
`official-mod/tools`、`official-mod/README.md`、`docs/07-evidence-index.md` 中记录的一致；
`/tmp/mtd` 能打印 usage。任何一项不符即停止。

### 3.2 资产上传与 dry-run

```sh
# 把 prepare_overlay_1018.sh、mtd、bootflag_01.bin、bootflag_02.bin、目标槽镜像放到 /tmp
chmod 755 /tmp/mtd /tmp/prepare_overlay_1018.sh
sh /tmp/prepare_overlay_1018.sh
```

dry-run 必须打印 `boot_flag=... => OLD=.. NEW=..`、`asset md5 OK`、`dropbear=... ; /etc/init.d/dropbear present`、
真实 upperdir `/tmp/overlay/root` 与 `DRY-RUN only; nothing changed`。

### 3.3 `--apply`、备份离机与上传

```sh
sh /tmp/prepare_overlay_1018.sh --apply
```

脚本把整份 overlay 打包到 `/tmp/overlay_backup_<ts>.tar.gz`，旧内容移到
`/tmp/overlay/root/wta301-1012-backup/<ts>/`，在 upperdir 写入干净种子（passwd/shadow/group/profile、
dropbear 及其依赖、`/usr/local/sbin/mtd`、看门狗、旧的 `bootflag_old.bin`）。

把 tar 通过 `nc` 流式传回 PC（可配合 `tools/recv_overlay_backup.py` 接收并打印 md5），
两端核对 md5 后上传到私有归档 `/WTA301-backup/no-teardown-run/<节点>-<ts>/`；确认上传成功前不写 flash。
本次已验证种子 `/etc/rc.d` 只有 `S60dropbear`、`S99wta301-trial-rollback`，`/etc/config` 为空，
`confirmed` 不存在，`profile` 中 `psh` 计数为 0。

### 3.4 同值 `boot_flag` 演练（必须做）

```sh
# 若当前是 02（r2/s/master）：写 bootflag_02.bin 后重启
/tmp/mtd -f -e /dev/mtd14 write /tmp/bootflag_02.bin /dev/mtd14
# 若当前是 01（r1）：写 bootflag_01.bin 后重启
head -c 16 /dev/mtd14 | hexdump -C    # 必须仍是原值
sync; reboot
```

重启后验证旧 1.0.12 在干净 overlay 下正常启动、SSH 可登录、LAN 配置/IP 保持原值、
`/etc/wta301-trial/config` 正确且无 `confirmed`。失败则停止，不进入写槽。

### 3.5 写非活跃槽并回读

```sh
# r1（高槽）
/tmp/mtd -f -e /dev/mtd13 write /tmp/op_single_high_1.0.18_0x4800000.bin /dev/mtd13
sync
dd if=/dev/mtd13 bs=65536 count=316 2>/dev/null | md5sum
# 必须 = c8094208375bfacfab286b0dcbc47043

# r2 / s / master（低槽）
/tmp/mtd -f -e /dev/mtd13 write /tmp/op_single_low_1.0.18_0x800000.bin /dev/mtd13
sync
dd if=/dev/mtd13 bs=65536 count=316 2>/dev/null | md5sum
# 必须 = affec9f9d375040340d3fc4b86ee663a
```

回读不一致时**只重启回旧槽，不写 mtd14**。本次 r1 第一次合并命令未产生输出，立即回读确认 mtd13
仍是旧值，随后改为把 mtd 日志重定向到 `/tmp` 文件重新执行成功；未在未校验状态下切 flag。

### 3.6 切 flag、首次登录确认、二次重启

```sh
# r1：写 bootflag_02.bin；r2/s/master：写 bootflag_01.bin
/tmp/mtd -f -e /dev/mtd14 write /tmp/bootflag_02.bin /dev/mtd14   # 或 bootflag_01.bin
head -c 16 /dev/mtd14 | hexdump -C
sync; reboot
```

重启后 SSH 重新可达（约 35–70 秒），立即登录并确认：

```sh
/usr/local/sbin/wta301-confirm.sh
cat /etc/wta301-trial/confirmed
```

随后用 `tools/post_flash_acceptance.sh` 采集版本、flag、SSH、网络、NSS、Wi-Fi、Mesh 证据；
再做一次 `sync; reboot` 复验版本、flag、confirmed、IP、外网和 Wi-Fi，确认 1.0.18 稳定。

## 4. 实机观察与常见疑问

### 4.1 恢复出厂设置后会回到 1.0.12 吗？

**不会。** `boot_flag` 决定启动槽，恢复出厂只清配置和 overlay（rootfs_data），不修改 mtd14；
四台当前都指向 1.0.18 所在槽（r1 高槽 02，其余三台低槽 01），所以恢复出厂后仍启动 1.0.18。
但会清除：

- overlay 内的 Dropbear、root 原口令、`wta301-confirm.sh` 确认文件和看门狗、设备内
  `/tmp/overlay/root/wta301-1012-backup/<ts>/` 旧 overlay 备份；
- 当前 Mesh/AP 配置和管理 IP，1.0.18 默认管理 IP 以 OEM `facIp=192.168.2.1` 为准；
- 之后无法再通过 SSH 直接使用 `wta301-rollback-now.sh` 回 1.0.12；旧槽 1.0.12 仍在非活跃槽，
  但回退需要重新 root 写 `boot_flag` 或 TTL。离机备份的 overlay tar/完整分区备份不受影响。

### 4.2 网页管理里为什么没有“易展2 / IPTV / 双 WAN”？

- **易展2**：1.0.18 的 dms/固件字符串与插件包含 Mesh 2.0 逻辑，但 WTA301 OEM Web 没有单独叫
  “易展2”的菜单；页面仍是“易展 / EasyMeshFunction / MeshTopo / 一键配对”等。当前 Mesh 控制面
  （master controller、其余 agent，status/roaming=yes，有线回传 1000M）已经工作。
- **IPTV / 双 WAN**：1.0.18 rootfs 确实包含 `IptvSetting.htm`、`BasicIptvCfg.htm`、`PortCfg.htm`、
  `BridgeSwitch.htm` 及双 WAN/多 WAN 逻辑，但入口由工作模式/能力位控制。四台当前挂在上游路由器
  后面以有线 Mesh/AP 形态工作（`network.json` 只有 DHCP 的 LAN 地址、无 WAN 口；`work_mode=0`、
  `port_manage.json` 中 `mwan`/`iptv` 均关闭），双 WAN 在 AP/桥模式下被显式禁用，IPTV 也只在
  路由模式/指定 WAN 口与能力配置齐全时显示。要测试需把单台切到路由模式并做好备份，不能直接
  恢复出厂尝试。

### 4.3 为什么在线更新提示 1.0.12？

在 1.0.18 实机上抓到的 `cloud_config.json` 中 `upgrade_info` 为：

```json
{"type":"0","version":"1.0.12 Build 231228 Rel.45413n","release_date":"2024-01-17",
 "download_url":"http://download.tplinkcloud.com.cn/firmware/wta301scv1_0518_cn_1_0_12_up_boot231228_2023-12-28_13.06.53_1705479675112.bin"}
```

原因是分支、发布时间与服务器版本比较口径不同，并不是 1.0.18 的文件内容对应更晚的发布：

- 1.0.18 版本号虽然更高，但属于 `WTA301v1` OEM 分支，构建 230608；1.0.12 属于 `WTA301scv1` 分支，构建 231228，
  发布日期 2024-01-17，比 1.0.18 的构建晚约 7 个月；
- 四台设备的共享配置卷/云通道仍是 scv1 通道，升级服务器下发的是 scv1 最新官方包（1.0.12），
  所以 1.0.18 的在线更新页会显示“新版本 1.0.12”；
- 点击在线升级的结果**未验证**（深挖见 `docs/18` §6 更正）：可能在本地 prodId 校验处被拒，
  也可能按 scv1 身份装回 1.0.12；若要保留 1.0.18 不要点安装；
- 该 1.0.12 官方整包已下载并加入 `firmware/WTA301_scv1_1.0.12_official.bin`，见 `firmware/README.md`
  与 `docs/11-ota-cloud-endpoints.md`。

### 4.4 其他观察

- 四台重启后系统时间均回到 2023-06-08（1.0.18 rootfs 构建时间），尚未同步到当前时间；
  不影响 SSH、NSS、Wi-Fi、Mesh，但会影响日志时间戳/证书校验，需后续观察 NTP。
- 干净种子 overlay 不含旧 `noelink/nocloud/safety/telnet23`，因此 1.0.18 下 `elinkclt/appd` 正常运行；
  若要继续屏蔽厂家云，需要在确认稳定后单独部署加固脚本。

### 4.5 Web 登录密码/配置刷后还在吗？

**在（配置层未动，证据如下）。**

- 原厂 Web 管理的账号/密码等持久配置不在 per-slot overlay（mtd7）里：原厂 scv1 是 JSON 配置体系
  （运行时 `/tmp/etc/config/*.json`，`uhttpd` 模块的 `webPwd/webUsr` 表），持久化在设备共享 UBI 配置卷
  `/dev/ubi1_0`（mtd3 `config`）。`prepare_overlay_1018.sh --apply` 只备份并隔离 overlay、写入干净种子，
  **不写 mtd3**；槽镜像只覆盖非活跃槽的 kernel+rootfs 区，也不写 mtd3/`factory_info`。
- 1.0.12 与 1.0.18 两个 rootfs 的 `uhttpd`/`webPwd` 配置结构与模板完全一致（`conf/model.xml`、
  `conf/template/uhttpd.json` 逐项相同，含同一套出厂默认口令字段），`dms` 读的也是同一 `/tmp/etc/config` 配置集。
  因此原厂保存的自定义 Web 密码会随共享配置卷带到 1.0.18；若从未改过密码，出厂默认口令亦未变。
- 实机旁证：四台切槽后 LAN IP、网关、DNS、Mesh 角色保持原值，80/443 正常监听；
  RE/agent（r1/r2/s）Web 返回 **403**、master 返回 **200**——403 是原厂 RE 角色拦截，不是密码丢失或登录失败。
- 注意区分两类“密码”：
  - **SSH/root 口令**：在 overlay 的 `/etc/passwd`、`/etc/shadow` 里，种子脚本从刷前系统原样复制，日志已验
    root 原口令可登录（哈希不入公开仓库）；
  - **Web 管理密码**：在共享配置卷（mtd3）里，刷写流程不写该卷，故保持原值；
  - **恢复出厂**会清配置与 overlay：会重置 Web/网络/Mesh 配置并清掉 overlay 里的 dropbear/账号/看门狗，
    但 `boot_flag` 不变、仍启动 1.0.18（见 §4.1）。

### 4.6 Overlay 更新了吗？旧配置会冲突吗？

**已更新（换干净种子），旧 1.0.12 配置不再被合并视图读取，不会与 1.0.18 冲突。**

实机流程（四台一致，日志在私有归档 `apply.log`/`stage3-verify.log`）：

1. `--apply` 先把整份旧 overlay 打包离机（`/tmp/overlay_backup_<ts>.tar.gz`，两端核对 md5 后上传私有归档）；
2. 旧 overlay 全部条目移到 `/tmp/overlay/root/wta301-1012-backup/<ts>/` 隔离区——文件物理上还在同一
   overlay 分区里（为回滚留底），但路径在 `/wta301-1012-backup/` 下，**不在 `/etc` 等活动路径**，
   1.0.18 启动时不会合并/执行它们（旧 `noelink/nocloud/safety/telnet23`、`autoPlugin`、旧 hosts 等均未运行）；
3. 活动 overlay 只写入干净种子：`passwd/shadow/group/profile`（原样复制，保留 root 口令）、
   dropbear 及其库依赖、`mtd`、`wta301-confirm/rollback/restore` 看门狗脚本；
   `/etc/config` 为空、`/etc/rc.d` 只有 `S60dropbear`、`S99wta301-trial-rollback`；
4. 共享配置卷 mtd3 **不属于 overlay**，按设计保留（LAN/Web/Mesh 等原厂配置延续，见 §4.5）；
   1.0.18 用自己的模板补齐新配置项（如 `administration`、`telnet`、`ping_watchdog`），不读旧 overlay 配置。

注意：隔离区文件还在，直到你确认稳定前**不要删**（也是回滚脚本的恢复源）。若以后想彻底清掉旧文件，
须在离机 tar 备份确认完好后，另行人工清理隔离目录并再验证一次冷重启——本轮没有做这一步。

### 4.7 与原生 1.0.18 电信版 WTA301 的差别；在线更新为何推 1.0.12；能解决吗？

**一句话**：内核/rootfs 代码层面已与原生 1.0.18 逐字节相同；差别只剩「设备身份（factory_info/云绑定）+
共享配置卷（mtd3）+ overlay 种子」三层，不影响已验证的核心功能（NSS/Wi-Fi/Mesh/SSH）。

**为什么还推 1.0.12（两个原因叠加）**：

1. 云端按**登记身份**下发，不按 rootfs 文本。1.0.18 的 `dms` CloudClient 向云发请求时带
   `deviceToken/deviceId/fwId/hwId/fwVer/deviceHwVer/deviceMac/deviceModel` 等参数
   （`bin/dms` 字符串可见该请求 URL 模板）。token 与服务器上该 SN 的登记型号绑定——咱们的机器在云端
   登记为 scv1，服务器就返回 scv1 通道最新包（1.0.12），与本地 rootfs 是 `WTA301v1` 无关。
   这也证明改 `oem.xml` 改不了云通道：rootfs 已经是原生的 v1 文本，云仍按 scv1 下发。
2. 版本比较口径是**构建/发布时间**而非版本号大小：1.0.18 构建 `230608`，1.0.12 构建 `231228`
   （发布 2024-01-17，晚约 7 个月），服务器眼里 scv1 的 1.0.12 是「更新的构建」。详见 §4.3。

**与原生 1.0.18（电信 WTA301v1 官方升级/出厂状态）逐项对比**：

| 维度 | 原生 1.0.18 | 我们四台（槽刷 1.0.18） |
|---|---|---|
| kernel + rootfs 代码 | 官方包内容 | **逐字节相同**（槽镜像即官方 `kernel.fit` + `rootfs.squashfs`，`docs/17`） |
| `factory_info` 身份 | v1 设备的 HwID/PN/证书/SN 登记 | 原 scv1 的，未动（也不能动，见下） |
| 云通道 / 在线更新 | 按其 fwId/hwId 通道（本次未在原生机实测） | scv1 通道 → 推 1.0.12（§4.3），不要点安装 |
| 共享配置卷 mtd3 | 出厂默认或该机自己的配置 | 延续原 scv1 配置：LAN IP `10.89.2.x`、Wi-Fi、Web 密码、Mesh 角色、云缓存（§4.5） |
| overlay | 原厂默认（无 dropbear、受限 `psh`/telnet） | 干净种子：dropbear SSH + root 口令 + `mtd`/回滚看门狗，旧 overlay 隔离备份（§4.6） |
| 另一槽 | 官方升级后的上一版本/备份槽 | 原 1.0.12，作回滚目标 |
| 功能实测 | —（未持有原生机对照） | NSS/ECM、2.4G/5G、Web 端口、Mesh 控制面均正常（§2） |

**能解决吗？按代价分三档**：

1. **不管它（推荐）**：提示不点安装就无害；1.0.18 的功能已验证齐全，在线推送纯属通道错配的显示问题。
2. **只屏蔽提示、不换身份**：可行。在干净种子基础上另加云屏蔽脚本（旧 `nocloud` 思路：hosts sinkhole /
   拦截 50443、60443），云同步和升级提示不再来，但 TP-Link App 远程管理、云绑定等功能随之失效；
   只改本地 `cloud_config.json` 缓存只能改显示、会被云同步覆盖，不推荐单靠它。
3. **变成真原生身份**：需要改写 `factory_info` 的 HwID/fwId/PN 并在云端重新绑定——服务器按 SN 登记，
   大概率改不动且可能导致激活失败、证书/SN 不一致、云永久不可用，风险远高于收益，**明确不做**，
   本仓库也不提供该流程。

## 5. 回滚与备份

每台设备上：

```sh
/usr/local/sbin/wta301-rollback-now.sh
```

会写回旧 flag（r1 回 01，其余三台回 02）、把旧 overlay 从
`/tmp/overlay/root/wta301-1012-backup/<ts>/` 恢复到 `/tmp/overlay/root` 并重启回 1.0.12。
r1/r2/s/master 的 overlay tar 备份在私有 OpenList：
`/WTA301-backup/no-teardown-run/<节点>-<ts>/`（含 `.sha256` 与各阶段日志）；设备内隔离目录在确认
1.0.18 稳定前不要删除。完整 mtd0–mtd14 原始备份应继续离线保管，严禁跨机混用 `factory_info`/ART。

## 6. 工具与资产清单

| 文件/工具 | 说明 |
|---|---|
| `tools/prepare_overlay_1018.sh` | 实机适配版：自动识别 upperdir、跳过 libubox 覆盖、生成看门狗与回滚脚本 |
| `tools/post_flash_acceptance.sh` | 1.0.18 启动后只读采集版本/flag/SSH/NSS/Wi-Fi/Mesh/连通性证据 |
| `tools/recv_overlay_backup.py` | PC 端接收设备 `nc` 传来的 overlay tar 并打印 md5 |
| `tools/verify_slot_image.py` / `tools/firmware_inspect.py` | 槽镜像与官方固件容器校验/拆解 |
| `official-mod/tools/mtd`、`bootflag_01.bin`、`bootflag_02.bin`、`scripts/build_slot_1018.py` | 刷写工具与槽镜像离线构建脚本；成品镜像不在公开仓库 |
| `firmware/WTA301_scv1_1.0.12_official.bin` | 由 OTA 渠道取得的 scv1 1.0.12 官方整包（17,302,016 B，md5 `8427feedd77c3b481c0a46fc8d1cbbab`） |

资产 md5/sha256 均在 `docs/07-evidence-index.md`、`official-mod/README.md`、`firmware/MD5SUMS.txt`、
`firmware/SHA256SUMS.txt` 中记录；本项目只用于本人设备研究，刷机风险自负。

> 补充（2026-12-30 晚）：1.0.12 起步的用户可以不用研究环境里的硬编码脚本，直接用
> `tools/firmware_inspect.py firmware/WTA301_telecom_v1.1_1.0.18.bin --extract /tmp/fw1018` 拆出
> `kernel.fit`/`rootfs.squashfs`，再用 `tools/rebuild_slot_image.py --kernel-fit ... --rootfs ... --template <本机/dev/mtd13前0x20000> --slot high|low`
> 生成本机专属 1.0.18 单槽镜像（会自动沿用你设备槽头的 +0x90，输出 RESULT: PASS 才可刷）。
> 升到 1.0.18 并验收后，再按 [docs/24 §4.4 和 §5/§6](24-trial202-complete-guide.md) 生成并刷 2.0.2。
