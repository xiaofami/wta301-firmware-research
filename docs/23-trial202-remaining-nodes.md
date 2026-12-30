# trial202 现场记录：r2 / master / r1 的 overlay UBIFS 问题与处理

日期：2026-12-30

## 结论

四台 WTA301 均已在 2.0.2 适配固件上运行并通过二次冷重启验收：

| 节点 | IP | 刷写槽 / flag | 2.0.2 镜像 md5 | 备注 |
| --- | --- | --- | --- | --- |
| s | 10.89.2.200 | 高槽 / 02 | `58a11ee90896c0c1bf5c68229e72d896` | 一次成功 |
| r2 | 10.89.2.251 | 高槽 / 02 | `08405471abf656828a95f2dd999fd9ef` | 2.0.2 首次启动 UBIFS 损坏，重建 `ubi0_0` 修复 |
| master | 10.89.2.253 | 高槽 / 02 | `cf7fc6faaabb5962c7ca119b120d153a` | 同 r2，重建 `ubi0_0` 修复；Mesh 控制器 |
| r1 | 10.89.2.252 | 低槽 / 01 | `e142b35c422eaf7f8185aa71b5652088` | 原高槽活跃；跳过第二次 `--apply`，最小写入成功 |

## 共同根因：1.0.18 的 overlay UBIFS 损坏

r2 和 master 在 2.0.2 首次启动时 SSH 没有起来：`ubi0_0`（`rootfs_data` / overlay）的 UBIFS 损坏，
UBIFS 挂载失败或转只读，2.0.2 退回 `tmpfs` 临时根，种子 overlay 不生效。
日志特征：

- r2：`ubifs_read_node: bad node type (255 but expected 0)`、`dead directory entry 'root'`
- master：`ubifs_replay_journal: no UBIFS nodes found at the log head LEB 5:0, possibly corrupted`
- r1（预检时发现，尚未影响启动）：`dead directory entry 'cloud'`、`bad node type (255 but expected 0)`

坏节点都出现在 1.0.18 下第二次 `--apply`（备份、隔离旧 overlay、复制种子等大量写入）之后。
**s 只做过一次 apply，成功；r2/master 做了两次，失败；r1 做了两次但用最小写入规避。**

## 修复已损坏节点的方法（r2 / master 适用）

2.0.2 故障系统仍在运行，通过临时 root shell（`telnetd -l /bin/sh -p 2323`）：

```sh
# 解除被 PID 1 占用的只读 UBIFS（r2）或直接重建（master）
umount /proc/1/root/tmp/overlay     # 可能不存在，忽略

ubirmvol /dev/ubi0 -n 0
ubimkvol /dev/ubi0 -n 0 -N 0 -s 20570112 -t dynamic
mkdir -p /tmp/overlay && mount -t ubifs ubi0_0 /tmp/overlay   # 空卷自动格式化
mkdir -p /tmp/overlay/root /tmp/overlay/work
tar -xzf seed-<node>-overlay.tar.gz -C /tmp/overlay/root
sync && umount /tmp/overlay && sync
reboot
```

- 种子 overlay 从各节点自己的 `overlay_backup_<node>.tar.gz` 重建（排除 `wta301-1012-backup/`），
  更新 `/etc/wta301-trial/config`（`OLD_FLAG=01 NEW_FLAG=02 ...`）并放入 `confirmed`，避免 900 秒看门狗回滚。
- `/dev` 为空时需要先 `mount -t tmpfs tmpfs /dev` 并 `mknod` 出 `ubi_ctrl/ubi0/ubi0_0/mtd7/mtd14` 等节点；
  BusyBox 的 `ubidetach -d 0 /dev/ubi_ctrl`、`ubimkvol ... -s 20570112 -t dynamic`（不支持 `-m`）。
- 重启后 22 恢复，SSH 登录确认，再做一次冷重启复验。
- 注意：r2/master 的 `ubi0_0` 重建后 1.0.18 旧 overlay 数据不在设备上，只保留在备份 tar 中。

## 通过 macOS 本机引导 e-Link 取临时 shell（不动路由器、不发广播）

修复 r2 早期使用了 r1 上的 ARP 中转/iptables，影响了局域网，已弃用。master 阶段改为全部在 Mac
本机完成（现场一次性脚本为 `mac_master_elink.sh`，仓库中的通用化版本是 `tools/mac_elink_bootstrap.sh`；修复脚本为 `tools/repair_overlay_ubi.sh`，种子生成脚本为 `tools/build_seed_overlay.py`）：

1. 只向目标节点（单播）发 ARP 应答：告诉它 `10.89.2.1` 的 MAC 是本机，避免影响其他设备；
2. 本机开启 `net.inet.ip.forwarding=1`，并加载 pf 规则把目标节点发往任意地址 32768 端口的 TCP
   重定向到本机 32768（本机跑 e-Link 模拟器）；
3. 本机 HTTP 8099 提供 `x` 文件；e-Link 下发 `ubus_call http://<mac>:8099/x;(telnetd -l /bin/sh -p 2323 &);`
   （设备端会把分号后内容当命令执行），拿到 2323 shell；
4. 脚本检测到目标 22 端口恢复（或 Ctrl-C / 超时）后自动清理：给目标发正确网关 MAC 的 ARP、
   还原 pf 与转发、停掉模拟器与监听。

只在需要时使用；脚本结束务必确认本机 `forwarding=0`、无 32768/8099 监听。

## r1 的低风险策略（可复用）

r1 原为 `flag=02`（高槽 1.0.18 活跃），刷低槽 `/dev/mtd13`、切 `flag=01`：

- 预检发现旧隔离目录有坏节点；**不再执行第二次 `prepare_overlay_1018.sh --apply`**，
  复用第一次已建好的种子；
- 先同值 `flag=02` 演练重启，确认 UBIFS 恢复 rw 且无错误；
- 只写 62 字节的 `/etc/wta301-trial/config`（`OLD_FLAG=02 NEW_FLAG=01`，保留 `confirmed`）；
- 写低槽并回读 md5 一致后写 `bootflag_01.bin` 切槽；
- 进入 2.0.2 后把 `/etc/wta301-trial/bootflag_old.bin` 更新为 `bootflag_02.bin`，保证手动回滚指向高槽 1.0.18。

## 遗留注意

- r1 的 `ubi0_0` 未重建，坏节点仍在旧隔离目录中；`confirmed` 存在，看门狗不会自动动作。
- r2 / master 的旧 1.0.18 overlay 配置只存在于 `overlay_backup_*.tar.gz`。
- 四台 Mesh 拓扑：master 为 controller，其余三台 agent，`status=yes`，外网均正常。
- 建议继续观察 24–48 小时。
