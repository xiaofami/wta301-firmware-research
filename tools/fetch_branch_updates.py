#!/usr/bin/env python3
"""
fetch_branch_updates.py — 按 OEM 分支收集"云端下发的最新官方固件"的归档脚本。

背景（见 docs/18）：
  TP-Link 云按设备身份（deviceToken / fwId / hwId）下发该通道最新构建的
  download_url，URL 不在固件里、也不能枚举。本脚本只走两条合法路径：
  1) collect：从各分支真实设备导出的 cloud_config.json（或含 upgrade_info 的
     JSON / URL 文本）中提取 download_url，下载并拆包核对
     （OEM device/prodId、BUILD_DATE、DTB md5），按 md5 去重后出报告。
  2) query（可选）：用你自己某台设备的 bind_token（运行态
     /tmp/etc/config/cloud_status.json 的 cloud_status.cloud_client.bind_token.token，
     仅从你提供的本地快照文件或环境变量读取、永不打印/落盘）在 PC 上请求
     SRV 的 device/v1 接口，解析响应里的 download_url。
     注意（2026-12-30 实测）：未授权的纯 HTTPS GET 到 SEF/SRV 会被空回复断开，
     服务端等的是 CloudClient 私有协议帧；query 模式只完成拼 URL/脱敏打印，
     真正取数以 collect（设备端自检后导出 cloud_config.json）为准。
  3) local：对本地已有官方 .bin 直接拆包盘点（device/prodId/BUILD/DTB 组）。

边界（重要）：
  * 每个分支要拿到云端下发，必须有该分支一台已绑定云的真实设备
    （或它的 token）。本脚本不能凭空获取其他分支的 token/URL，
    不做枚举、不做猜测、不绕过鉴权。
  * token 只在内存中用于本次请求；报告与日志一律脱敏；请勿把含 token 的
    快照文件提交进 git。
  * collect 下载下来的官方包请人工核对后再决定是否入仓（本仓库约定：
    入仓包需同时更新 firmware/MD5SUMS.txt 与 SHA256SUMS.txt）。

用法示例：
  # 1) 无下载、只解析（先看清云端给的是什么）
  python3 tools/fetch_branch_updates.py collect --no-download \
      --branch scv1 /path/to/cloud_config.json

  # 2) 下载并归档到 ./branch-updates/<branch>/，生成 report.json
  python3 tools/fetch_branch_updates.py collect \
      --branch scv1 --out ./branch-updates /path/to/cloud_config.json

  # 3) （可选）在 PC 上用自己设备的 token 查 SRV；先 --dry-run 看脱敏 URL
  python3 tools/fetch_branch_updates.py query \
      --status-json ./cloud_status.json --action check_fw_ver \
      --device-id ... --fw-id ... --hw-id ... --fw-ver ...
  python3 tools/fetch_branch_updates.py query ... --execute --save ./resp.json
"""

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import urllib.parse
import urllib.request

USER_AGENT = "WTA301-branch-updater/1.0 (+local research)"
DTB_GROUPS = {
    "41c65dea7125798c3ad273f2d1136e41": ("A", "MP03.1"),
    "3dfa08fa59137b3b2ffd00561895dbf1": ("A", "MP02.1"),
    "7b5f60d9818c248995c55ac33bf44f85": ("B", "MP03.1"),
    "a82f281822e4ddd9f808e967e9bb0e04": ("B", "MP02.1"),
    "2b963921f0630a2363a4b12d054e4a81": ("-", "MP03.3 (all)"),
}


def sha256_and_md5(path):
    h256 = hashlib.sha256()
    hmd5 = hashlib.md5()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h256.update(chunk)
            hmd5.update(chunk)
    return h256.hexdigest(), hmd5.hexdigest()


def find_upgrade_infos(obj, out=None):
    """递归找出任何含 download_url / fwUrl / url 的 dict（upgrade_info 候选）。"""
    if out is None:
        out = []
    if isinstance(obj, dict):
        url = obj.get("download_url") or obj.get("fwUrl") or obj.get("fw_url")
        if url:
            out.append(
                {
                    "version": obj.get("version") or obj.get("fwVer") or "",
                    "release_date": obj.get("release_date") or "",
                    "download_url": url,
                }
            )
        for v in obj.values():
            find_upgrade_infos(v, out)
    elif isinstance(obj, list):
        for v in obj:
            find_upgrade_infos(v, out)
    return out


def load_candidates(path):
    """从一个文件里读出 upgrade_info 候选（JSON 或纯 URL 文本）。"""
    text = open(path, encoding="utf-8", errors="replace").read()
    stripped = text.strip()
    if stripped.startswith("http://") or stripped.startswith("https://"):
        return [{"version": "", "release_date": "", "download_url": stripped.split()[0]}]
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        # 退化处理：正文里找 URL
        urls = re.findall(r"https?://[^\s\"']+", text)
        return [{"version": "", "release_date": "", "download_url": u} for u in urls]
    return find_upgrade_infos(data)


def download(url, dest, timeout=60):
    if os.path.exists(dest) and os.path.getsize(dest) > 0:
        return "exists"
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as r, open(dest, "wb") as f:
        while True:
            chunk = r.read(1 << 20)
            if not chunk:
                break
            f.write(chunk)
    return "downloaded"


def inspect_package(path, repo_root):
    """调用 firmware_inspect.py 拆包，尽力再读 oem.xml/build_info。只读不改仓库。"""
    info = {"inspect": "", "device": "", "prodId": "", "build_date": "", "dtb": []}
    script = os.path.join(repo_root, "tools", "firmware_inspect.py")
    if not os.path.exists(script):
        return info
    p = subprocess.run(
        [sys.executable, script, path], capture_output=True, text=True, timeout=120
    )
    info["inspect"] = p.stdout.strip()
    for line in p.stdout.splitlines():
        m = re.search(r"fdt@(mp[\w.]+):\s*md5=([0-9a-f]{32})", line)
        if m:
            grp = DTB_GROUPS.get(m.group(2), ("?", "?"))
            info["dtb"].append(f"{m.group(1)}={m.group(2)[:12]}.. (group {grp[0]}/{grp[1]})")
    # 提取 oem.xml / build_info.conf（需要 unsquashfs；缺了就跳过，不算错误）
    try:
        with tempfile.TemporaryDirectory() as td:
            subprocess.run(
                [sys.executable, script, path, "--extract", td],
                capture_output=True, text=True, timeout=120,
            )
            rootfs = os.path.join(td, "rootfs.squashfs")
            outdir = os.path.join(td, "rootfs")
            subprocess.run(
                ["unsquashfs", "-quiet", "-d", outdir, rootfs,
                 "conf/oem.xml", "etc/build_info.conf"],
                capture_output=True, text=True, timeout=120,
            )
            oem_path = os.path.join(outdir, "conf", "oem.xml")
            if os.path.exists(oem_path):
                oem = open(oem_path, encoding="utf-8", errors="replace").read()
                m = re.search(r'<device name="([^"]+)"', oem)
                info["device"] = m.group(1) if m else ""
                m = re.search(r"<element name=\"prodId\">([^<]+)</element>", oem)
                info["prodId"] = m.group(1).strip() if m else ""
            bi_path = os.path.join(outdir, "etc", "build_info.conf")
            if os.path.exists(bi_path):
                bi = open(bi_path, encoding="utf-8", errors="replace").read()
                m = re.search(r"BUILD_DATE\s*=\s*(\d+)", bi)
                info["build_date"] = m.group(1) if m else ""
    except Exception as e:  # 拆包辅助失败不影响主流程
        info["inspect_error"] = str(e)
    return info


def cmd_collect(args):
    repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    report = []
    seen_md5 = set()
    inputs = []
    for p in args.inputs:
        if os.path.isdir(p):
            for root, _dirs, files in os.walk(p):
                for fn in sorted(files):
                    if "cloud" in fn.lower() and fn.lower().endswith(".json"):
                        inputs.append(os.path.join(root, fn))
        else:
            inputs.append(p)
    if not inputs:
        print("没有找到输入文件（cloud_config.json / JSON / URL 文本）。", file=sys.stderr)
        return 2
    for path in inputs:
        branch = args.branch or os.path.basename(os.path.dirname(os.path.abspath(path)))
        try:
            cands = load_candidates(path)
        except Exception as e:
            print(f"[!] 解析失败 {path}: {e}", file=sys.stderr)
            continue
        if not cands:
            print(f"[-] {path}: 未找到 upgrade_info/download_url，跳过")
            continue
        for cand in cands:
            url = cand["download_url"]
            entry = {
                "branch": branch,
                "version": cand["version"],
                "release_date": cand["release_date"],
                "download_url": url,
                "source": path,
            }
            print(f"[+] branch={branch} version={cand['version']!r} url=...{url[-40:]}")
            if args.no_download:
                entry["status"] = "parsed-only (未下载)"
                report.append(entry)
                continue
            os.makedirs(os.path.join(args.out, branch), exist_ok=True)
            fname = re.sub(r"[^A-Za-z0-9._-]+", "_", os.path.basename(urllib.parse.urlparse(url).path)) or "firmware.bin"
            dest = os.path.join(args.out, branch, fname)
            try:
                how = download(url, dest)
            except Exception as e:
                entry["status"] = f"下载失败: {e}"
                print(f"    [!] 下载失败: {e}", file=sys.stderr)
                report.append(entry)
                continue
            sha, md5 = sha256_and_md5(dest)
            entry.update({
                "file": dest, "how": how, "size": os.path.getsize(dest),
                "md5": md5, "sha256": sha,
                "duplicate_of_existing_branch_package": md5 in seen_md5,
            })
            seen_md5.add(md5)
            if not args.no_inspect:
                entry["inspect_info"] = inspect_package(dest, repo_root)
                ii = entry["inspect_info"]
                print(f"    size={entry['size']} md5={md5} device={ii.get('device')} "
                      f"prodId={ii.get('prodId')} build={ii.get('build_date')}")
                for d in ii.get("dtb", []):
                    print(f"    dtb {d}")
            report.append(entry)
    if args.out:
        os.makedirs(args.out, exist_ok=True)
        rpath = os.path.join(args.out, "report.json")
        with open(rpath, "w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=2)
        print(f"报告已写入 {rpath}")
    else:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


def _find_bind_token(obj):
    if isinstance(obj, dict):
        if "bind_token" in obj and isinstance(obj["bind_token"], dict):
            t = obj["bind_token"].get("token")
            if t:
                return t
        for v in obj.values():
            r = _find_bind_token(v)
            if r:
                return r
    elif isinstance(obj, list):
        for v in obj:
            r = _find_bind_token(v)
            if r:
                return r
    return None


def cmd_local(args):
    """对本地已有的官方 .bin 直接拆包盘点（不需要云端下发记录）。"""
    repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    report = []
    for path in args.inputs:
        if not os.path.exists(path):
            print(f"[!] 不存在: {path}", file=sys.stderr)
            continue
        sha, md5 = sha256_and_md5(path)
        entry = {
            "file": path, "size": os.path.getsize(path),
            "md5": md5, "sha256": sha, "branch": args.branch or "",
        }
        info = inspect_package(path, repo_root)
        entry["inspect_info"] = info
        print(f"[+] {os.path.basename(path)}")
        print(f"    size={entry['size']} md5={md5}")
        print(f"    device={info.get('device')} prodId={info.get('prodId')} build={info.get('build_date')}")
        for d in info.get("dtb", []):
            print(f"    dtb {d}")
        report.append(entry)
    if args.out:
        os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
        with open(args.out, "w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=2)
        print(f"报告已写入 {args.out}")
    return 0


def cmd_query(args):
    token = None
    if args.token_env:
        token = os.environ.get(args.token_env, "")
    elif args.status_json:
        data = json.load(open(args.status_json, encoding="utf-8"))
        token = _find_bind_token(data) or ""
    if not token:
        print("未拿到 token：请用 --status-json（自己设备的 cloud_status.json 快照）"
              "或 --token-env <环境变量名>。token 只在内存中使用，不会打印。", file=sys.stderr)
        return 2
    params = [("deviceToken", token)]
    for k, v in [
        ("deviceId", args.device_id), ("fwId", args.fw_id), ("fwVer", args.fw_ver),
        ("hwId", args.hw_id), ("deviceHwVer", args.device_hw_ver),
        ("deviceMac", args.device_mac), ("deviceModel", args.device_model),
        ("tcspVer", "1.2"), ("deviceName", args.device_name), ("alias", args.alias),
    ]:
        if v:
            params.append((k, v))
    qs = urllib.parse.urlencode(params)
    url = f"https://{args.host}:{args.port}/device/v1/{urllib.parse.quote(args.action)}?{qs}"
    redacted = url.replace(token, "***TOKEN***")
    print(f"请求 URL（脱敏）: {redacted}")
    if not args.execute:
        print("未执行（dry-run）。确认无误后加 --execute --save resp.json 真正请求。")
        return 0
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    ctx = None
    if args.insecure:
        import ssl
        ctx = ssl._create_unverified_context()
        print("[!] 已按 --insecure 跳过 TLS 校验，仅调试用。")
    with urllib.request.urlopen(req, timeout=30, context=ctx) as r:
        body = r.read().decode("utf-8", errors="replace")
    if args.save:
        with open(args.save, "w", encoding="utf-8") as f:
            f.write(body)
        print(f"响应已保存到 {args.save}（请勿提交含 token 的文件到仓库）")
    try:
        data = json.loads(body)
        found = find_upgrade_infos(data)
        if found:
            for c in found:
                print(f"云端下发: version={c['version']!r} release_date={c['release_date']!r} url=...{c['download_url'][-40:]}")
        else:
            print("响应中未找到 download_url 字段（原文已存 --save 文件）。")
    except json.JSONDecodeError:
        print("响应不是 JSON，原文见 --save 文件。")
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    c = sub.add_parser("collect", help="从 cloud_config 提取 download_url 并下载归档")
    c.add_argument("inputs", nargs="+", help="cloud_config.json / JSON / URL 文本文件或目录")
    c.add_argument("--branch", default="", help="分支标签（scv1/v1/...）；不填用父目录名")
    c.add_argument("--out", default="./branch-updates", help="归档目录（默认 ./branch-updates）")
    c.add_argument("--no-download", action="store_true", help="只解析不下载")
    c.add_argument("--no-inspect", action="store_true", help="不调用 firmware_inspect 拆包核对")
    c.set_defaults(fn=cmd_collect)

    loc = sub.add_parser("local", help="对本地已有官方 .bin 直接拆包盘点（无需云端记录）")
    loc.add_argument("inputs", nargs="+", help="官方 .bin 文件")
    loc.add_argument("--branch", default="", help="分支标签（可选，仅记录用）")
    loc.add_argument("--out", default="", help="report JSON 输出路径（可选）")
    loc.set_defaults(fn=cmd_local)

    q = sub.add_parser("query", help="（可选）用自己设备的 token 请求 SRV device/v1 接口")
    q.add_argument("--status-json", default="", help="本机导出的 cloud_status.json 快照路径（含 bind_token）")
    q.add_argument("--token-env", default="", help="从该环境变量读 token（请勿写进命令行参数本身）")
    q.add_argument("--action", default="check_fw_ver", help="device/v1 下的动作名（默认按 check_fw_ver 猜测，可改）")
    q.add_argument("--host", default="n-devs-sgw.tplinkcloud.com.cn")
    q.add_argument("--port", type=int, default=50443)
    q.add_argument("--device-id", default="")
    q.add_argument("--fw-id", default="")
    q.add_argument("--hw-id", default="")
    q.add_argument("--fw-ver", default="")
    q.add_argument("--device-mac", default="")
    q.add_argument("--device-model", default="WTA301")
    q.add_argument("--device-hw-ver", default="1.1")
    q.add_argument("--device-name", default="")
    q.add_argument("--alias", default="")
    q.add_argument("--execute", action="store_true", help="真正发出请求（默认只打印脱敏 URL）")
    q.add_argument("--save", default="", help="响应保存路径（--execute 时建议给出）")
    q.add_argument("--insecure", action="store_true", help="跳过 TLS 校验（仅调试）")
    q.set_defaults(fn=cmd_query)

    args = ap.parse_args()
    return args.fn(args)


if __name__ == "__main__":
    raise SystemExit(main())
