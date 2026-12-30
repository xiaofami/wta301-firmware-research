# 18 云通道与在线升级机制深挖（TP-Link 云 / 电信 e-Link 两条通道）

> 证据等级标注：**[实测]** = 四台实机日志/缓存实录；**[字符串]** = 1.0.18
> `bin/dms`、`bin/ctcapd` 等二进制字符串与函数名；**[配置]** = rootfs 的
> `conf/oem.xml`、`conf/model.xml`、模板与 Web 前端代码；**[推断]** = 由以上推导、
> 未抓包/未反汇编到指令级确认的部分。公开文档不含任何真实 token/SN/MAC。

## 0. 结论速览

- 设备上其实有**两条互不相干的升级通道**：
  1. **TP-Link 云**（`dms` 的 CloudClient）——负责绑定/App 管理与在线升级提示；是「刷了 1.0.18
     还推 scv1 1.0.12」的那条；
  2. **电信 e-Link / AP 维护平台**（`ctcapd` / `elinkclt` / `apmaintain`）——平台可直接下发 URL 让设备升级，
     与 TP 云无关。
- TP 云的域名和端口在 scv1(1.0.12) 与 v1(1.0.18) 的 `oem.xml` 里**完全相同** [配置]；
  服务器靠请求里的**身份参数**（`deviceToken/fwId/hwId/deviceModel` 等）区分通道，
  不靠域名、也不靠 rootfs 里的 `oem.xml` [字符串]。
- 固件下载 URL 不写死在固件里：云端按身份返回「该通道的最新构建」，
  填入 `cloud_reply.upgrade_info.download_url` 后 Web 才显示 [实测]。
- 因此本机（登记身份仍是 scv1）在 1.0.18 上看到 scv1 1.0.12 是预期行为；
  点「安装」到底会被本地校验拒绝、还是被装回，**未验证，两头都不能赌**，见 §5。

## 1. 通道全景

```text
TP-Link 云通道（dms / CloudClient）
├─ SEF 长连接   n-deventry.tplinkcloud.com.cn:60443
│   └─ 心跳保持 / 云推送（新固件通知、配置下发、设备状态同步）
├─ SRV 服务网关 n-devs-sgw.tplinkcloud.com.cn:50443
│   └─ HTTPS API：device/v1/...（身份参数在 query 里）、插件更新、配置上传等
├─ 设备校验 API https://n-device-api.tplinkcloud.com.cn:443/validate
└─ 固件 CDN     download.tplinkcloud.com.cn（upgrade_info.download_url 动态给出）

电信 e-Link 通道（ctcapd / elinkclt / apmaintain）
├─ apbss1/2.189cube.com:8085/8088（dms 与 elinkclt 内置）
├─ apmaintain-data-reported.189cube.com:7890 / MQTT 101.89.205.213:17915（数据上报，默认可关）
└─ 平台下发升级 URL → ctcapdUpgrade / upgradeFwFromUrl（URL 运行时下发，固件里没有静态地址）
```

## 2. TP-Link 云：端点与证书

| 端点 | 值 | 用途 | 证据 |
|---|---|---|---|
| `cloudSefDomain:cloudSefPort` | `n-deventry.tplinkcloud.com.cn:60443` | SEF 入口：长连接/短连接、推送与心跳 | [配置][字符串] |
| `cloudSrvDomain:cloudSrvPort` | `n-devs-sgw.tplinkcloud.com.cn:50443` | SRV 服务网关：HTTPS 业务 API | [配置][字符串] |
| `smbCloudSefDomain` / `smbCloudSrvDomain` | `n-deventry-smb.tplinkcloud.com.cn` / `n-devs-ssmb.tplinkcloud.com.cn` | 1.0.18 新增的小微企业云入口（端口字段未新增，推断仍用 60443/50443） | [配置][推断] |
| 设备 API | `https://n-device-api.tplinkcloud.com.cn:443/validate` | 设备合法性校验（无参数返回 `error_code=-20104`） | [字符串][实测] |
| 品牌 MAC 库 | `http://download.tplinkcloud.com.cn/brand_mac/` | 不是固件：按 MAC 前缀查品牌信息 | [配置] |
| TLS 证书 | `*.tplinkcloud.com.cn`，签发者 `tp-link-CA`（`/conf/tp-link-root-CA.pem`，2018–2068） | SEF/SRV 的 TLS 校验根 | [配置] |

> scv1 与 v1 两份 `oem.xml` 的上述字段逐字相同（v1 只多了 smbCloud 两个域名和
> `facIp` 等）[配置]——**通道是服务端按身份参数分的，不是靠域名分流的**。

## 3. 身份参数：服务器靠什么认出「这是台 scv1」

SRV 的设备 API 请求模板（`bin/dms` 字符串，可见原文）[字符串]：

```text
https://%s:%d/device/v1/%s?deviceToken=%s&deviceId=%s&fwId=%s&fwVer=%s&hwId=%s
  &deviceHwVer=%s&deviceMac=%s&deviceModel=%s&tcspVer=1.2&deviceName=%s&alias=%s
/tums/devmsg/v1/%s?deviceToken=%s        （另一条设备消息上报路径）
```

| 参数 | 含义 | 来源（推断级，标注依据） |
|---|---|---|
| `deviceToken` | 云端签发给本机绑定的令牌；为空直接报错 `no deviceToken!` / `deviceToken is NULL.` | 注册/绑定后保存在云配置模型（`cloud_config` 持久包）[字符串][推断] |
| `deviceId` | 云端设备 ID | 绑定时注册获得 [推断] |
| `fwId` | 当前固件通道 ID（决定服务器下发哪个分支的包） | 固件/产线常量 `STR_DEVICE_FWID`，与 `factory_info` 一同写入（`MacTool: Write hwIDDes…`）[字符串] |
| `hwId` | 硬件 ID | `STR_DEVICE_HWID`，同样来自产线 `factory_info` [字符串] |
| `fwVer` | 当前固件版本 | 本地版本（`getFwCurrentVer`、日志 `fwVer=%s, upgradeinfo->version=%s`）[字符串] |
| `deviceHwVer` | 硬件版本 | `1.1`（`custom_model.xml` 的 hwVersion）[配置] |
| `deviceMac` / `deviceModel` | MAC / 型号名 | `factory_info` 的 MAC 与 `WTA301` [配置][推断] |
| `deviceName` / `alias` | 用户在云端给设备起的名称/备注 | `cloud_device/info` 配置项 [配置] |

**关键点**：`fwId/hwId/deviceToken` 是**产线/绑定注入的身份**，不是 rootfs 文本。
我们刷的是 rootfs（`oem.xml` 已是原生 v1 文本），这三项一个字没变 [实测推论]，
所以服务器的应答通道仍是 scv1——这就是「推 1.0.12」的根因（见 `docs/15` §4.3、§4.7）。

## 4. 连接模式：长连接推送 vs 短连接轮询

`cloud_config` 模板里的 `connect_option` 给了两个默认值 [配置]：

| 项 | 默认值 | 含义 |
|---|---|---|
| `heartBeatInterval` | 235 秒 | 长连接模式下的心跳间隔（`cloudComHeartbeatSend` 等） |
| `connectInterval` | 259200 秒（3 天） | 短连接模式下主动重连检查的间隔 |

`dms` 字符串显示两种模式都存在且可切换 [字符串]：

```text
CloudClient: cloudClient start link SEF. connectMode=%d(0 is short).
CloudClient: Into long connection mode, heartbeatIntervel:%d …
CloudClient: Into short connection mode, connectInterval:%d.
CE: %d cloudCom(sef) stopConnect=%d,reconnectTime=%d.
```

- **长连接**：与 SEF（60443）保持 TLS 长连接，云推送直接到达——新固件通知走
  `cloud_push/new_firmware`（字段 `fw_new_notify/fw_update_type/display_type/content/msg_id`）[配置]。
- **短连接**：按 `connectInterval` 周期性主动连一次拉状态（省电/省流量型号常用）[推断]。
- 推送到达后 `newFirmware` 进配置模型，`autoUpdateTimer` 被唤醒 [字符串]：

```text
CloudClient: after %d seconds do auto update
CloudClient: after one day, random time is comming, do auto update
CloudClient: auto upgrade: get newest fw list before download.
```

即存在**定时自动检查**（开机延迟随机秒数 / 每日随机时间），不只是用户手点。
自动升级有重试节流（`get newest fw list every %d times download attemps`）[字符串]。

## 5. 配置模型：升级状态存在哪、Web 怎么显示

运行时配置模型文件为 `/tmp/etc/config/cloud_config.json`（持久化进共享配置包 mtd3）[配置]：

| 路径 | 方向 | 内容 |
|---|---|---|
| `cloud_config/router_post/*` | Web/用户 → dms | bind / login / register / reset_cloud_pwd 等动作参数 |
| `cloud_config/cloud_reply/upgrade_info` | 云 → 设备（缓存） | `type/version/release_date/download_url/location/release_log(_url)`，Web 升级页显示的就是它 |
| `cloud_config/cloud_push/new_firmware` | 云推送 → 设备 | `fw_new_notify/fw_update_type/display_type/content/notify_time` |
| `cloud_status/router_request/check_fw_ver`、`download_fw` | 异步动作状态 | `owner/action_status/err_code`，Web 轮询它显示进度 |

Web 前端（`web-static/dynaform/uci.js`）里 `uciCloudConfig` 把 `upgradeInfo`
（`version/release_date/download_url`）暴露给升级页 [配置]。实机抓到的缓存即本仓库
`docs/11` §4 记录的那条 scv1 1.0.12 记录（`type=0`）[实测]。

**本地还有一次「是不是最新」判断**：字符串有
`the cur soft ver is newest`、`now the upgradeInfo is empty, reply the EFWNEWEST(-50910) to UI!`、
`fwVer=%s, upgradeinfo->version=%s` [字符串]。即 dms 会把本地 `fwVer` 与云端回填的 `version` 比对；
但云端回什么取决于身份通道（§3），本地比对改不了下发结果。

## 6. 在线升级执行链（含自动升级）与本地校验

动作链（函数名/字符串级证据）[字符串]：

```text
check_fw_ver ──► 云返回 upgrade_info（version + download_url）
   └─► download_fw：HTTP 下载（解析 Content-Length、分片续收、超时重试）
        └─► 本地校验（四道）：
            1) flashCheckRsaSign —— RSA-1024 签名（公钥 /conf/flash_sign_pk.pem，私钥不在设备）
            2) Check product id failed. —— 包内 prodId vs 设备 prodId
            3) checkHwID / checkFwID —— 包支持的 HwID/FwID vs 本机 factory 的 HwID/FwID
            4) Check firmware version error / checkFwUpgradeInfo —— 版本不回退等
        └─► upgrade_fw_from_url / do_fwHandle ──► 写非活跃槽 ──► reboot
             （另有 download_fw_only 只下载不安装；upgradeFwHandleRebootCb / NoRebootCb 回调）
```

两条值得注意的分支行为 [字符串]：

- `download_fw_and_upgrade` 与 `download_fw_only` 并存：存在「只下载」与「下载并安装」两种动作，
  是否自动安装取决于推送里的 `fw_update_type` 等字段（取值语义未逐一确认）[推断]。
- 自动升级路径会不断重试拉取最新列表（`auto upgrade: dl fw failed time:%d`），
  但安装前仍要过上面四道本地校验——**云端下发 ≠ 一定能装进去**。

### ⚠️ 对「点了安装会怎样」的一处更正

早期记录（`docs/15` §4.3）写「点击在线升级会把设备换回 scv1 1.0.12」。深挖后需修正为**未验证**：
scv1 包 prodId `0x30101151` 与当前 rootfs 自报 `0x30101141` 不一致，若 prodId 比对取 rootfs 的
`oem.xml`，会在第 2 道被拒；若取 `factory_info` 的 HwID/FwID 体系比对（云通道与 HwID 都是 scv1），
则可能通过并装回 1.0.12。两条都有依据、都没有实测——结论不变：**不要点**，
真要验证只能在可回滚的实验机上做，且本文不提供点测步骤。

## 7. 电信 e-Link 通道（与 TP 云无关，别混）

| 组件 | 证据 | 作用 |
|---|---|---|
| `ctcapd` | `ctcapdUpgrade`、`upgradeFwFromUrl Failed!`、`soho_json_api_do_custom_system_fw_upgrade_with_url` [字符串] | 电信管理面可直接下发升级 URL，设备对 URL 执行升级（同样走本地校验入口的概率高，未逐指令确认 [推断]） |
| `elinkclt` | 内置 `apbss2.189cube.com` [字符串] | e-Link 客户端（旧 overlay 的 `noelink` 就是停它） |
| `apmaintain` | `apmaintain-data-reported.189cube.com:7890`、`101.89.205.213:17915`（MQTT）[配置] | AP 质量/设备信息上报（DMP），默认 `enblsend=0` 不上报 [配置] |
| `dms` 内 | `apbss1.189cube.com:8085/8088` [字符串] | dms 里也存了 e-Link BSS 地址 |

要点：电信平台的升级推送**不经过 TP 云的身份通道**，走的是运营商维护面（魔方/小翼管家侧）。
我们刷机时隔离了旧 overlay 里的 `noelink` 等脚本，但原厂 `elinkclt/ctcapd` 本体随 1.0.18 rootfs
正常运行（`docs/15` §4.4）——即电信维护面仍然通，TP 云通道则是「身份是 scv1、系统跑 v1」的错配状态。

## 8. 为什么我们的机器必然收到 scv1 包（机制闭环）

```text
rootfs oem.xml = WTA301v1（刷机后）          ← 文本层，已变
factory_info / 云绑定 = scv1 的 fwId/hwId/deviceToken  ← 身份层，没变
        │
        └─► 请求 query 带身份参数 ─► 服务器按 token/hwId/fwId 落在 scv1 通道
                └─► 返回该通道最新构建 = 1.0.12 Build 231228（2024-01-17）
                        └─► 填入 upgrade_info ─► Web 显示「新版本 1.0.12」
```

`fwVer` 参数上报的是当前固件版本，服务器并非按「版本号大小」选包，而是按通道给最新构建 [推断，
与 `docs/15` §4.3 的构建时间解释一致]。这也解释了为何本地 `oem.xml` 换成 v1 后
（它甚至不参与云请求，请求里没有 prodId 字段 [字符串]）通道纹丝不动。

## 9. 处理方式与可观测点（复述结论，细则见 docs/15 §4.7）

- **无视提示、不点安装**：默认推荐；推送本身无害。
- **屏蔽 TP 云**（hosts sinkhole / 防火墙拦截 `n-deventry*`、`n-devs-sgw*`、`n-device-api`，
  或拦截 60443/50443）：同时停掉推送与 App 云管理；`SEF` 长连接断开后设备转短连接重试 [推断]。
- **改身份换通道**：不做。`fwId/hwId` 来自 `factory_info`、token 由云端签发，
  改动可能导致激活/绑定失效，见 `docs/15` §4.7 第 3 档。
- **可观测**：只读查看 `/tmp/etc/config/cloud_config.json` 的
  `cloud_reply/upgrade_info` 与 `cloud_status/router_request/check_fw_ver` 的 `action_status/err_code`，
  即可知道云端当前下发了什么、检查动作成没成（不含任何 token 输出）。

## 10. 在 PC 上按分支收集最新包：脚本与边界（`tools/fetch_branch_updates.py`）

本仓库新增 `tools/fetch_branch_updates.py`（2026-12-30 本机实测通过），走两条合法路径：

1. **`collect`（默认路径）**：从各分支真实设备导出的 `cloud_config.json`（含
   `cloud_reply.upgrade_info`）中提取 `download_url`，下载到归档目录并拆包核对
   （device/prodId/BUILD_DATE/DTB 组，md5 去重，输出 `report.json`）。
2. **`query`（可选）**：用自己某台设备的 `bind_token`（运行态
   `/tmp/etc/config/cloud_status.json` 的 `cloud_status.cloud_client.bind_token.token`，
   64 字符带过期时间，只能自备、内存内使用、日志脱敏）在 PC 上请求 SRV 的
   `device/v1/<action>`；默认 dry-run 只打印脱敏 URL。

实测记录（本机）：用 scv1 的下发 URL 跑 `collect`，下载 17,302,016 B，
md5 `8427feedd77c3b481c0a46fc8d1cbbab` 与仓库官方包一致，拆包读出
`WTA301scv1` / prodId `0x30101151` / BUILD `231228` / A 组 DTB。

**边界（脚本能力上限）**：云端按 token 的登记通道下发，所以
“每个分支的最新包”仍需要该分支的一台真实绑定设备产生下发记录（或授权使用其 token）。
没有 v1/B 组设备的 token，就问不到 v1/B 组的最新——这是服务端鉴权决定的，
脚本不能也不应绕过它（不枚举 CDN、不猜 token、不伪造身份参数）。
已有公开/用户提供的各分支包仍是现阶段最可靠的来源（见 `docs/16`）。

### 10.1 2026-12-30 其他分支实跑记录

脚本新增 `local` 模式（对本地已有 `.bin` 直接拆包盘点，无需云端记录），
本机对仓库内 4 个分支包 + 用户提供的 WMA301 两包全量实跑，结果：

| 分支包 | device / prodId | BUILD | DTB 组 | md5（前 8 位） |
|---|---|---|---|---|
| `WTA301_telecom_v1.1_1.0.18.bin` | `WTA301v1` / `0x30101141` | 230608 | A | `089f6d2a` |
| `wta301e3tyv1_1.0.10.bin` | `WTA301v1` / `0x30101041` | 240415 | B | `8fd62b68` |
| `wta301e3tymesh3v1_2.0.2.bin` | `WTA301v1` / `0x30101041` | 241204 | B | `412eed6d` |
| `wta301shv1_2.1.2_xiaoyi.bin` | `WTA301v1` / `0x30101071` | 241204 | B | `01b2ce9e` |
| WMA301 fj 1.0.8 | `wma301v1` / `0x30101061` | 230407 | B | `b1fc1d4d` |
| WMA301 sha 1.0.12 | `wma301v1` / `0x30101061` | 240119 | B | `e0fc72ff` |

云端直连探测（只读 GET/HEAD，不带任何 token）实测：

- 江苏电信线索文件名
  `wta301e3tymesh3v1_0518_cn_1_0_18_up_boot(230608)_2023-06-08_18.37.00.bin`
  在 CDN 上 `HEAD` 返回 **404 NoSuchKey**（腾讯 COS）——对象 key 还缺尾部的时间戳段，
  不能靠这个半截文件名取包，也无法枚举（见 `docs/16` §1）；
- `n-device-api…/validate` 无参数返回 `{"error_code":-20104,"msg":"Parameter doesn't exist"}`
  （用 rootfs 内置的 `tp-link-root-CA.pem` 作 CA 校验时同样如此）；
- SRV `device/v1/check_fw_ver` 与 SEF 60443 端口对纯 HTTPS GET 一律**空回复断开**
  （curl 52 Empty reply）——服务端在 TLS 之后等的是 CloudClient 私有协议帧，
  不是普通 HTTP 请求。**这意味着 §10 的 `query` 模式在 PC 上以普通 HTTPS GET
  大概率也拿不到下发结果**（URL 模板能拼出来不等于协议能通）；真正可行的取数路径
  仍是 `collect`：在真实设备上让它自己完成检查，再导出 `cloud_config.json`。

## 11. 能否把本机身份改成别的 OEM 分支（“真正改变分支”）？

结论：**不能安全地真改；能改的只是本地文本（已经是 v1 文本了），那是假分支。**

- 云通道的决定项是服务端登记：`deviceToken` 绑定着 SN 的登记型号，
  `fwId/hwId` 又来自产线 `factory_info`。本地改 `oem.xml`/`build_info.conf`
  不改变这三项，云仍按下发通道应答（第 3 节）——我们已经用实机证明了这一点。
- 真改需要同时处理三层，缺一不可且都不可逆/高风险：
  1. `factory_info`（mtd1）里的 HwID/fwId/PN/证书结构（头部 magic 有校验，
     格式未完全逆向；写错可能激活失败、进 failsafe）；
  2. 云端 token 注销并按新分支重新注册——服务器按 SN 登记，本地无法单方面改登记；
  3. 电信 e-Link 面（按 MAC/地区授权）同步变更。
- 借用另一台 v1 设备的身份（克隆 SN/token）属冒用他人设备凭据、且双机同身份会互相干扰，明确不做。
- 因此本仓库的明确立场：**保持 scv1 身份、跑 v1 系统、不点在线升级**；
  需要别的分支固件时，用第 10 节脚本按分支真实下发记录收集、或使用公开渠道来源。

## 12. 仍未确认的细节

1. SEF(60443) 私有协议的消息帧格式与消息类型全表（仅见 `CONFIG_UPLOAD` 等零星字符串）。
2. `fw_update_type` 各取值的确切语义，以及自动升级在什么条件下会直接安装（本次四台均未触发安装，
   一直停在 1.0.18 [实测]）。
3. §6 修正里 prodId 比对的数据源（rootfs `oem.xml` 还是 factory）——需指令级反汇编 `checkFwUpgradeInfo` 才能定论。
4. `deviceToken` 的签发/续期/失效策略，以及与 `site_id/config_id`（`cloud_config` 模型字段）的关系。
5. SMB 云（`-smb` 域名）在本型号上是否实际启用，还是仅固件预留。
