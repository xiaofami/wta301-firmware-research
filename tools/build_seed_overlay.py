#!/usr/bin/env python3
"""Build a clean seed overlay tarball for the WTA301 trial202 flow.

Input is the node's own overlay backup (e.g. overlay_backup_<node>.tar.gz made by
tools/prepare_overlay_1018.sh --apply, or a tar of /tmp/overlay/root).  Output is
a tarball containing only the seed files needed under /tmp/overlay/root, with:

  * the old quarantine directory (top-level wta301-1012-backup/) excluded, so
    reading the backup cannot stumble over dead UBIFS nodes;
  * macOS AppleDouble (._*) / .DS_Store junk excluded;
  * /etc/wta301-trial/config rewritten for the target boot slot;
  * /etc/wta301-trial/confirmed written (prevents the 900 s watchdog rolling
    back while the operator validates the new slot);
  * optional replacement of /etc/wta301-trial/bootflag_old.bin (use the
    bootflag_0X.bin of the slot you want to roll back TO).

All other seed files (passwd, shadow, dropbear, init scripts, model helpers,
firmware symlinks) are copied byte-for-byte with mode/symlink preserved, owner
root:root, mtime 0.  GNU tar format is used so BusyBox tar extracts it without
pax 'x' warnings.

Example (high-slot node: old=01 -> new=02, rollback flag file = bootflag_01):
  python3 tools/build_seed_overlay.py \
      --src backup/overlay_backup_r2.tar.gz \
      --out seed-r2-overlay.tar.gz \
      --old-flag 01 --new-flag 02 --backup-ts 20261230-175601 \
      --bootflag-old official-mod/tools/bootflag_01.bin

Example (r1 style low-slot node: old=02 -> new=01):
  ... --old-flag 02 --new-flag 01 --bootflag-old official-mod/tools/bootflag_02.bin
"""
import argparse
import gzip
import hashlib
import io
import sys
import tarfile
from pathlib import Path

REQUIRED = [
    "etc/passwd", "etc/shadow", "etc/dropbear/dropbear_rsa_host_key",
    "usr/sbin/dropbear", "etc/init.d/dropbear", "etc/rc.d/S60dropbear",
    "etc/init.d/wta301-trial-rollback", "etc/rc.d/S99wta301-trial-rollback",
    "usr/local/sbin/wta301-confirm.sh", "usr/local/sbin/wta301-rollback-now.sh",
    "usr/local/sbin/wta301-restore-old.sh", "usr/local/sbin/wta301-trial-rollback.sh",
    "usr/local/sbin/mtd", "etc/wta301-trial/bootflag_old.bin",
    "etc/wta301-trial/config", "etc/wta301-trial/confirmed",
]


def norm(name):
    while name.startswith("./"):
        name = name[2:]
    return name.rstrip("/")


def junk(name):
    parts = name.split("/")
    if any(p.startswith("._") for p in parts):
        return True
    if any(p in (".DS_Store", "__MACOSX") for p in parts):
        return True
    return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", required=True, help="overlay backup tar(.gz) or plain tar")
    ap.add_argument("--out", required=True)
    ap.add_argument("--old-flag", choices=["01", "02"], required=True)
    ap.add_argument("--new-flag", choices=["01", "02"], required=True)
    ap.add_argument("--backup-ts", required=True)
    ap.add_argument("--timeout", type=int, default=900)
    ap.add_argument("--bootflag-old", help="optional bootflag_0X.bin to use as rollback flag file")
    ap.add_argument("--confirmed", default="repaired by build_seed_overlay.py")
    ap.add_argument("--exclude-top", default="wta301-1012-backup")
    args = ap.parse_args()

    if args.old_flag == args.new_flag:
        raise SystemExit("old-flag and new-flag must differ")
    bootflag = Path(args.bootflag_old).read_bytes() if args.bootflag_old else None
    if bootflag is not None and len(bootflag) != 131072:
        raise SystemExit("--bootflag-old must be a 131072-byte bootflag_0X.bin")

    cfg = (f"OLD_FLAG={args.old_flag}\nNEW_FLAG={args.new_flag}\n"
           f"TIMEOUT={args.timeout}\nBACKUP_TS={args.backup_ts}\n").encode()
    confirmed = (args.confirmed.strip() + "\n").encode()

    members = {}   # name -> (kind, mode, data_or_linkname)  kind: 'd' dir, 'f' file, 'l' symlink
    with tarfile.open(args.src, "r:*") as tf:
        for m in tf:
            name = norm(m.name)
            if not name or name == ".":
                continue
            top = name.split("/")[0]
            if top == args.exclude_top or junk(name):
                continue
            if m.isdir():
                members[name] = ("d", m.mode & 0o7777, None)
            elif m.issym():
                members[name] = ("l", 0o777, m.linkname)
            elif m.isfile():
                data = tf.extractfile(m).read()
                members[name] = ("f", m.mode & 0o7777, data)
            # device nodes / fifos / hardlinks are intentionally skipped

    def put_file(name, data, default_mode=0o644):
        cur = members.get(name)
        mode = cur[1] if cur and cur[0] == "f" else default_mode
        members[name] = ("f", mode, data)

    def ensure_dir(name):
        parts = name.split("/")
        for i in range(1, len(parts) + 1):
            d = "/".join(parts[:i])
            if d not in members:
                members[d] = ("d", 0o755, None)
            elif members[d][0] != "d":
                raise SystemExit(f"path conflict: {d} is not a directory")

    for d in ("etc", "etc/wta301-trial"):
        ensure_dir(d)
    put_file("etc/wta301-trial/config", cfg, 0o644)
    put_file("etc/wta301-trial/confirmed", confirmed, 0o644)
    if bootflag is not None:
        put_file("etc/wta301-trial/bootflag_old.bin", bootflag, 0o644)

    # rc.d entries are normally symlinks to ../init.d/*; everything else must be a regular file.
    links_ok = {"etc/rc.d/S60dropbear", "etc/rc.d/S99wta301-trial-rollback"}
    missing = []
    for p in REQUIRED:
        if p not in members:
            missing.append(p)
            continue
        kind = members[p][0]
        if kind == "f":
            continue
        if p in links_ok and kind == "l":
            continue
        missing.append(p)
    if missing:
        raise SystemExit("source tar is missing required seed files/links: " + ", ".join(missing))

    outp = Path(args.out)
    outp.parent.mkdir(parents=True, exist_ok=True)
    with open(outp, "wb") as raw:
        with gzip.GzipFile(fileobj=raw, mode="wb", mtime=0) as gz:
            with tarfile.open(fileobj=gz, mode="w:", format=tarfile.GNU_FORMAT) as out:
                for name in sorted(members, key=lambda n: (n.count("/"), n)):
                    kind, mode, val = members[name]
                    ti = tarfile.TarInfo(name)
                    ti.uid = ti.gid = 0
                    ti.uname = ti.gname = "root"
                    ti.mtime = 0
                    ti.mode = mode
                    if kind == "d":
                        ti.type = tarfile.DIRTYPE
                        out.addfile(ti)
                    elif kind == "l":
                        ti.type = tarfile.SYMTYPE
                        ti.linkname = val
                        out.addfile(ti)
                    else:
                        ti.type = tarfile.REGTYPE
                        ti.size = len(val)
                        out.addfile(ti, io.BytesIO(val))

    b = outp.read_bytes()
    print(f"wrote {outp} ({len(b)} bytes, {len(members)} entries)")
    print("config:\n" + cfg.decode().rstrip())
    print("md5   =" + hashlib.md5(b).hexdigest())
    print("sha256=" + hashlib.sha256(b).hexdigest())
    return 0


if __name__ == "__main__":
    sys.exit(main())
