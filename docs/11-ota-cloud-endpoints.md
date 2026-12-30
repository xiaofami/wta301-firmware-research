# 11 OTA / 云端升级地址与固件获取可行性（2026-12-30）

> 机制深挖（连接模式/身份参数/配置模型/两条通道的完整拆解）见
> [`18-cloud-channel-upgrade-mechanism.md`](18-cloud-channel-upgrade-mechanism.md)。

## 结论

- 1.0.12 / 1.0.18 / 2.0.2 的 rootfs 里**没有静态的 OTA 固件下载 URL**；OTA 走的是
  **“设备先向云端做认证检查，云端返回动态 `fwUrl`”** 的流程。
- 固件里能找到的地址分为两套：
  1. **TP-Link 云（dms / CloudClient）**：`n-deventry.tplinkcloud.com.cn:60443`、
     `n-devs-sgw.tplinkcloud.com.cn:50443` 等；
  2. **中国电信 e-Link / AP 维护平台（elinkclt / apmaintain / ctcapd）**：
     `*.189cube.com`、`101.89.205.213:17915`、`cfg.dbg.cn` 等；
     其固件升级由平台**运行时下发 URL**（`fw_upgrade_with_url` / `upgradeFwFromUrl`），固件里同样没有静态地址。
- 只靠 PC 无法拿到更新的非公开固件：TP-Link 云需要设备 `deviceToken`/绑定关系；电信平台需要平台侧授权/推送。
  本次只做了地址提取、DNS 解析与只读连通性探测，**没有做认证绕过，也没有触发设备升级**。
- 公开渠道检索未发现比用户已有的 `1.0.18 / 2.0.2 / 2.1.2` 更新的 WTA301 固件。

## 1. TP-Link 云 OTA 相关

### 1.1 固件中的域名 / 地址

来自 1.0.18 `conf/oem.xml`（1.0.12 字段更少，2.0.2 与 1.0.18 基本相同）：

| 字段 / 字符串 | 值 |
|---|---|
| `cloudSefDomain` / `cloudSefPort` | `n-deventry.tplinkcloud.com.cn` / **60443**（TLS 证书为 `*.tplinkcloud.com.cn`，签发者 `tp-link-CA`） |
| `cloudSrvDomain` / `cloudSrvPort` | `n-devs-sgw.tplinkcloud.com.cn` / **50443** |
| `smbCloudSefDomain` / `smbCloudSrvDomain` | `n-deventry-smb.tplinkcloud.com.cn` / `n-devs-ssmb.tplinkcloud.com.cn`（1.0.18 新增） |
| `cloudSrvTLD` | `*.tplinkcloud.com.cn` |
| `cloudBrandMacURL` | `http://download.tplinkcloud.com.cn/brand_mac/`（品牌 MAC 库，不是固件） |
| 设备 API（`bin/dms`） | `https://n-device-api.tplinkcloud.com.cn:443/validate` |
| 设备 API 模板（`bin/dms`） | `https://%s:%d/device/v1/%s?deviceToken=%s&deviceId=%s&fwId=%s&fwVer=%s&hwId=%s&deviceHwVer=%s&deviceMac=%s&deviceModel=%s&tcspVer=1.2&deviceName=%s&alias=%s` |
| 其它（dms 内） | `n-cwm-device.tplinkcloud.com.cn`、`tplinkac.tplogin.cn`、`cfg.dbg.cn`、`bandwidth.tp-link.com.cn` |

### 1.2 流程（从 dms 字符串可见）

- 云端配置/状态路径：`/cloud_status/router_request/check_fw_ver`、`/cloud_status/router_request/download_fw`、
  `/cloud_config/cloud_push/new_firmware`、`/cloud_config/cloud_reply/upgrade_info`；
- 自动升级日志：`CloudClient: auto upgrade: get newest fw list before download.`、
  `CloudClient: auto upgrade: find URL is null and abort`、`CloudClient: fwVer=... upgradeinfo->version=...`；
- 字段：`fwUrl`、`fwReleaseLogUrl`、`fwId`、`fwVer`，由云端回复给出后调用 `download_fw` / `upgrade_fw_from_url`；
- `/conf/apdb.json` 中 `"support_cloud_upgrade": true`。

### 1.3 只读探测结果

- DNS 均可解析（如 `n-deventry.tplinkcloud.com.cn → 146.56.252.136`、`n-devs-sgw.tplinkcloud.com.cn → 175.27.147.110`、
  `n-device-api.tplinkcloud.com.cn → 175.27.148.147`）；
- `GET https://n-device-api.tplinkcloud.com.cn:443/validate`（不带参数）返回：
  `HTTP/2 200` + `{"error_code":-20104,"msg":"Parameter doesn't exist"}`；
- `n-deventry.tplinkcloud.com.cn:60443` 可建立 TLS 连接（证书 `*.tplinkcloud.com.cn`），但为 TP-Link 私有云协议，
  无 `deviceToken` 无法走升级检查/下载；未尝试认证绕过。

## 2. 中国电信 e-Link / AP 维护平台

| 来源 | 地址 / 字符串 | 用途 |
|---|---|---|
| `bin/dms` | `apbss1.189cube.com:8085`、`apbss1.189cube.com:8088`、`apbss2.189cube.com` | 电信 e-Link / BSS 服务 |
| `ctcap/apps/elinkclt/files/elinkclt` | `apbss2.189cube.com` | elink 客户端服务端地址 |
| `ctcap/apps/apmaintain/files/apmaintain` | `apmaintain-data-reported.189cube.com:7890`、`b01-data-reported.189cube.com:7890` | 数据上报（DMP） |
| `ctcap/apps/apmaintain/files/apmaintaincfg` | MQTT broker `101.89.205.213:17915` | 维护/上报通道 |
| 固件其它位置 | `cfg.dbg.cn`、`smarthome.ctdevice.ott4china.com` | 调试/电信智能家居相关 |
| `bin/ctcapd`、`bin/dms` | `soho_json_api_do_custom_system_fw_upgrade_with_url`、`upgradeFwFromUrl`、`fw_upgrade_with_url`、`fwUrl` | 平台下发 URL 后升级（URL 不在固件中） |

> `apmaintaincfg` 的 `__global_info__` 中 `enblsend=0, enbldebug=0`；默认不上报。
> 电信通道的固件升级 URL 由平台/管理侧在运行时下发，固件只保留“执行 URL 升级”的入口。

## 3. 对“拿到更新的非公开固件”的评估

| 途径 | 可行性 | 说明 |
|---|---|---|
| 直接猜/构造 TP-Link OTA URL | ❌ | URL 由云端 `fwUrl` 动态下发，需要 `deviceToken`/`fwId` 等绑定参数 |
| 调 `n-device-api.../validate` 获取固件 | ❌（仅公开探测） | 无参数只返回参数错误；需要设备 token/账号绑定 |
| 从设备自身走云 OTA 检查 | ⚠️ 需真机 root + 云端绑定，且可能触发自动升级 | 本次未执行；需要先确认设备云绑定状态，并避免误触发升级 |
| 电信 e-Link/小翼管家平台 | ❌ | 需要平台账号/ACS 推送，固件里没有静态固件地址 |
| 公开网络检索 | 无更新发现 | 现有最新仍是用户已有的 `1.0.18 / 2.0.2 / 2.1.2`；`1.0.18` 是官方资料中“支持易展 2.0”的版本 |

## 4. 2026-12-30 实机在线更新缓存：官方 1.0.12 scv1 整包

在已刷入 1.0.18 的 master 上执行在线更新检查后，`/tmp/etc/config/cloud_config.json` 的
`cloud_reply.upgrade_info` 缓存了服务器下发的升级包信息：

```json
{"type":"0","version":"1.0.12 Build 231228 Rel.45413n","release_date":"2024-01-17",
 "download_url":"http://download.tplinkcloud.com.cn/firmware/wta301scv1_0518_cn_1_0_12_up_boot231228_2023-12-28_13.06.53_1705479675112.bin"}
```

- 下载实测：HTTP 200，17,302,016 B，md5 `8427feedd77c3b481c0a46fc8d1cbbab`，
  sha256 `afb88316e201318488c92d79b2f5fecec637d857e605a836fe6cfcb8f81d2356`
  （仓库文件 `firmware/WTA301_scv1_1.0.12_official.bin`）。
- 拆包核对：内核 FIT md5 `a81120599dc96e4107f0070ee8835207`、rootfs 前 12 MiB md5
  `2c36e5412ed799d9517bdd7c099c0645`，与 `firmware/scv1-1.0.12-baseline/` 完全一致；
  U-Boot 2016.01 (Dec 28 2023)，rootfs `bytes_used=0xaadfda`。确认是 scv1 官方 1.0.12 整包。
- **为什么 1.0.18 检查在线更新会提示 1.0.12**：1.0.18 属于 `WTA301v1` 分支、构建 `230608`；1.0.12 是
  `WTA301scv1` 分支、构建 `231228`（2024-01-17 发布），比 1.0.18 晚约 7 个月。设备共享配置卷保留 scv1 通道，
  TP-Link 云返回 scv1 通道最新官方包，所以页面提示 1.0.12。它是另一分支的较新构建，不是把 1.0.18
  当旧版本回退的错误，但**不要点安装**，否则官方升级流程会把设备换回 1.0.12（并可能覆盖当前 overlay 安排）。
- 该 URL 来自设备自身已完成的在线更新检查缓存；没有触发下载/安装升级，没有做鉴权绕过。

## 5. 更多 OEM 分支

各 OEM 分支已知版本、公开网盘/论坛来源与 `download.tplinkcloud.com.cn/firmware/` 是否能列目录的核对见 [docs/16-oem-branch-firmware-sources.md](16-oem-branch-firmware-sources.md)。

## 4. 未做/风险声明

- 未在设备上执行云升级检查、未触发任何 OTA/自动升级、未改动设备配置；
- 未对 TP-Link/电信接口做鉴权破解或暴力尝试；
- 若后续用设备自身做只读 OTA 查询，应先确认云绑定状态并拦截自动下载/安装，避免把设备升级到不可控版本。
