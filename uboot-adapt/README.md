# WTA301scv1 A-MP03.1 适配社区 Web U-Boot（源码适配包）

本目录把社区项目
[`HeRockOne/TP-Link-WTA301-uboot-kit`](https://github.com/HeRockOne/TP-Link-WTA301-uboot-kit)
（P23 源码：U-Boot 2016.01 / QSDK 12.5 + 网页恢复/切槽/双槽写入，GPL-2.0）**适配到我们四台
WTA301scv1 的 A-MP03.1 硬件**。只改了板级 DTS，没有改 failsafe/刷写/双槽逻辑。

> 状态：**源码适配完成；DTS 已用 clang cpp + DTC 1.7.0 离线编译通过并回读校验关键字段**
> （见 [`dtc-validation.txt`](dtc-validation.txt)）；**尚未交叉编译整份 U-Boot、尚未上板刷写、未实机验证**。
> 编译 recipe 与 GitHub Actions workflow 已随仓库提供（`.github/workflows/build-uboot-a-mp03.1.yml`，
> 副本在 `uboot-adapt/github-actions-build-uboot-a-mp03.1.yml`；workflow_dispatch 或 push 触发）。
> 产物为 `uboot_slot_0x40000.bin` 与 `u-boot.bin`；本地 Linux 也可直接按下面命令构建。
> **尚未上板刷写、未实机验证**；
> 上板前必须准备 TTL 串口和完整备份，见本文末。
> 上游固定引用：uboot-kit commit `473ff66aa1abc5a069d870d323fca29cd5b3bb5e`；
> uboot-qsdk12.5-build commit `9ce315735ac88fd0a7c7697bc527a8616ed0a972`。
> 本目录的 DTS 修改同样以 GPL-2.0 发布（原始版权头保留）。

## 我们四台与作者板的差异（依据：四台实机 1.0.12/1.0.18 内核 DTB + 原厂 U-Boot 内嵌 DTB 表）

| 项目 | 作者板（kit 原 DTS） | 我们四台 A-MP03.1 | 依据 |
|---|---|---|---|
| 2.4G/5G DTB | A/B 混合，machid 0x8040000（mp03.3-m1） | A-MP03.1，**machid 0x8040001 / config@mp03.1** | 1.0.12/1.0.18 官方 U-Boot 解压后内嵌 12 个 FDT 中有 `QCA, IPQ5018-MP03.1`：machid `0x8040001`、config `config@mp03.1`（`MP03.1-C2` 是 0x8040101，不是我们） |
| WPS / Reset 按键 | GPIO 17 / GPIO 20 | **GPIO 31 / GPIO 32** | 1.0.18 A-MP03.1 DTB：`button_pins` 的 `wps_button`=gpio31、`reset_button`=gpio32 |
| 状态 LED | 两个：GPIO 30 (`power_led`) / GPIO 46 (`blink_led`,`system_led`) | **只有 GPIO 19**（`mesh_led_pin`） | 1.0.18 DTB：`system_led_pins/mesh_led_pin`=gpio19 |
| 调试串口 | `serial_gpio` 同时有 GPIO20/21(func0) 与 GPIO28/29(func3) | **console = GPIO20/21（blsp0_uart0）only** | 1.0.18 DTB：`/soc/serial@78af000` status ok，pinctrl `blsp0_uart_pins/blsp0_uart_rx_tx`=gpio20,gpio21；`serial@78b0000` disabled |
| RTL8367S 交换机复位 | GPIO 26 | **GPIO 29** | 1.0.18 DTB：`rtl-instace/switch-reset-gpio` = GPIO29 |
| PHY/交换参考时钟脚 | `switch_gpio = 39` | **同样 39**（A 板 `mdio@90000/phy-reset-gpio` = GPIO39） | 1.0.18 DTB |
| MDIO 引脚 | `ext_mdio_gpio = <36 37>` | 同（gpio36=mdc, gpio37=mdio） | 1.0.18 DTB `mdio_pinmux` |
| PCIe | pci1 `ok` + perst GPIO15（QCN9000） | **两个 PCIe 都 disabled** | 1.0.18 DTB：`pci@80000000`/`pci@a0000000` 均 disabled（无 QCN9000） |
| USB 电源 | `usb0: usb_pwr_gpio = 26` | 保留作者节点（GPIO26 在 A 板原厂 DTS pinctrl 中未使用，USB 驱动在 defconfig 中未启用） | 保守保留，待上板确认 |
| NAND QSPI | GPIO4..9 func2 | 同（qspi_data3..0=GPIO4..7、cs=8、clk=9） | 1.0.18 DTB `qspi_nand_pins` |
| GMAC 配置 | gmac1 unit0 0x39C00000 phy7；gmac2 unit1 0x39D00000，fixed_link_2500，mac_pwr=0xaa545，switch_port_count=5，switch_phy_address 0..4 | 同（A 板 `ess-switch` port@1 forced-speed 2500；唯一 GMAC 基址 0x39D00000；mdio@88000 phy0 reg7） | 1.0.18 DTB/docs/01 |

## 改动清单（只有 `arch/arm/dts/ipq5018-tplink-wta301.dts`）

见 [`adapt-a-mp03.1.patch`](adapt-a-mp03.1.patch)（相对 kit commit 473ff66 的 diff）和
[`ipq5018-tplink-wta301.dts`](ipq5018-tplink-wta301.dts)（可直接替换构建树里的同名文件）：

1. `compatible` → `qca,ipq5018-mp03.1`；`machid = <0x8040001>`；`config_name = "config@mp03.1"`。
2. `/keys`：reset GPIO32、wps GPIO31（`active_level = GPIO_ACTIVE_LOW`、`GPIO_PULL_UP` 沿用作者配置）。
3. `/leds`：改成单节点 `led_mesh`（GPIO19，`label = "power_led","blink_led","system_led"`），
   failsafe 的三种灯态都操作这一颗 LED。极性暂按 active-high（只影响闪烁提示，上板核对）。
4. `/serial@78AF000/serial_gpio`：只保留 GPIO20/21（`blsp0_mux_uart_rx/tx`），去掉 GPIO28/29 的 UART 复用。
5. `pci1` 改为 `disabled`，去掉作者板的 perst GPIO15。
6. `/gmac_cfg`：`rtl8367s_reset_gpio` 26 → **29**；`gmac1_cfg`/`gmac2_cfg`（`switch_gpio=39`、`ext_mdio_gpio=<36 37>`、
   `fixed_link_2500=1`、`mac_pwr=0xaa545`、`switch_port_count=5`、`switch_phy_address=<0 1 2 3 4>`）保留。
7. USB 节点保留作者原样（仅加注释）。

未改：failsafe/网页恢复、TP 头解析与写入（`tplink_tpimg.c`）、切槽（`/bootflag`）、双槽写入（`/upload`）、
RTL8367S 驱动、U-Boot 配置（defconfig）。

## 需要知道的行为（来自上游源码）

- 网页刷机/boot 入口：`/keys` 按键按住上电 → `is_any_button_pressed_for_enough_time()`（3 秒计数，期间
  `led_off("power_led")/led_on("power_led")` 闪烁）→ `run_command("httpd")` 并 `cli_loop()`；或串口在
  `bootdelay` 期间打断进命令行执行 `httpd`；或 `bootipq` 失败。
- `ipq_gpio_init()` 会配置 `/leds`、`/keys`、`/gpio-export` 三个节点的 GPIO；`qca_serial_init()` 会对
  `/serial@78AF000/serial_gpio` 下的所有子节点调用 `qca_gpio_init()`（所以我们删掉了 28/29 那组）。
- U-Boot 的 `CONFIG_LED` 未启用，LED 状态由 `ipq_led.c` 按 `/leds` 的 `label/gpio/active_level` 控制。

## 构建

### GitHub Actions（推荐，无需本地 Linux）

仓库根目录已启用 `.github/workflows/build-uboot-a-mp03.1.yml`（本目录保留同内容副本
`github-actions-build-uboot-a-mp03.1.yml`；workflow_dispatch 或 push 本目录触发）：

- sparse-clone `chenxin527/uboot-qsdk12.5-build` 的 `u-boot-2016/` 与
  `staging_dir/toolchain-arm_cortex-a7_gcc-5.2.0_musl-1.1.16_eabi/`（固定 commit
  `9ce315735ac88fd0a7c7697bc527a8616ed0a972`）；
- clone `HeRockOne/TP-Link-WTA301-uboot-kit`（固定 `473ff66aa1abc5a069d870d323fca29cd5b3bb5e`），覆盖 `files/`；
- 用本目录 DTS 覆盖 `arch/arm/dts/ipq5018-tplink-wta301.dts`；
- `UBOOT_TREE=... TOOLCHAIN_BIN=... OUTDIR=... bash kit/build/build_j1.sh`（`make -j1`，约 3–5 分钟）；
- 上传 artifact `wta301-uboot-a-mp03.1`：`u-boot.bin`、`uboot_slot_0x40000.bin`、`build.log`、`summary.txt`、
  `ipq5018-tplink-wta301.dtb*`、`out_adapt.diff`。

### 本地 Linux（与上面等价）

```bash
git clone --filter=blob:none --no-checkout https://github.com/chenxin527/uboot-qsdk12.5-build.git src
cd src && git sparse-checkout init --no-cone
git sparse-checkout set '/u-boot-2016/' '/staging_dir/toolchain-arm_cortex-a7_gcc-5.2.0_musl-1.1.16_eabi/'
git checkout 9ce315735ac88fd0a7c7697bc527a8616ed0a972 && cd ..
git clone https://github.com/HeRockOne/TP-Link-WTA301-uboot-kit.git kit
git -C kit checkout 473ff66aa1abc5a069d870d323fca29cd5b3bb5e
cp -a kit/files/. src/u-boot-2016/
cp uboot-adapt/ipq5018-tplink-wta301.dts src/u-boot-2016/arch/arm/dts/ipq5018-tplink-wta301.dts
UBOOT_TREE=$PWD/src/u-boot-2016 \
TOOLCHAIN_BIN=$PWD/src/staging_dir/toolchain-arm_cortex-a7_gcc-5.2.0_musl-1.1.16_eabi/bin \
OUTDIR=$PWD/out bash kit/build/build_j1.sh
```

验收（不依赖作者板 P23 的固定 md5，因为 DTS 变了）：

- `u-boot.bin` 解压后明文 ≤ `0xa0000`（655,360 B）；`uboot_slot_0x40000.bin` 恰好 262,144 B；
  `mk_uboot_slot.py` 的 LZMA 往返自检通过（解压后逐字节等于 `u-boot.bin`）；
- `strings u-boot.bin | grep '^U-Boot 2016'` 出现 `U-Boot 2016.01-9ce3157-...` 横幅；
- 产物 md5/sha256 记录在 artifact 的 `summary.txt`。

## 上板前必须满足（下一次操作，不属于本目录产物）

1. 3.3 V USB-TTL 接实机调试串口（A-MP03.1 是 GPIO20(RX)/GPIO21(TX)，115200 8N1），**先确认原厂 U-Boot 日志/提示符可达、能中断**。
2. 完整 128 MB NAND 备份（或至少 mtd0 factory_boot、mtd4/mtd9 normal_boot、mtd14、各槽 TP 头）并核对 md5；
   已有每台 Stage A 备份（OpenList `/139/WTA301-backup/trial202/` 各节点目录）也含 mtd0/4 等。
3. 只写**一个槽**的二级 U-Boot，保留另一个槽的原厂 U-Boot；一级 `factory_boot`（0x0–0x3C0000）**绝不写**。
   写入二级 U-Boot 槽时必须把该槽 TP 头 `+0x90`（= md5(整个 0x40000 槽)）改成新槽的 md5；先写槽后改头，
   中途断电会由一级回退另一槽。具体偏移/命令以 kit `docs/SLOT-LAYOUT.md`、`docs/DUAL-FLASH.md` 为准，
   并在现场结合实机串口读到的槽头核对（我们的 A 板双槽偏移与作者相同：低槽 u-boot `0x700000`、高槽 `0x4700000`，
   但**必须先用自己设备备份复核**）。
4. 刷后先确认：串口打开、`httpd` 能起网页、按键（reset GPIO32/WPS GPIO31）按住上电 3 秒能进网页 failsafe、
   能启动现有 2.0.2 适配槽；确认一个槽工作后再考虑第二个槽。任何一步不符立即用另一槽/串口回退。
5. 当前四台活跃槽：s/r2/master 为高槽（flag=02，非活跃槽为低槽）；r1 为低槽（flag=01，非活跃槽为高槽）。
   每台写入前还要重新 `dd if=/dev/mtd13 bs=131072 count=1` 核对当前非活跃槽头（不要用旧记录）。

**未上板验证项**：按键按下电平（沿用 active-low+pullup）、LED 极性、RTL8367S 复位/交换初始化在 A 板的实际表现、
USB 节点保留的影响、社区 P23 双槽写入逻辑（作者也标为未上板）。不要把这套产物用于正在承载业务的四台设备，
除非你接受“可能救不回来”的前提并已接通串口。

> 构建注意：`scripts/Makefile.lib` 的 dtbtable 规则会对 DTS 执行 `grep machid` 并只接受一行（`machid = <...>;`），
> 因此适配 DTS 的注释里把 `machid` 写成了 `mach-id`，否则 git 的 `printf %d` 会拿到整段注释导致构建失败。

> 构建环境补充：QSDK 2016 源码里有少量无害警告（如 `board_init.c` 的未使用变量）在 `-Werror` 下会中断构建，
> workflow 构建时设置了 `KCFLAGS="-Wno-error"`（不改变代码行为）。

> 上游源码补丁 2：kit 新增的 `board/qca/arm/common/tplink_tpimg.c` 也需要在
> `board/qca/arm/common/Makefile` 中加入 `obj-$(CONFIG_HTTPD) += tplink_tpimg.o`（作者本地树有，pin 的上游树缺）。

> 上游源码补丁 3：kit 的 `tplink_tpimg.c` 调用 `md5_starts/md5_update/md5_finish`，而 pinned 上游
> `lib/md5.c` 只有 `static` 的 `MD5Init/MD5Update/MD5Final`，`md5.h` 也未声明这三个函数；
> workflow 在 `md5.c` 末尾加三个薄封装并在 `md5.h` 补声明（MD5 结果与标准一致）。

> 体积修正：上游 `failsafe/fsdata/` 还有旧的 `main.js`/`style.css` 等页面，而 kit 的网页是单文件
> `index.html`。不删除旧文件时它们也会被 `makefsdata` gzip 进 U-Boot，额外约 94 KB 已压缩数据，
> 导致 LZMA 槽镜像 314 KB 超过 0x40000；workflow 只保留 `index.html`（与 kit 设计一致），
> 这样明文约 423 KB、LZMA 槽镜像约 220 KB，可以装进 256 KB 槽。

## 上板前的源码层复核（2026-01-01）

对照实机 `/proc/device-tree`、原厂 1.0.18 U-Boot 内嵌 `QCA, IPQ5018-MP03.1` DTB 以及本机
`u-boot-2016/arch/arm/dts/ipq5018-mp03.1.dts`，又修正了三处关键点：

1. **串口 pinmux**：适配 DTS 的 console 引脚改为 `func = <1>`（`blsp0_uart0`），RX 下拉、TX 无上下拉，
   与 stock `ipq5018-mp03.1.dts` 完全一致。此前沿用作者板的 `func=<0>` 会把 GPIO20/21 配回普通 GPIO，
   导致 U-Boot 串口无输出。
2. **启动 FIT 配置选择**：WTA301 的 kernel FIT 根 `default = "config@mp02.1"`，直接 `bootm 0x44000000`
   会选错板型 DTB。`tplink_tpimg-fixes.patch` 让 `tpl_boot_one()` 按 U-Boot 根 DTB 的
   `config_name` 列表（`config@mp03.1`）拼出 `bootm 0x44000000#config@mp03.1`；同时默认 bootargs 改为
   A-MP03.1 活动槽的 `root=/dev/mtdblock6 rootfstype=squashfs ubi.mtd=7 ubi.mtd=3 rootwait swiotlb=1`
   （当前 1.0.12/1.0.18/2.0.2-adapted 内核虽带内置强制 cmdline，这里仍写成对非强制内核也正确的值）。
3. **gmac2 交换机端口数**：`switch_port_count = <4>`、`switch_phy_address = <0 1 2 3>`（与 stock MP03.1
   U-Boot DTS 和实机内核 DTB 的 4 个 PHY 一致）；USB 节点去掉作者板的 GPIO26 声明，仅保留
   `ssphy = <1>`（defconfig 未启用 USB）。

4. **只写单槽的槽位映射**：kit P23 的 `tpimg_uboot_write()` 对 `tpimg_uboot_target=1/2` 的写入顺序写反了
   （选 image_1 会写 image_2，选 image_2 会两槽都写）。`tplink_tpimg-fixes.patch` 改为 `w2` 只写 image_2、
   `w1` 只写 image_1，两槽都写时仍保持先 image_2 后 image_1，方便上板时只写一个槽保留另一槽原厂 U-Boot。

## 已验证的构建产物（GitHub Actions run 53061110695，2027-01-01）

- 构建平台：GitHub Actions `ubuntu-24.04`，工具链 `OpenWrt GCC 5.2.0`（固定 commit），工作流成功。
- `u-boot.bin`：436,264 字节（0x6a828），banner `U-Boot 2016.01-9ce3157-dirty`；
  md5 `6468afac6fe707af27ca6b6063540413`，
  sha256 `fe5e24f996b1438b9f33ba81ec0469f88c0da4aa295f8488613d57ff9c9f02ae`。
- `uboot_slot_0x40000.bin`：262,144 字节（0x40000），LZMA-Alone 压缩后 232,795 字节（0x38d5b，占槽 88.8%），
  其余 0xFF 填充；解压逐字节等于 `u-boot.bin`；
  md5 `58fbc2fd880e3f04e3bf43de45a536de`，
  sha256 `56607c09bec2a6ecce4cea3e313366c2cc34f22999baf49d84eba66cd0404d42`，
  crc32 `0x70c95681`。
- 内嵌 combined DTB 表：1 条目，machid `0x08040001`，解压后 4,560 字节；回读 DTB 的串口
  `gpio20/21 func=1`、`led_mesh gpio19`、`keys reset=32/wps=31`、`rtl8367s_reset_gpio=29`、
  `switch_port_count=4`、`switch_phy_address=<0 1 2 3>`、PCIe 两个 disabled、`ssphy=1` 全部与预期一致。
- 注：U-Boot 版本字符串带编译时刻，重新编译会产生不同 md5，属正常；以上哈希对应本次 artifact。
- 本机保存：`/Users/pico/wta301-uboot-adapt/out/latest-u-boot.bin` 与
  `/Users/pico/wta301-uboot-adapt/out/latest-uboot_slot_0x40000.bin`。

下一步仍是上板前确认：TTL 串口（GPIO20/21，3.3V）+ 全量备份 + 只写一个槽并同步该槽 TP 头 `+0x90`
（`58fbc2fd880e3f04e3bf43de45a536de`），保留另一槽原厂 U-Boot；切勿写一级 `factory_boot`。

5. **U-Boot 槽上传校验加强**：`tpimg_uboot_validate()` 以前只检查 0x40000 长度，任意 256 KB 文件都会通过并写入
   （一级只比 +0x90 的 md5，md5 对就跳转）。现在在写入前实际解压 LZMA 并检查 ARM reset 向量与 `U-Boot 20` banner，
   不合格的槽镜像在网页校验/`tpluboot` 阶段就被拒绝。
6. **启动槽头校验**：`tpl_boot_one()` 增加 kernel offset 必须等于该槽几何（`0x4880000` / `0x880000`）的检查，
   避免坏头把 `nand read` 引到错误地址。
