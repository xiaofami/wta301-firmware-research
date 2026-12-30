# 12 安全强刷方案（TTL 全程兜底，最坏情况可回退）

适用：刷前原厂 1.0.12 的 `WTA301scv1`（原始三台 master / r1 / r2 及后来同流程的 `s`），已 root、已全分区备份。
目标：在不失联、不失去回退能力的前提下，实验 1.0.12mod 或 1.0.18（或后续官方 scv1 槽镜像）。

> **状态注记（2026-12-30）**：本文的 TTL 方案**仍未实机执行**（`IPQ5018#` 抢窗口与 U-Boot TFTP 未实测）；
> 四台最终走的是无拆机方案（`docs/13`–`15`）。本文保留作以后接 TTL 时的最坏情况回退设计。

> **先给结论**：推荐 **TTL 进原厂 U-Boot 命令行 → 网络 `tftpboot` 槽镜像 → 只写非活跃槽 → 回读 `crc32` → 最后写 `boot_flag`**。
> 只要预检通过（能进 `IPQ5018#` 且能 TFTP），最坏情况（新槽校验通过但内核 panic/网络不通）都能用
> TTL 在原厂 U-Boot 里把 `boot_flag` 写回旧值重启旧槽。**全程不写活跃槽、不写一级 u-boot、不写 u-boot 槽区**。
> 未做真机执行；开始前必须逐项完成第 2 节预检，任何一项不通过都不要刷。

---

## 1. 为什么这条路安全

1. **TTL 恢复面已由原厂固件自身证明**（反汇编 + 二进制字符串）：
   - `mtd0 factory_boot` 内含 `IPQ5018#` 提示符与 `input <abort key> to stop autoboot in %2d ms`；
   - 命令集含 `nand / tftpboot / tftpput / crc32 / setenv / printenv / bootm / ping / httpd`；
   - 含 RTL8367S / GMAC / MDIO 驱动（`gmac_cfg`、`RTL8367sc port...`、`tftpboot`），可在 U-Boot 里走网口 TFTP；
   - 没有 `setflag` 命令，所以恢复 `boot_flag` 用 `tftpboot + nand erase + nand write`（或 `nand read` 回读核对）。
2. **活跃槽永远不写**：只写非活跃槽（三台逻辑上都是 `/dev/mtd13` 聚合区，但物理槽不同，见映射表）。
   - r1：非活跃槽 = **高槽 A**（`0x4800000` 起：tphdr `0x4800000`、kernel `0x4880000`、rootfs `0x4fc0000`）；
   - master/r2：非活跃槽 = **低槽 B**（`0x800000` 起：tphdr `0x800000`、kernel `0x880000`、rootfs `0xfc0000`）。
   - 写入范围只覆盖 `slot_base + 0x0 .. slot_base + 0x13C0000`（tphdr + kernel + rootfs），
     **不碰** `0x700000`/`0x4700000` 的二级 u-boot、不碰 `mtd0`、`mtd1`、`mtd2`、`mtd3`、`mtd7`。
3. **先写槽、后改 flag**：槽写入并 `crc32` 回读一致前，`boot_flag` 仍指向旧槽；此时断电/重启仍启动旧 1.0.12。
4. **一级校验失败自动回退**：槽头几何 / `+0x90` / `+0xa0` 任一不符 → 一级自动验另一槽并改写 `boot_flag` 回旧槽。
5. **校验通过但业务启动失败的兜底**：用预检已验证的 TTL 提示符，把 `bootflag_old.bin` 写回 `0x4000000` 重启即可回旧槽。
6. **先用 1.0.12mod 演练**：同 OEM/同内核/同 DTB/只多 dropbear，先把“写槽 → 切换 → 启动 → TTL 回退”全链路走通，再考虑 1.0.18。

### 明确局限（必须知道）

- 原厂一级 u-boot 的恢复窗口只有几百毫秒（`input <abort key> ... in %2d ms`），**必须用脚本在通电前开始高频单字节（`s`）抢提示符**；
  手按几乎不可能成功。脚本见 `tools/ttl_catch_prompt.py`。
- 预检必须确认 **U-Boot 里 TFTP 能通**：若 TFTP 不通，就没有“把 `bootflag_old.bin` 送进 RAM”的通道，
  最坏情况的 TTL 恢复无法执行；此时**不要刷**。
- 本方案不解决“新槽校验通过但内核/网络挂”的业务风险本身；它只保证你能用 TTL 无损退回旧槽。
- 1.0.18 是 `WTA301v1` 分支、构建早于 1.0.12、rootfs 无 dropbear、默认 IP 可能 `192.168.2.1`、旧 overlay 兼容性未知——
  这些已超出“回退能力”，属于业务层实验内容。

---

## 2. 开始前预检（全部通过才允许刷）

### 2.1 备份与资产校验

- 三台全分区备份已存在（私有 OpenList `/WTA301-backup/wta301-backup-20261223.tar.gz`）；再确认一次目标机的
  `mtd7 rootfs_data`（overlay）与 `mtd3 config` 有最新备份；
- 目标镜像/工具在 `/WTA301-build/stock-mod/no-ttl/`，先核对 SHA-256 / CRC32（U-Boot `crc32` 用标准 CRC32）：

| 文件 | 大小 | SHA-256 | CRC32 |
|---|---|---|---|
| `op_single_high_1.0.18_0x4800000.bin`（r1 用） | 20,709,376 | `e19cea7f6cf98dbc1124f1f8042f97f02efa63547a89a7635e83ae334f3354fa` | `0xFECD5BD7` |
| `op_single_low_1.0.18_0x800000.bin`（master/r2 用） | 20,709,376 | `554af5dd6b70a1948e9e880c001f5e6ddf0b98320090866410255759436911b9` | `0xF32BE1C7` |
| `op_single_high_1.0.12mod_0x4800000.bin`（r1 演练） | 20,709,376 | `a717e0115117f95a836bbfddc8829c6908f95eb3b8e96599465ba5f6fc870f12` | `0xCD5F63AF` |
| `op_single_low_1.0.12mod_0x800000.bin`（master/r2 演练） | 20,709,376 | `a680539df376b9f0c43c0edaf236dc7211ac95ec289d9c4b5f353057840ca179` | `0xC0B9D9BF` |
| `bootflag_01.bin`（旧低槽 flag；master/r2 回退用） | 131,072 | `9854f0ec93ec2fe5e50c28bfa69e4486f8bee8caae8eeef284c1cfd91e0e9c57` | `0xDDFAF8C9` |
| `bootflag_02.bin`（旧高槽 flag；r1 回退用） | 131,072 | `757576cf3f3d073d31e74d1c0a4e78da9bc578a89ec382ed8dd37276be8c625e` | `0x8A18357B` |
| `mtd`（Linux 备用工具，TTL 路线不用） | 24,589 | `e8b77f421950edc612ad69e4addae15154e2b8e61494f6e8f962634c453660e9` | — |

- 在 PC 上算 CRC32（U-Boot `crc32` 同多项式）：
  `python3 -c "import zlib; print(hex(zlib.crc32(open('slot.bin','rb').read()) & 0xffffffff))"`
- 每个槽镜像前 8 字节应为 `00 00 01 00 55 aa 9d d1`；kernel 起点（镜像 `+0x80000`）应为 `d0 0d fe ed`；
  rootfs 起点（镜像 `+0x7c0000`）应为 `68 73 71 73`（`hsqs`）。

### 2.2 TTL 物理接线与只读验证

- 串口参数：**115200 8N1**，`console=ttyMSM0,115200n8`（实机 cmdline）。
- 引脚：实机 1.0.12 `MP03.1` DTS 的 `blsp0_uart_pins` 为 **GPIO20 / GPIO21，function `blsp0_uart0`**
  （按同系列命名 gpio20=RX、gpio21=TX；以实际板上 UART 焊盘/测试点为准）。
- USB-TTL 用 **3.3V 电平**：GND ↔ 板 GND；适配器 RX ← 板 TX；适配器 TX → 板 RX；**不接 VCC/5V**。
- 上电前开始抓日志，能看到原厂 1.0.12 启动日志（`U-Boot 2016.01 ... Dec 28 2023`、`input <abort key> to stop autoboot in ... ms`）
  才说明接线正确；无输出先对调 TX/RX，仍无输出检查焊盘/供电。

### 2.3 抢 U-Boot 提示符（必须成功一次）

```bash
# 电脑端（Linux）：先启动抓取脚本，再给路由器上电/断电重启
python3 tools/ttl_catch_prompt.py /dev/ttyUSB0
# 脚本会每 0.25s 发一个单字节 's'；看到 IPQ5018# 立即停止发送并进入透传；Ctrl-] 退出
```

成功后进入 `IPQ5018#`，做只读检查：

```text
help
printenv
```

确认 `nand`、`tftpboot`、`crc32`、`setenv`、`printenv`、`bootm`、`ping`、`reset` 都存在；记下 `ipaddr`/`serverip`/`ethact` 默认值。
**此时不要写任何 flash**，验证完直接 `reset`。

### 2.4 U-Boot 网络 / TFTP 预检（必须成功）

1. PC 网线直连路由器任一 LAN 口；PC 网卡设静态 `192.168.1.2/24`（无网关）；
2. PC 启 TFTP 服务器（`tftpd-hpa` / `atftpd` / `dnsmasq --enable-tftp`），root 目录放一个 1KiB 的 `test.bin`；
3. 重新抢到 `IPQ5018#`，执行（`ethact` 若 `eth1` 不通改试 `eth0`，或换 LAN 口/网线）：

```text
setenv ipaddr 192.168.1.1
setenv serverip 192.168.1.2
setenv netmask 255.255.255.0
setenv ethact eth1
ping 192.168.1.2
tftpboot 0x44000000 test.bin
crc32 0x44000000 0x400
reset
```

`tftpboot` 成功且 `crc32` 与 PC 上 `test.bin` 一致 → **TTL 回退通道已打通**。
失败时排查：TFTP 服务/防火墙、PC IP、`ethact`（`eth0`/`eth1`）、网口、U-Boot 是否识别 link；**修不通就不要刷**。

### 2.5 设备映射与只读核对（逐台执行，不能混用）

| 设备 | 当前 boot_flag | 活跃槽 | 非活跃槽（写入目标） | 槽物理起点 | 写完后 boot_flag | 用哪个槽镜像 |
|---|---|---|---|---|---|---|
| r1 | `01` | 低槽 B（`0x800000`） | **高槽 A** | **`0x4800000`** | `02`（`bootflag_02.bin`） | `op_single_high_*_0x4800000.bin` |
| master / r2 | `02` | 高槽 A（`0x4800000`） | **低槽 B** | **`0x800000`** | `01`（`bootflag_01.bin`） | `op_single_low_*_0x800000.bin` |

在设备 Linux 侧只读复核（任选其一或全部；不写）：

```sh
head -c 16 /dev/mtd14 | hexdump -C
#  r1: 55 aa 42 46 00 00 00 01 ff...；master/r2: ... 00 00 00 02 ff...
dd if=/dev/mtd13 bs=1 count=256 2>/dev/null | hexdump -C
#  r1 +0x50 应为 04 80 00 00（高槽）；master/r2 +0x50 应为 00 80 00 00（低槽）
#  三台 +0x90 均应为 6a 77 85 10 5b 00 d3 2e bf 17 4f 09 5e a5 1f 32
cat /sys/class/mtd/mtd13/offset 2>/dev/null   # 若节点存在：r1=75497472(0x4800000)，master/r2=8388608(0x800000)
```

任何一项与表中不符 → **停止，不刷**（说明 `/proc/mtd` 逻辑编号或槽位假设不成立，需要按实际再核对）。
**禁止** 用 `dd of=/dev/mtd*`；**禁止** 写活跃槽、`mtd0/mtd1/mtd2/mtd3/mtd7/mtd14` 之外的猜测地址。

---

## 3. 正式刷写流程（TTL U-Boot 方式，以 r1 为例）

> master/r2 把所有“高槽”换成“低槽”：`0x4800000`→`0x800000`、`bootflag_02`→`bootflag_01`、
> 槽镜像换 `op_single_low_*_0x800000.bin`。**不要用 master 的 mtd8 活跃头当模板**；现成镜像已按各自 mtd13 头构造。

### 3.0 建议先做 1.0.12mod 演练（强烈推荐）

用 `op_single_high_1.0.12mod_0x4800000.bin` 走一遍 3.1–3.5（同 scv1 分支、只加 dropbear，风险最低），
确认新槽能启动后，**故意做一次 TTL 回退演练**（第 4 节 Case 2，把旧 `bootflag_01.bin` 写回并重启，确认能回原 1.0.12）。
通过后再刷 1.0.18。1.0.12mod 的测试口令在私有 `NO-TTL-FLASH.md`，刷后尽快改密。

### 3.1 准备 PC 端

- TFTP root 放：目标槽镜像（`slot.bin`）、`bootflag_02.bin`（r1；master/r2 用 `bootflag_01.bin`）、
  **以及回退用的旧 `bootflag_01.bin`（r1）或 `bootflag_02.bin`（master/r2）也一起放好**；
- PC 网卡 `192.168.1.2/24`，网线接 LAN 口；USB-TTL 接好；
- 启动 `python3 tools/ttl_catch_prompt.py /dev/ttyUSB0`，再给路由器上电，抓到 `IPQ5018#` 后停发。

### 3.2 设置网络并 TFTP 槽镜像到 RAM

```text
setenv ipaddr 192.168.1.1
setenv serverip 192.168.1.2
setenv netmask 255.255.255.0
setenv ethact eth1          # 若不通试 eth0（按 2.4 预检结果）
tftpboot 0x44000000 slot.bin
```

等待约 20–60 秒传完 20,709,376 B（TFTP 期间不要动网线/断电）。校验：

```text
crc32 0x44000000 0x13C0000
```

结果必须等于第 2.1 节表中对应镜像的 CRC32（r1 1.0.18 = `0xFECD5BD7`；master/r2 = `0xF32BE1C7`）。
不一致 → 重新传输，**不要写 flash**。
可选快速目检：`md.b 0x44000000 8`（应 `00 00 01 00 55 aa 9d d1`）。

### 3.3 只写非活跃槽并回读校验

r1（高槽，起点 `0x4800000`）：

```text
nand device 0
nand erase 0x4800000 0x13C0000
nand write 0x44000000 0x4800000 0x13C0000
nand read  0x44000000 0x4800000 0x13C0000
crc32 0x44000000 0x13C0000
```

master/r2（低槽，起点 `0x800000`）：

```text
nand device 0
nand erase 0x800000 0x13C0000
nand write 0x44000000 0x800000 0x13C0000
nand read  0x44000000 0x800000 0x13C0000
crc32 0x44000000 0x13C0000
```

- 回读 `crc32` 必须与写入前一致；任何 `nand` 报错/坏块/CRC 不一致 → **不要改 `boot_flag`**，直接 `reset` 回旧槽；
- 此时 `boot_flag` 仍指向旧槽，重启也是旧系统；
- 该范围不包含 `0x4700000`/`0x700000` 的 u-boot 区（高槽从 `0x4800000` 开始，低槽从 `0x800000` 开始）。

### 3.4 切 `boot_flag`（校验通过后才做）

r1 写 `bootflag_02.bin`；master/r2 写 `bootflag_01.bin`：

```text
tftpboot 0x46000000 bootflag_02.bin
crc32 0x46000000 0x20000
nand erase 0x4000000 0x20000
nand write 0x46000000 0x4000000 0x20000
nand read  0x46000000 0x4000000 0x20000
crc32 0x46000000 0x20000
md.b 0x46000000 8
```

- `crc32` 应等于 `bootflag_02.bin` 的 `0x8A18357B`（r1）/ `bootflag_01.bin` 的 `0xDDFAF8C9`（master/r2）；
- `md.b` 应显示 `55 aa 42 46 00 00 00 02`（r1）或 `... 00 01`（master/r2）；
- 确认无误后：

```text
reset
```

### 3.5 观察启动与验收

- 串口日志应依次看到：一级校验目标槽通过（r1 为 `image_2 pass`；master/r2 为 `image_1 pass`）→ 解压/跳转二级 u-boot →
  `nand read` 1.0.18 FIT → kernel 启动 → 挂载 rootfs（`root=/dev/mtdblock6` 为当前活跃槽 rootfs）；
- 进入系统后检查：Web 管理（1.0.18 默认 IP 可能 `192.168.2.1`；旧 overlay 可能保留原网段配置）、SSH（1.0.18 原样 rootfs 无 dropbear，
  依赖旧 overlay 中的 dropbear）、`iw dev`（2.4G+5G）、`lsmod`（NSS）、`/proc/cmdline`、`/proc/mtd`；
- 1.0.12mod 同法验证 + 测试回退；1.0.18 业务层未验证，出现异常按第 4 节回退。

---

## 4. 最坏情况：TTL 回退（必须提前演练）

### Case 0：还没写 `boot_flag` 就出错（TFTP/CRC/`nand` 报错）
直接 `reset` → 旧槽原样启动（`boot_flag` 未变）。修复后重来或放弃。

### Case 1：切了 flag，一级校验新槽失败
串口会打印 `Image_1 check failed, to check image_2 now` 或反向，然后校验旧槽通过并**自动把 `boot_flag` 写回旧值**，
启动旧 1.0.12。无需操作；检查槽镜像/CRC 后再决定。

### Case 2：新槽校验通过，但内核 panic / 卡死 / 网络不通 / 无法登录（重点回退路径）

1. 断电重启，按 2.3 用 `ttl_catch_prompt.py` 抢到 `IPQ5018#`（若一次没抢到，重新上电多试几次）；
2. 把**旧 flag** 写回（r1 用 `bootflag_01.bin`；master/r2 用 `bootflag_02.bin`）：

```text
setenv ipaddr 192.168.1.1
setenv serverip 192.168.1.2
setenv netmask 255.255.255.0
setenv ethact eth1
tftpboot 0x46000000 bootflag_old.bin
crc32 0x46000000 0x20000
nand device 0
nand erase 0x4000000 0x20000
nand write 0x46000000 0x4000000 0x20000
nand read  0x46000000 0x4000000 0x20000
crc32 0x46000000 0x20000
md.b 0x46000000 8
reset
```

3. 重启后一级校验旧槽并启动 1.0.12；**旧槽从未被写过，配置/固件原样保留**。
4. 若新槽其实能进系统只是功能异常，也可以系统内用 `mtd` 工具写回旧 flag（见 `NO-TTL-FLASH.md`），但 TTL 路径始终可用。

### Case 3：两槽都校验失败（理论上不会发生）
活跃槽全程未写，不应出现；若真出现，一级会进 Web failsafe（需要 TP RSA 签名才能收包）。
仍可 TTL 抢提示符用 TFTP 重写已知完好槽；若一级本身也异常（从未写过 `mtd0`，不应发生），最后手段是 NAND 编程器
恢复全盘备份——但这已超出 TTL 范围，所以**任何写 `mtd0` 的操作都是红线**。

---

## 5. 与 Linux root + mtd 方案（NO-TTL-FLASH.md）的关系

- 若已通过本方案 2.3/2.4 的 TTL+TFTP 预检，**优先全程在 U-Boot 里刷**：不依赖尚未真机验证的 armel `mtd` 工具，
  且同一 U-Boot 提示符就是回退入口。
- 若 U-Boot 提示符能进但 TFTP 不通：**不要刷**；先解决网络/TFTP（换口/`ethact`/TFTP 服务）。
- 若你坚持用 root+mtd 写槽（`NO-TTL-FLASH.md`）：只有在 TTL 提示符 + TFTP 预检也已通过时才满足“最坏可 TTL 回退”；
  否则一旦新槽业务层失联，root 侧无法登入，TTL 没有 TFTP 也写不回 `boot_flag`。

---

## 6. 禁止事项

- 禁止写 `mtd0`（一级 u-boot）、`0x700000/0x4700000`（二级 u-boot）、活跃槽任意区域、`mtd1 factory_info`、`mtd2 art`、`mtd3 config`（除正常系统配置外）；
- 禁止 `dd of=/dev/mtd*`；禁止整擦 `mtd13` 以外分区；禁止在 `crc32` 回读不一致时写 `boot_flag`；
- 禁止无 TTL 预检就刷；禁止一次动两台以上；禁止刷没有校验过 SHA-256/CRC32 的镜像；
- 写入/切换期间不要断电；优先用有线网口 + 稳定电源。

---

## 7. 未验证项（如实声明）

1. 本方案未在三台真机上执行；`IPQ5018#` 抢窗口时序（500ms）与 `tools/ttl_catch_prompt.py` 的实际串口表现需先用只读启动验证；
2. U-Boot 一级界面的 `tftpboot`/`nand erase/write` 命令语法与网络 `ethact`（eth0/eth1）/RTL8367S link 需按 2.4 预检实测；
3. 硬件 UART 焊盘/测试点位置（GPIO20/21）与物理接线需按实机确认（本档案无实物照片）；
4. 1.0.18 业务层（OEM 不匹配、overlay、IP、SSH、Wi-Fi/Mesh/NSS）未验证；1.0.12mod 也仅离线构建；
5. 若实际 U-Boot 版本/环境与 `mtd0` 反汇编不符（例如被人改过），以现场 `help`/`printenv` 为准，预检不通过就停止。
