# 16 WTA301 OEM 分支与固件公开来源索引（2026-12-30）

> 目标：梳理 WTA301 各 OEM/定制分支的已知版本、已入仓文件与公开来源；
> 明确哪些能从 TP-Link 固件 CDN（`download.tplinkcloud.com.cn/firmware/`）直接取得。

## 1. `download.tplinkcloud.com.cn/firmware/` 能怎么找

- 该地址是腾讯 COS 对象存储 + CDN，**没有目录列表**：
  - `GET /firmware`、`GET /firmware/`、`GET /firmware/?prefix=...`、`GET /robots.txt` 均返回
    `404 Not Found`（`x-cos-error-code: NoSuchKey`）；
  - 只有**完整的对象 key（含精确文件名、时间戳和数字后缀）**才能下载，不能靠枚举目录取文件。
- 目前唯一可从该 CDN 直接下载的 WTA301 固件来自设备自身的云升级缓存：
  - 在已刷 1.0.18 的设备执行在线更新检查后，`/tmp/etc/config/cloud_config.json` 的
    `cloud_reply.upgrade_info.download_url` 给出：
    `http://download.tplinkcloud.com.cn/firmware/wta301scv1_0518_cn_1_0_12_up_boot231228_2023-12-28_13.06.53_1705479675112.bin`
  - `HEAD` 返回 200，`Last-Modified: Wed, 17 Jan 2024 08:21:15 GMT`，`ETag` 即 md5
    `8427feedd77c3b481c0a46fc8d1cbbab`，大小 17,302,016 B。
  - 已入仓为 `firmware/WTA301_scv1_1.0.12_official.bin`，详见 `docs/11-ota-cloud-endpoints.md` §4。
- 其他 OEM 分支要拿到 CDN 直链，需要：① 一台处于该分支/云通道的设备执行同样的在线更新检查，
  读取它自己的 `cloud_config.json`；或 ② 从公开渠道拿到完整的 CDN 对象 URL。
  不同分支不能仅凭型号猜出带时间戳和随机数字后缀的文件名，本次没有做枚举/爆破。

### 1.1 构造/修改本地 `cloud_config.json` 为什么不能抓新链接

- `cloud_config.json` 是 dms CloudClient 的**本地缓存/配置模型**：`cloud_reply.upgrade_info` 由设备与
  TP-Link 私有云（`n-deventry.tplinkcloud.com.cn:60443` / `n-devs-sgw.tplinkcloud.com.cn:50443`，设备
  token/ID 认证）同步后写入，Web 再通过 `/cloud_config/cloud_reply/upgrade_info` 读取显示。
- 修改本地 JSON 只能改变 Web 显示的版本/URL（甚至在点击下载时让设备去下你写入的 URL），**不会让
  TP-Link 云按其他 OEM 分支返回真实升级包**；它既不是请求参数，也没有其他分支的 fwId/hwId 信息。
- 现实风险：写入未知 URL 后误点在线升级可能触发不可控固件下载/安装；本仓库不采用这种方式。
- 想拿其他分支的 CDN 直链，可靠做法是用一台**该分支的真实设备**执行一次在线更新检查，再读取其
  `/tmp/etc/config/cloud_config.json` 的 `upgrade_info.download_url`；或等待公开渠道出现完整 CDN URL。

## 2. 分支与已知固件

| 分支 / 标签（公开信息） | `oem.xml` device / prodId | 已知版本 | 本地是否已有 | 备注 |
|---|---|---|---|---|
| scv1 电信定制（`WTA301scv1`） | `WTA301scv1` / `0x30101151` | 1.0.12（231228，2024-01-17） | ✅ `WTA301_scv1_1.0.12_official.bin` | 本次 OTA 缓存直链取得；与仓库基线 kernel/rootfs 一致；四台 scv1 当前实机运行 1.0.18 |
| `WTA301v1` / custom_model `wta301e3tyv1` | `WTA301v1` / `0x30101141` | 1.0.18（230608） | ✅ `WTA301_telecom_v1.1_1.0.18.bin` | A 组 DTB，与 scv1 1.0.12 相同；四台已实机刷入 1.0.18 |
| 同上（另一版本线） | `WTA301v1` / `0x30101041` | 1.0.10（240415） | ✅ `wta301e3tyv1_1.0.10.bin` | B 组 DTB；论坛帖 `thread-8403237` |
| `WTA301v1` / custom_model `wta301e3tyv1` | `WTA301v1` / `0x30101041` | 2.0.2（241204） | ✅ `wta301e3tymesh3v1_2.0.2.bin` | B 组 DTB；论坛帖 `thread-8410475`（电信 2.0.2，支持双 WAN/链路聚合/游戏口） |
| `wta301shv1` 小翼管家定制 | `WTA301v1` / `0x30101071` | 2.1.2（241204） | ✅ `wta301shv1_2.1.2_xiaoyi.bin` | B 组 DTB；论坛帖 `thread-8450038`；支持双 WAN/聚合/游戏口/IPTV |
| 江苏电信推送分支（文件名 `wta301e3tymesh3v1_...`） | 未入仓，未验证 | 1.0.18（230608） | ❌ | 论坛帖 `thread-8300889` 仅给出文件名 `wta301e3tymesh3v1_0518_cn_1_0_18_up_boot(230608)_2023-06-08_18.37.00.bin`，无公开直链；是否与本仓 1.0.18 相同未验证 |
| 客服提供的 `wta301e3tymesh3v1_cn_up.bin` | 未入仓，未验证 | 未知（宣传为支持易展 2.0） | ❌ | 论坛帖 `thread-8465494` 给出百度网盘分享（提取码 `84hf`），需要网盘账号/验证码，本次未下载 |
| 小翼管家/wifi6+ 的 1.0.32 等版本 | 未入仓，未验证 | 1.0.32 等 | ❌ | 仅论坛讨论提及不同批次固件不通用、部分用户在线只到 1.0.32；未找到公开直链 |
| WMA301（移动定制，`wma301v1`） | `wma301v1` / `0x30101061`（modelVer 1.1，`tplogin.cn` + `cmcc.wifi`） | 1.0.8（230407，fj）/ 1.0.12（240119，sha） | 📄 已核对未入仓 | 2026-12-30 用户提供两包：DTB 为 B 组（与 1.0.10/2.0.2/2.1.2 相同），与 WTA301 电信魔方 v1.1（A 组板）不一致，不可互刷；详见 `docs/02` §4 注记。另有论坛提及 1.0.4 / 2.1.4 等版本 |

## 3. 公开来源链接（论坛/网盘）

以下为 2026-12-30 检索到的公开帖子，链接可能随时间失效；网盘文件需要登录/客户端或提取码，
本次没有绕过任何验证，也没有从网盘下载新文件：

- 恩山《电信定制版WTA301最新固件分享》（2.0.2 电信，241204）：
  `https://www.right.com.cn/forum/thread-8410475-1-1.html`
- 恩山《WTA301 v1.1版本 电信版 最新固件 wta301e3tyv1_cn_1_0_10》（1.0.10，240415）：
  `https://www.right.com.cn/forum/thread-8403237-1-1.html`
- 恩山《wta301 v1.1 小翼管家定制版固件分享》（2.1.2，241204）：
  `https://www.right.com.cn/forum/thread-8450038-1-1.html`
- 恩山《WTA301易展升级之后支持易展2.0》（`wta301e3tymesh3v1_cn_up.bin`）：
  `https://www.right.com.cn/forum/thread-8465494-1-1.html`
- 恩山《电信WTA301固件1.0.18有双WAN》（江苏电信 1.0.18 文件名线索）：
  `https://www.right.com.cn/forum/thread-8300889-1-1.html`
- 恩山《求WMA301 最新固件(移动定制的)》（WMA301 分支线索）：
  `https://www.right.com.cn/forum/thread-8301908-1-1.html`
- 逸趣网 `cmd8.com/post/1625.html`（WTA301 电信 1.1 1.0.18 升级包介绍，需解压密码）。

## 4. 结论

- 已入仓的 5 个官方整包覆盖了 `WTA301scv1`（1.0.12）、`WTA301v1` / `wta301e3tyv1`
  （1.0.18、1.0.10、2.0.2）和 `wta301shv1`（2.1.2 小翼管家）；四台实机均为 scv1 分支。
- 仍需继续寻找的公开线索：`wta301e3tymesh3v1_..._1_0_18...bin`、`wta301e3tymesh3v1_cn_up.bin`、
  1.0.32/1.0.6/1.0.8 等旧版/地区批次；最可靠的获取方式是找到对应分支设备做一次在线更新检查并记录
  `cloud_config.json` 的 `download_url`，或向 TP-Link 客服提供对应机身标签索取。
- `download.tplinkcloud.com.cn/firmware/` 本身不能列目录；已知的 1.0.12 scv1 URL 已存档。
