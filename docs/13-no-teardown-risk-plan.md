# 13 无拆机风险接受版：1.0.18 强刷 + overlay 清理 + 看门狗自动回滚

> **实机复核更正（2026-12-30，见 [docs/15](15-no-teardown-field-report.md)）**：stock scv1 的实际 overlay upperdir 是 `/tmp/overlay/root` 而不是 `/overlay`；stock scv1 **没有** `/etc/config/network`，LAN 配置在共享 UBI 配置卷（mtd3）。`tools/prepare_overlay_1018.sh` 已更新为自动识别 upperdir 并跳过 libubox 覆盖。下文 `/overlay`、`/etc/config` 等表述是原离线方案假设，实际执行以 docs/15 和更新后的脚本为准。

> 适用：不想拆机 / 没有 TTL / 仍想试 1.0.18 的 `WTA301scv1`（已 root，已全分区备份）。
> **已执行（2026-12-30）**：本方案已在四台（`r1`、`r2`、新节点 `s`、`master`）完整跑通并二次冷重启验收，
> 细节以 `15`、`17` 为准；下文“三台/只先做 r1”是执行前的保守顺序，执行时已按同流程逐台推广。
> **这不是有 TTL 保证的方案**：无 TTL 时，若新槽校验通过但内核 panic / 卡在 init 之前，只能靠 NAND 编程器；
> 本方案用「只写非活跃槽 + 回读 md5 + 用户态看门狗 + 自动恢复旧 overlay + 改回旧 flag」把能覆盖的风险都覆盖，
> 但**残余风险必须接受**。若之后愿意拆机接 TTL，请改用 `12-safe-ttl-flash-plan.md`。

---

## 1. 整体思路（五道保险）

1. **活跃槽永不写**：只写非活跃槽 `/dev/mtd13`（r1 = 高槽 `0x4800000`；master/r2 = 低槽 `0x800000`）。
2. **槽镜像写完先回读 md5**：与镜像前 `0x13C0000` 的 md5 完全一致前，绝不改 `boot_flag`；此时重启仍是旧 1.0.12。
3. **overlay 清理 + 隔离**：把旧 1.0.12 的配置/脚本/插件从 `/overlay` 活动路径移到
   `/wta301-1012-backup/<ts>/`（保留不删），只留访问能力（dropbear + 账号 + network/dhcp）与看门狗。
   1.0.18 启动时看到的是干净的 `/etc/config`（仅 network/dhcp 沿用），不会读入旧 1.0.12 的
   wireless/system/elink/cloud/hosts/init 脚本/autoPlugin/firmware 符号链接。
4. **用户态看门狗（900 秒）**：新槽启动后，若 15 分钟内没有执行确认命令
   `/usr/local/sbin/wta301-confirm.sh`，自动：
   - 用 `mtd` 把旧 `boot_flag` 写回 `/dev/mtd14` 并回读核对；
   - 自动把 `/wta301-1012-backup/<ts>/` 的旧 overlay 配置恢复回 `/overlay`（`wta301-restore-old.sh`）；
   - `reboot -f` → 旧槽以**原 1.0.12 配置**（IP/SSH/Wi-Fi 等）回来。
5. **旧槽原封不动**：一级 u-boot 若发现新槽校验失败，自动把 flag 写回旧槽并启动旧 1.0.12。

**仍无法自动恢复的情况（残余风险）**：新槽内核 panic、rootfs 挂载失败、卡在 init 之前导致用户态脚本不执行。
此时没有 TTL 就无法改 `boot_flag`；只能硬件 NAND 编程器。请先接受这一点再操作，并严格先只做 **r1**。

---

## 2. overlay 处理详解（`tools/prepare_overlay_1018.sh`）

运行环境：设备当前原厂 1.0.12，已 root；脚本需要 `/tmp/mtd`、`/tmp/bootflag_01.bin`、`/tmp/bootflag_02.bin`
（来自 OpenList `/WTA301-build/stock-mod/no-ttl/`）。

### 2.1 保留 / 重建（干净种子）

| 项目 | 来源 | 目的 |
|---|---|---|
| `/etc/passwd`、`/etc/shadow`、`/etc/group` | 当前合并系统 | 保留现有 root 登录口令；新旧槽都能用原口令登录 |
| `/etc/profile` | 当前合并系统 | 保留去 `psh` 的可正常使用的 ash 配置（rootfs 原版 profile 末尾会调用 `/sbin/psh`） |
| `dropbear` 二进制、`/etc/init.d/dropbear`、`/etc/rc.d/*dropbear*`、`/etc/config/dropbear`、`/etc/dropbear/`、`/root/.ssh/` | 当前合并系统 | 1.0.18 rootfs 原样不含 dropbear；靠 overlay 提供 SSH 22 |
| dropbear / mtd 的动态库依赖（除 libc/ld-musl/libgcc_s 外） | 当前系统 `ldd` | 防止 1.0.18 rootfs 缺库导致 SSH/看门狗不可用 |
| `/etc/config/network`、`/etc/config/dhcp` | 当前合并系统 | 保持当前 LAN IP/管理连通性（不保留旧 wireless/system/elink/cloud 等） |
| `/usr/local/sbin/mtd` | `/tmp/mtd`（sha256 已固定） | 看门狗回滚写 `boot_flag` / 刷槽用 |
| `/etc/wta301-trial/{config,bootflag_old.bin}` | 脚本按当前 flag 生成 | 记录 OLD/NEW flag、超时、备份时间戳、旧 flag 镜像 |
| `wta301-confirm.sh` / `wta301-rollback-now.sh` / `wta301-restore-old.sh` / 看门狗 init + `S99` 软链 | 脚本生成 | 确认 / 手动回滚 / 恢复旧 overlay / 开机看门狗 |

### 2.2 被移走隔离（不删除，后续自动恢复）

整个旧 `/overlay` 的其余内容都会移动到 `/overlay/wta301-1012-backup/<ts>/`，在运行系统中显示为
`/wta301-1012-backup/<ts>/`（不在 `/etc` 等活动路径，因此 1.0.18 不会读到）。包括：

- 旧 `/etc/config/*`（除保留的 `network`/`dhcp`）：`wireless`、`system`、`firewall`、`elink`/`cloud`/`custom_*` 等；
- 旧 `/etc/init.d/*` 与 `/etc/rc.d/*` 中除 dropbear、看门狗外的全部（`noelink`、`nocloud`、`safety` 等）；
- `/etc/hosts`（旧 sinkhole）、`/etc/cloud`、`/root/autoPlugin`（旧插件缓存）、
  `/lib/firmware` 旧符号链接（`caldata`、`qca-nss0.bin`）、旧所装插件/脚本等；
- 备份目录 `/wta301-1012-backup` 本身在每次扫描时跳过，不会被移动。

同时脚本先做整份 overlay 的 tar 备份：`/tmp/overlay_backup_<ts>.tar.gz`
（**重启后 /tmp 会清空，必须立刻拷到电脑/OpenList**）。

### 2.3 看门狗与确认

- 看门狗 `/usr/local/sbin/wta301-trial-rollback.sh` 每次开机由 `/etc/rc.d/S99wta301-trial-rollback` 启动：
  1. 读 `/dev/mtd14` 前 8 字节；
  2. 若当前 flag ≠ `NEW_FLAG` → 立即退出（旧槽/已回滚状态完全不受影响）；
  3. 若 `/etc/wta301-trial/confirmed` 存在 → 退出；
  4. 否则等待 `TIMEOUT`（默认 900 秒，可在 `/etc/wta301-trial/config` 修改或运行前设 `WTA301_TRIAL_TIMEOUT`）；
  5. 超时 → 调用 `wta301-rollback-now.sh`。
- `wta301-rollback-now.sh`：
  1. 用 `/usr/local/sbin/mtd -f -e /dev/mtd14 write /etc/wta301-trial/bootflag_old.bin /dev/mtd14`（最多重试 3 次）；
  2. 回读前 8 字节必须等于 `55 aa 42 46 00 00 00 0{OLD}`；
  3. 成功后调用 `wta301-restore-old.sh`：把当前 overlay 内容移到 `/wta301-1018-run-<ts>/`，
     把 `/wta301-1012-backup/<ts>/` 内容复制回 `/overlay`；
  4. `sync; reboot -f` → 旧槽带**原旧 overlay 配置**启动。
- 若新 1.0.18 能登录：立刻执行 `/usr/local/sbin/wta301-confirm.sh`（创建持久文件
  `/etc/wta301-trial/confirmed`，看门狗以后不再触发）。
- 若在旧 1.0.12 里（例如还没切槽就想撤销 `prepare` 的改动）：直接运行
  `/usr/local/sbin/wta301-restore-old.sh` 可把旧 overlay 恢复回来。

> 注意：清理后，旧 1.0.12 本人也会以“干净 overlay”启动（保留 `network`/`dhcp`、账号、dropbear；
> 旧 Wi-Fi/系统等配置在隔离区）。但看门狗回滚会自动把旧 overlay 恢复回原样；如果只是提前重启了旧槽，
> 可手动运行 `wta301-restore-old.sh` 恢复旧配置。

---

## 3. 设备映射与资产校验

| 设备 | 当前 flag（旧） | 写入目标 | 槽镜像 | 新 flag |
|---|---|---|---|---|
| r1 | 01 | 非活跃**高槽** `0x4800000`（`/dev/mtd13`） | `op_single_high_1.0.18_0x4800000.bin`（md5 `c8094208375bfacfab286b0dcbc47043`，sha256 `e19cea7f…`） | 02（`bootflag_02.bin`） |
| master / r2 | 02 | 非活跃**低槽** `0x800000`（`/dev/mtd13`） | `op_single_low_1.0.18_0x800000.bin`（md5 `affec9f9d375040340d3fc4b86ee663a`，sha256 `554af5dd…`） | 01（`bootflag_01.bin`） |

其他文件 md5：`mtd` = `c127ccf259c31dfa3995d7e0c5b9402a`；`bootflag_01.bin` = `4b0bdac350d8c5009d9ff42f98685b07`；
`bootflag_02.bin` = `736b1e17d628e1dbdf64e1c19157c477`。全部在 OpenList `/WTA301-build/stock-mod/no-ttl/`。

---

## 4. 操作步骤（逐台；强烈建议只先做 r1）

### 4.1 上传到设备 `/tmp` 并核对

从 OpenList 下载到电脑，再传到设备 `/tmp/`：

- `prepare_overlay_1018.sh`（本仓库 `tools/` 或 OpenList 同目录）
- `mtd`、`bootflag_01.bin`、`bootflag_02.bin`
- 目标槽镜像 `slot.bin`（r1 高槽 / master,r2 低槽）

设备上核对 md5（见 §3），并只读确认：

```sh
head -c 16 /dev/mtd14 | hexdump -C                 # r1=...01；master/r2=...02
dd if=/dev/mtd13 bs=1 count=256 2>/dev/null | hexdump -C | tail -6
#  r1 +0x50=04 80 00 00；master/r2 +0x50=00 80 00 00
#  +0x90 = 6a 77 85 10 5b 00 d3 2e bf 17 4f 09 5e a5 1f 32
chmod +x /tmp/mtd && /tmp/mtd                        # 应打印 usage，不写 flash
```

### 4.2 清理并准备 overlay

```sh
sh /tmp/prepare_overlay_1018.sh            # 先 dry-run，检查 flag/资产/dropbear/overlay 列表
sh /tmp/prepare_overlay_1018.sh --apply    # 真正执行：备份 tar、隔离旧配置、写干净种子+看门狗
```

完成后立刻把 `/tmp/overlay_backup_*.tar.gz` 拷到电脑（`scp`/`nc`/现有通道），确认大小/md5；
`/tmp` 重启即失，不要留在设备上。记住输出里的备份时间戳（如 `20261230-123456`）。

建议检查新 overlay：
`ls -la /overlay/etc /overlay/etc/config /overlay/etc/init.d /overlay/etc/rc.d /overlay/usr/local/sbin`：
`/etc/config` 下应只有 `network`/`dhcp`（加可能的 `dropbear`）；init.d/rc.d 只有 dropbear + `wta301-trial-rollback`。
`/overlay/etc/wta301-trial/confirmed` 不应存在。

### 4.3（强烈建议）同值 boot_flag 演练

用 `mtd` 把**当前相同值**的 flag 写回 `/dev/mtd14`，验证工具与 mtd14 写路径可用且启动不断：

```sh
# r1 用 bootflag_01.bin；master/r2 用 bootflag_02.bin（与当前值相同）
/tmp/mtd -f -e /dev/mtd14 write /tmp/bootflag_01.bin /dev/mtd14
head -c 16 /dev/mtd14 | hexdump -C          # 必须仍是 r1 的 01（或 master/r2 的 02）
sync; reboot
```

重启后旧系统应能起来、SSH（原口令）可登录、`head -c 16 /dev/mtd14` 值不变。
如果这一步失败或登录不上，**不要继续刷 1.0.18**；用 `wta301-restore-old.sh` 恢复旧 overlay 或从备份恢复。

### 4.4 写非活跃槽并回读校验

```sh
/tmp/mtd -f -e /dev/mtd13 write /tmp/slot.bin /dev/mtd13
sync
# 回读前 0x13C0000（316 * 65536）：
dd if=/dev/mtd13 bs=65536 count=316 2>/dev/null | md5sum
```

md5 必须等于镜像文件前 `0x13C0000` 的 md5：
- r1（高槽 1.0.18）：`c8094208375bfacfab286b0dcbc47043`
- master/r2（低槽 1.0.18）：`affec9f9d375040340d3fc4b86ee663a`

不一致 → **禁止改 flag**；此时活跃槽未动，直接 `reboot` 回旧系统重试/放弃。

### 4.5 切换 boot_flag 并重启

```sh
# r1：写成 02；master/r2：写成 01
/tmp/mtd -f -e /dev/mtd14 write /tmp/bootflag_02.bin /dev/mtd14     # master/r2 用 bootflag_01.bin
head -c 16 /dev/mtd14 | hexdump -C     # 55 aa 42 46 00 00 00 02 (r1) / ... 01 (master/r2)
sync; reboot
```

### 4.6 新槽启动与确认（15 分钟内）

- 1.0.18 将使用干净 overlay 启动：`/etc/config` 只有 `network`/`dhcp` 沿用旧 LAN 配置 → **LAN IP 保持原值**；
  SSH 由 overlay dropbear 提供，用原 root 口令登录（1.0.18 rootfs 本身无 dropbear）；
  Wi-Fi/系统/elink/cloud 等由 1.0.18 自己生成默认配置。
- 能登录后立刻确认：
  ```sh
  /usr/local/sbin/wta301-confirm.sh
  ```
  确认文件写入后看门狗永久静默。
- 若 15 分钟内无法登录/确认：看门狗自动写回旧 flag、恢复旧 overlay、重启 → 旧 1.0.12 以原配置回来
  （前提：1.0.18 能走到用户态/init；内核 panic 无法自动回滚——残余风险）。
- 若已登录但发现功能异常：手动执行
  ```sh
  /usr/local/sbin/wta301-rollback-now.sh
  ```
  即写回旧 flag + 恢复旧 overlay + 重启。

---

## 5. 失败/回滚决策表

| 情况 | 结果/动作 |
|---|---|
| mtd 写槽失败 / 回读 md5 不一致 | 不改 flag；`reboot` 回旧 1.0.12；活跃槽未动 |
| 新槽一级校验失败 | 一级自动切回旧槽并改写 flag；旧槽以干净 overlay 启动（保留 network/dhcp/账号/dropbear）；可手动 `wta301-restore-old.sh` 恢复旧配置 |
| 新槽启动到用户态但网络/SSH 异常、未确认 | 900 秒后看门狗自动写旧 flag + 恢复旧 overlay + 重启旧 1.0.12 |
| 新槽用户态可用但功能不满意 | 执行 `wta301-rollback-now.sh` 立即回滚 |
| **新槽内核 panic / 卡在 init 前** | **无 TTL 无法自动回滚**（残余风险）；只能 NAND 编程器/拆机；这就是“不拆机”的代价 |
| 想撤销 `prepare_overlay`（还没切 flag） | 旧系统里运行 `/usr/local/sbin/wta301-restore-old.sh`，或从 `/tmp` 的 tar 包恢复后重启 |

---

## 6. 注意事项

- **只先做 r1**；master/r2 等 r1 验证通过（确认 1.0.18 能正常进系统并确认）再做。
- 只写 `/dev/mtd13`（非活跃槽）与最终 `/dev/mtd14`；**禁止** `dd of=/dev/mtd*`、禁止写 `mtd0/1/2/3/4/5/6/8/9/10/11/12`。
- overlay 备份 tar 必须拷离设备；`/wta301-1012-backup/<ts>/` 是保底恢复源，确认 1.0.18 稳定前不要删。
- 1.0.18 是 `WTA301v1` 分支、构建早于 1.0.12、默认 IP/云/Mesh/NSS 行为未验证；本方案只解决回退能力与 overlay 冲突，
  不保证 1.0.18 业务完全正常。
- 如果后面愿意拆机/接 TTL，可直接改用 `12-safe-ttl-flash-plan.md` 的 TTL 有保证方案。
