# 14 无拆机 1.0.18 实验 — 给设备侧 Agent 的执行清单

> **实机复核更正（2026-12-30，见 [docs/15](15-no-teardown-field-report.md)）**：实际 overlay upperdir 为 `/tmp/overlay/root`（脚本已自动识别），stock scv1 没有 `/etc/config/network`，`ls ... /etc/config/network` 失败不是停止条件；`prepare_overlay_1018.sh` 已更新（sha256 `61ad4645850eb79f9eab3dc5cfdba63ee490e0518bb8e11bf87ee2ff6286d209`），并跳过 libubox 覆盖。四台实机已按此流程完成刷入与验收。

> 配套：`docs/13-no-teardown-risk-plan.md`、`tools/prepare_overlay_1018.sh`
> 资产：OpenList `/WTA301-build/stock-mod/no-ttl/` 或打包 `no-teardown-bundle-20261230.tar.gz`
> 原则：**只先做 r1**；任何一步校验不符 → 立即停止，不做下一步、不写 `mtd14`；master/r2 在 r1 成功前禁止操作。

## 0. 任务边界

- 目标设备：**只先操作 r1**（WTA301scv1，boot_flag `01`，低槽 1.0.12 活跃；具体 IP/MAC 见本地设备台账，不写入公开仓库）。
- 目标：把 **非活跃高槽 A**（`0x4800000` 起，`/dev/mtd13`）写入
  `op_single_high_1.0.18_0x4800000.bin`，回读 md5 通过后把 `/dev/mtd14` 写成 `02`（`bootflag_02.bin`），重启进 1.0.18。
- 旧低槽 1.0.12 **绝不写**；`mtd4/5/6/8/9/10/11/12`、`mtd0/1/2/3` 绝不写；禁止 `dd of=/dev/mtd*`。
- 无 TTL：依靠「校验失败自动回退 + 900s 看门狗自动回滚（写回旧 flag + 恢复旧 overlay）」；
  残余风险是新槽内核 panic/卡在 init 前时无法自动回滚（已接受）。
- 每台的 `overlay_backup` 必须在继续写槽之前上传到 OpenList。

## 1. 资产（OpenList `/WTA301-build/stock-mod/no-ttl/`）

需要上传到 r1 `/tmp/` 的 5 个文件：

| 文件 | md5 | sha256 |
|---|---|---|
| `prepare_overlay_1018.sh`（实机适配版） | `46d45253503df25666094d7e1e47dee4` | `61ad4645850eb79f9eab3dc5cfdba63ee490e0518bb8e11bf87ee2ff6286d209` |
| `mtd` | `c127ccf259c31dfa3995d7e0c5b9402a` | `e8b77f421950edc612ad69e4addae15154e2b8e61494f6e8f962634c453660e9` |
| `bootflag_01.bin` | `4b0bdac350d8c5009d9ff42f98685b07` | `9854f0ec93ec2fe5e50c28bfa69e4486f8bee8caae8eeef284c1cfd91e0e9c57` |
| `bootflag_02.bin` | `736b1e17d628e1dbdf64e1c19157c477` | `757576cf3f3d073d31e74d1c0a4e78da9bc578a89ec382ed8dd37276be8c625e` |
| `op_single_high_1.0.18_0x4800000.bin` | `c8094208375bfacfab286b0dcbc47043` | `e19cea7f6cf98dbc1124f1f8042f97f02efa63547a89a7635e83ae334f3354fa` |

（`no-teardown-bundle-20261230.tar.gz` 里也包含 `NO-TEARDOWN-SHA256SUMS.txt`，可离线 `sha256sum -c`；
`SAFE-TTL-FLASH.md`/`ttl_catch_prompt.py` 仅在以后拆机接 TTL 时用，本次不用。）

## 2. Stage 0：只读核对（不写）

传完资产后，`chmod +x /tmp/prepare_overlay_1018.sh /tmp/mtd`，逐条执行并记录输出：

```sh
head -c 16 /dev/mtd14 | hexdump -C
# 必须 = 55 aa 42 46 00 00 00 01 ff ...
dd if=/dev/mtd13 bs=1 count=256 2>/dev/null | hexdump -C | tail -6
# +0x50 必须 = 04 80 00 00（高槽）；+0x90 必须 = 6a 77 85 10 5b 00 d3 2e bf 17 4f 09 5e a5 1f 32
cat /sys/class/mtd/mtd13/offset 2>/dev/null
# 若节点存在应为 75497472（0x4800000）；不存在可跳过
/tmp/mtd
# 必须打印 usage/帮助；不能运行时停止
md5sum /tmp/mtd /tmp/bootflag_01.bin /tmp/bootflag_02.bin /tmp/op_single_high_1.0.18_0x4800000.bin
ls -l /etc/init.d/dropbear /usr/sbin/dropbear /etc/passwd /etc/shadow
# stock scv1 没有 /etc/config/network，不要因此停止（配置在共享 UBI 卷 /dev/ubi1_0）；
# 只需确认 /proc/mounts 的 overlay upperdir 是 /tmp/overlay/root
cat /proc/mtd | head -n 20
```

任何一项不符（flag 不是 01、`+0x50` 不是高槽、`+0x90` 不对、md5 不对、mtd 不能运行、dropbear 或 `/etc/init.d/dropbear` 缺失）→ **停止并回报**。

## 3. Stage 1：dry-run overlay 脚本

```sh
sh /tmp/prepare_overlay_1018.sh
```

- 必须看到 `boot_flag=...01 => OLD=01 NEW=02`、`asset md5 OK`、`dropbear=... ; /etc/init.d/dropbear present`、
  `DRY-RUN only; nothing changed`；
- 记下它打印的 overlay 顶层、`/etc/config`、`/etc/rc.d/*dropbear*` 清单；
- 报错（缺 dropbear / 缺文件 / 非 root）→ **停止并回报**，不要跑 `--apply`。

## 4. Stage 2：应用 overlay 清理/种子

```sh
sh /tmp/prepare_overlay_1018.sh --apply
```

1. 输出应含 `APPLIED OK` 与 `/tmp/overlay_backup_<ts>.tar.gz`；
2. **立刻**把 `/tmp/overlay_backup_<ts>.tar.gz` 拉回本机并上传到 OpenList
   `/WTA301-backup/overlay-backup/r1-overlay-backup-<ts>.tar.gz`，两端核对 sha256；上传失败/文件缺失 → **停止**（不要继续）；
3. 检查并记录：

```sh
ls -la /overlay/etc /overlay/etc/config /overlay/etc/init.d /overlay/etc/rc.d /overlay/usr/local/sbin
test -e /overlay/etc/wta301-trial/confirmed && echo BAD_CONFIRMED || echo OK_NO_CONFIRMED
cat /overlay/etc/wta301-trial/config
```

期望：`/overlay/etc/config` 只有 `network`、`dhcp`（以及可能的 `dropbear`）；`init.d`/`rc.d` 有 dropbear 与
`wta301-trial-rollback`；`OK_NO_CONFIRMED`；`/wta301-1012-backup/<ts>/` 可见。

## 5. Stage 3：同值 boot_flag 演练（必须做）

```sh
/tmp/mtd -f -e /dev/mtd14 write /tmp/bootflag_01.bin /dev/mtd14
head -c 16 /dev/mtd14 | hexdump -C        # 必须仍为 55 aa 42 46 00 00 00 01
sync; reboot
```

等待重启完成 → 用原 LAN IP 与原 root 口令 SSH 登录；确认：
`head -c 16 /dev/mtd14` 仍为 `01`，`/etc/config` 已有默认生成配置（network/dhcp + 新生成），SSH 正常。
若失败：不要继续；尝试登录执行 `/usr/local/sbin/wta301-restore-old.sh` 恢复旧 overlay，或回报现场。

## 6. Stage 4：写非活跃高槽并回读校验

```sh
/tmp/mtd -f -e /dev/mtd13 write /tmp/op_single_high_1.0.18_0x4800000.bin /dev/mtd13
sync
dd if=/dev/mtd13 bs=65536 count=316 2>/dev/null | md5sum
```

回读 md5 必须 = `c8094208375bfacfab286b0dcbc47043`。不一致 → **禁止写 mtd14**；直接 `reboot` 回旧槽，停止并回报。

## 7. Stage 5：切 flag → 启动 1.0.18 → 15 分钟内确认

```sh
/tmp/mtd -f -e /dev/mtd14 write /tmp/bootflag_02.bin /dev/mtd14
head -c 16 /dev/mtd14 | hexdump -C        # 必须 = 55 aa 42 46 00 00 00 02
sync; reboot
```

- 等待启动（约 1–3 分钟）；尝试用原 LAN IP + 原 root 口令 SSH 登录（dropbear 由 overlay 提供；1.0.18 rootfs 本身无 dropbear）。
- **登录成功后立刻执行**：

```sh
/usr/local/sbin/wta301-confirm.sh
cat /etc/wta301-trial/confirmed
```

- 采集验收证据：`uname -a`、`cat /etc/build_info.conf`、`cat /proc/cmdline`、`iw dev`、`lsmod | grep -E 'rtl|qca_nss|ecm'`、
  `cat /conf/oem.xml | grep -E 'device name|prodId'`、`head -c 16 /dev/mtd14 | hexdump -C`、`/etc/config` 列表。
- 若无法登录/15 分钟未确认：看门狗应自动写回旧 flag（01）、恢复旧 overlay、重启旧 1.0.12。
  等待 ≥ 900s + 2 分钟，验证旧 IP/口令 SSH 可登录、`boot_flag=01`、旧 `/etc/config/wireless` 等已恢复；把结果回报。
- 若能登录但 1.0.18 功能异常：执行 `/usr/local/sbin/wta301-rollback-now.sh` 立即回滚并回报。

## 8. 结果上传与汇报

上传到 OpenList `/WTA301-backup/no-teardown-run/r1-<timestamp>/`：

1. `r1-overlay-backup-<ts>.tar.gz` + `sha256`（Stage 2 后立即传）；
2. 各阶段命令输出/日志（Stage 0/1/2/3/4/5）；
3. 最终状态：确认成功（`confirmed` 存在、1.0.18 运行）还是自动/手动回滚（旧 1.0.12 运行）；
4. 不要动 master / r2；等用户确认 r1 结果后再安排。

## 9. 立即停止条件（任一出现就停，不做下一步）

- Stage 0 任一只读校验不符 / `mtd` 不能运行 / dropbear 或 `/etc/init.d/dropbear` 缺失；
- Stage 1 dry-run 报错；
- Stage 2 `--apply` 失败，或 overlay 备份 tar 未成功上传到 OpenList；
- Stage 3 同值 flag 写入后值改变，或重启后 SSH/启动异常；
- Stage 4 回读 md5 ≠ `c8094208375bfacfab286b0dcbc47043`；
- Stage 5 重启后 20 分钟内旧系统/新系统都不可达（可能进入 TTL/编程器兜底，立即通知用户）。
