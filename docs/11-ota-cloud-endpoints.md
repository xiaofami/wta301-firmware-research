# 11 OTA / 云端升级地址与固件获取可行性（2026-12-30）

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

## 4. 未做/风险声明

- 未在设备上执行云升级检查、未触发任何 OTA/自动升级、未改动设备配置；
- 未对 TP-Link/电信接口做鉴权破解或暴力尝试；
- 若后续用设备自身做只读 OTA 查询，应先确认云绑定状态并拦截自动下载/安装，避免把设备升级到不可控版本。
