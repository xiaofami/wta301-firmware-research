#!/bin/sh
# patch_rootfs202_radio_scheme.sh
# Reproducibly build the adapted-2.0.2 rootfs: fix the missing radioScheme
# default in lib/read_caldata_to_fs.sh so the A-board's qcn6122 calibration
# is extracted (2.0.2 kernel cmdline omits radioScheme=IPQ5018,qcn6122).
#
# Inputs : official 2.0.2 rootfs.squashfs (from WTA301 2.0.2 package)
# Outputs: patched rootfs.squashfs suitable for build_slot_202adapted.py
# Requires: unsquashfs / mksquashfs (use -Xbcj arm so xz output fits 12 MiB)
set -eu

IN=${1:?usage: $0 <official-2.0.2-rootfs.squashfs> <out-rootfs.squashfs>}
OUT=${2:?usage: $0 <official-2.0.2-rootfs.squashfs> <out-rootfs.squashfs>}
WORK=$(mktemp -d /tmp/wta301-rfs202-XXXXXX)
trap 'rm -rf "$WORK"' EXIT INT TERM

# unsquashfs as non-root cannot mknod dev/console and returns 1; tolerate that
rc=0
unsquashfs -quiet -d "$WORK/rootfs" "$IN" || rc=$?
[ -f "$WORK/rootfs/lib/read_caldata_to_fs.sh" ] || { echo "unsquashfs failed rc=$rc" >&2; exit 1; }
[ "$rc" -le 1 ] || exit "$rc"
python3 - "$WORK/rootfs/lib/read_caldata_to_fs.sh" <<'PY'
import sys
from pathlib import Path
p = Path(sys.argv[1])
s = p.read_text()
old = "    local radioScheme=$(cat /proc/cmdline | awk -F 'radioScheme=' '{print $2}')\n"
new = (old +
       "    # Adapted for WTA301scv1 A-board: 2.0.2 kernel cmdline lacks radioScheme; default to IPQ5018,qcn6122 so qcn6122 caldata (not qcn9000) is extracted.\n"
       "    [ -z \"$radioScheme\" ] && radioScheme=\"IPQ5018,qcn6122\"\n")
if old not in s:
    raise SystemExit("patch anchor not found in read_caldata_to_fs.sh")
p.write_text(s.replace(old, new, 1))
print("patched", p)
PY

mksquashfs "$WORK/rootfs" "$OUT" -comp xz -b 262144 -Xbcj arm -noappend -all-root -no-xattrs -no-progress

# Normalize: truncate mksquashfs block-padding zeros to GFP bytes_used, pad 0xFF to 12 MiB slot size
python3 - "$OUT" <<'PY'
import struct, sys
from pathlib import Path
p = Path(sys.argv[1])
b = p.read_bytes()
used = struct.unpack_from("<Q", b, 0x28)[0]
if used > 0xC00000:
    raise SystemExit(f"rootfs too large: {used} > 0xC00000")
p.write_bytes(b[:used] + b"\xff" * (0xC00000 - used))
print(f"normalized: bytes_used=0x{used:x}, file={p.stat().st_size} ({0xC00000 - used} B free)")
PY
echo "output: $OUT"
ls -l "$OUT"
