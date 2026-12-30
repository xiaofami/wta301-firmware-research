# trial202 现场记录：r2（10.89.2.251）overlay UBIFS 损坏与修复

日期：2026-12-30

## 现象

r2 按 trial202 手册完成 Stage A–E（备份、种子 overlay、同值演练、高槽写入回读一致、
写 `bootflag_02.bin` 重启）后，2.0.2 启动成功、LAN IP 正常、telnet 23/Web 80/443 可达，
但 **SSH 22 没有起来**，`/etc/wta301-trial`、种子 dropbear 都不存在。

s（10.89.2.200）使用同样的流程和同源镜像成功，说明不是槽镜像或写入校验问题。

## 根因

在 2.0.2 的临时 root shell 中确认：

- `ubi0`（mtd7）上的 `ubi0_0`（`rootfs_data`，即 overlay 卷）UBIFS 损坏：
  `ubifs_read_node: bad node type (255 but expected 0)`、`dead directory entry 'root'`，
  UBIFS 挂载后切换到只读模式。
- 2.0.2 的启动流程无法用只读卷做 overlay upperdir，退回到 tmpfs 上的临时根文件系统；
  但 `ubi0_0` 仍以只读 UBIFS 挂在 PID 1 的 `/tmp/overlay`，导致 `ubirmvol` / `ubidetach` 报 `Resource busy`。

| 检查 | 正常节点 s | 故障节点 r2 |
| --- | --- | --- |
| UBIFS 挂载 | `/tmp/overlay` 为 rw，overlay upper 可用 | 只读，随后退回 tmpfs 根 |
| 种子 overlay | 生效，dropbear 启动 | 不生效，22 未监听 |
| 低槽 1.0.18 | 完好 | 完好（未改动） |

r2 的损坏发生在 1.0.18 下对 overlay 大量写入（第二次 `--apply`：打 tar、移动旧 overlay、
复制种子）后很快切槽重启，UBIFS 日志恢复遇到坏节点。具体坏节点何时产生无法从现有日志进一步定位。

## 修复步骤（只动 `ubi0_0`，不碰其他分区）

1. 在 2.0.2 临时 root shell 中解除 PID 1 命名空间里对损坏卷的只读占用：

   ```sh
   umount /proc/1/root/tmp/overlay
   ```

2. 重建 overlay 卷（大小与原来相同）：

   ```sh
   ubirmvol /dev/ubi0 -n 0
   ubimkvol /dev/ubi0 -n 0 -N 0 -s 20570112 -t dynamic
   mkdir -p /tmp/overlay && mount -t ubifs ubi0_0 /tmp/overlay
   mkdir -p /tmp/overlay/root /tmp/overlay/work
   ```

   空卷挂载时由内核自动格式化为 UBIFS。

3. 恢复种子 overlay：从 r2 自己 1.0.18 时期的 overlay 备份（`overlay_backup_r2.tar.gz`，
   排除 `wta301-1012-backup/` 隔离目录）重新打包为 `seed-r2-overlay.tar.gz`
   （md5 `b4afaba1702f31d176df62c339df6008`），把 `/etc/wta301-trial/config` 改为
   `OLD_FLAG=01 NEW_FLAG=02 TIMEOUT=900 BACKUP_TS=20261230-175601`，放入 `confirmed`，
   解压到 `/tmp/overlay/root`，`sync` 后卸载并重启。

4. 重启后 22 端口恢复，SSH 首次确认成功，再做一次 `sync; reboot` 二次冷重启复验。

修复脚本与日志见 OpenList `WTA301-backup/trial202/r2-20261230-175512/`
（`repair_r2c.sh`、`repair_r2d.sh`、`RESULT.md`、`repair-acceptance*.log`）。

## 验收

两次冷重启后均正常：

- `BUILD_DATE=241204`，内核 `Wed Dec 4 18:00:10 CST 2024`
- `flag=02`，`/etc/wta301-trial/confirmed` 保留
- SSH 22 / Web 80 监听；`10.89.2.251/24`
- `caldata_1.bin -> /tmp/qcn6122/caldata_1.bin`；NSS/ECM 模块全部加载
- Wi-Fi 2.4G ch1/40MHz、5G ch36/160MHz；Mesh `agent / status=yes / roaming=yes`，
  `bhinfo=eth 1000/1000`，2.4G 与 5G 均有 STA 在线
- 网关与 `223.5.5.5` ping 通；dmesg 无 panic / OOM / UBIFS 错误

## 教训与注意事项

- **不要使用 ARP 毒化/ARP 中转**：临时通过 e-Link 拉起 shell 时使用的 ARP 重定向方案曾导致局域网
  其他设备网络异常（用户反馈无法上网）。该方案的 iptables、别名、`arp_ignore`、`arping` 进程
  已全部清理；后续排障优先用已恢复的 SSH 或临时 telnet shell，不再使用 ARP 中转。
- 切槽前在 1.0.18 下确认 `dmesg` 无 `UBIFS error`，完成 overlay 大量写入后多等一会或再正常重启一次
  1.0.18，让 UBIFS 日志/GC 稳定后再写 flag 切槽。
- 回滚注意：r2 的 `ubi0_0` 已重建为种子 overlay，1.0.18 旧 overlay 数据不在设备上
  （只在本机/OpenList 的 `overlay_backup_r2.tar.gz` 里）。回滚 flag=01 后可用种子里的 dropbear/密码/网络
  登录，但 1.0.18 旧配置需从备份手工恢复。
