#!/usr/bin/env python3
"""Build a WTA301 single-slot image for a specific device from its real slot header.

Why this exists
---------------
The first-stage u-boot validates a slot using the slot header at the start of
the inactive slot (read through /dev/mtd13, whichever physical slot that is).
After switching slots once the inactive slot's u-boot changes, so a generic
image whose header came from another slot/firmware fails `+0x90` and the
bootloader falls back.  Always build with the target device's CURRENT
`/dev/mtd13` first 0x20000 bytes as the header template; only `+0xa0`
(md5 of kernel[4 MiB] || rootfs[12 MiB]) is recomputed.

Two input modes (mutually exclusive):
  A. --source SLOT.bin
       Reuse the payload (kernel + rootfs regions) of an existing 0x13C0000
       slot image byte-for-byte, e.g. the public 2.0.2 adapted template:
         --source firmware/wta301-2.0.2-adapted/op_single_high_2.0.2adapted.bin
  B. --kernel-fit KERNEL.fit --rootfs ROOTFS.squashfs
       Assemble from raw parts, e.g. split from an official package
       (tools/firmware_inspect.py --extract) or a custom rootfs.  The FIT is
       padded with 0xFF to 4 MiB; the SquashFS is truncated to its bytes_used
       and padded with 0xFF to 12 MiB.

Usage
-----
  # device (read-only, no flash write):
  dd if=/dev/mtd13 bs=131072 count=1 of=/tmp/mtd13_header_template.bin
  # copy that 0x20000-byte file to the PC (WTA301 has no python3)

  python3 tools/rebuild_slot_image.py \
      --source firmware/wta301-2.0.2-adapted/op_single_high_2.0.2adapted.bin \
      --template mtd13_header_template.bin --slot high \
      --out by-node/<node>/op_single_high_2.0.2adapted.bin

`--slot` must match the geometry already present in the template:
  low  (image_1, flag=01 -> target low slot):  0x48=0x700000 ... 0x60=0xFC0000
  high (image_2, flag=02 -> target high slot): 0x48=0x4700000 ... 0x60=0x4FC0000
Result is verified with tools/verify_slot_image.py before success is reported.
Only the non-active slot /dev/mtd13 may be written afterwards.
"""
import argparse
import hashlib
import struct
import subprocess
import sys
from pathlib import Path

SIZE = 0x13C0000
HDR = 0x20000
K_OFF, K_LEN = 0x80000, 0x400000
R_OFF, R_LEN = 0x7C0000, 0xC00000
GEOM_OFFS = (0x48, 0x4C, 0x50, 0x54, 0x58, 0x5C, 0x60, 0x64)
EXPECTED_GEOM = {
    "low": (0x00700000, 0x00040000, 0x00800000, 0x00020000,
            0x00880000, 0x00400000, 0x00FC0000, 0x00C00000),
    "high": (0x04700000, 0x00040000, 0x04800000, 0x00020000,
             0x04880000, 0x00400000, 0x04FC0000, 0x00C00000),
}


def be32(b, o):
    return struct.unpack_from(">I", b, o)[0]


def fail(msg):
    print("FAIL:", msg)
    raise SystemExit(1)


def load_payload(args):
    if args.source:
        src = Path(args.source).read_bytes()
        if len(src) != SIZE:
            fail(f"source is {len(src)} bytes, need 0x{SIZE:x} (0x13C0000)")
        sgeom = tuple(be32(src, o) for o in GEOM_OFFS)
        if sgeom != EXPECTED_GEOM[args.slot]:
            fail(f"source geometry does not match slot {args.slot}; wrong source image?")
        return src[K_OFF:K_OFF + K_LEN], src[R_OFF:R_OFF + R_LEN]

    kraw = Path(args.kernel_fit).read_bytes()
    if kraw[:4] != b"\xd0\x0d\xfe\xed":
        fail(f"{args.kernel_fit} is not a FIT image (magic {kraw[:4].hex()})")
    if len(kraw) < 8:
        fail("kernel FIT too short")
    fit_total = struct.unpack_from(">I", kraw, 4)[0]
    if fit_total > K_LEN:
        fail(f"FIT totalsize {fit_total:#x} > 0x{K_LEN:x}")
    if len(kraw) > K_LEN:
        fail(f"kernel file {len(kraw)} bytes > 4 MiB; pass the raw kernel.fit, not a padded region")
    k = kraw.ljust(K_LEN, b"\xff")

    rraw = Path(args.rootfs).read_bytes()
    if rraw[:4] != b"hsqs":
        fail(f"{args.rootfs} is not a SquashFS image (magic {rraw[:4].hex()})")
    if len(rraw) < 0x30:
        fail("rootfs too short")
    used = struct.unpack_from("<Q", rraw, 0x28)[0]
    if used > R_LEN:
        fail(f"SquashFS bytes_used {used:#x} > 0x{R_LEN:x} (does not fit the 12 MiB slot region)")
    if len(rraw) < used:
        fail(f"rootfs file is {len(rraw)} bytes but bytes_used={used:#x}")
    r = rraw[:used].ljust(R_LEN, b"\xff")
    return k, r


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--source", help="existing 0x13C0000 slot image (payload reused byte-for-byte)")
    src.add_argument("--kernel-fit", help="raw kernel FIT (used with --rootfs)")
    ap.add_argument("--rootfs", help="raw SquashFS rootfs (required with --kernel-fit)")
    ap.add_argument("--template", required=True, help="first 0x20000 bytes of target device's /dev/mtd13")
    ap.add_argument("--slot", choices=["low", "high"], required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--no-verify", action="store_true")
    args = ap.parse_args()
    if args.kernel_fit and not args.rootfs:
        fail("--kernel-fit requires --rootfs")

    tpl_raw = Path(args.template).read_bytes()
    if len(tpl_raw) < HDR:
        fail(f"template is {len(tpl_raw)} bytes, need at least 0x20000 from /dev/mtd13")
    tpl = tpl_raw[:HDR]
    if tpl[:8] != bytes.fromhex("0000010055aa9dd1"):
        fail(f"unexpected template tphdr magic {tpl[:8].hex()}")
    tgeom = tuple(be32(tpl, o) for o in GEOM_OFFS)
    if tgeom != EXPECTED_GEOM[args.slot]:
        fail(f"template geometry does not match slot {args.slot}: "
             f"{[hex(x) for x in tgeom]} != {[hex(x) for x in EXPECTED_GEOM[args.slot]]}")

    k, r = load_payload(args)
    if k[:4] != b"\xd0\x0d\xfe\xed":
        fail("kernel region is not FIT")
    if r[:4] != b"hsqs":
        fail("rootfs region is not SquashFS")

    payload = hashlib.md5(k + r).hexdigest()
    hdr = bytearray(tpl)
    hdr[0xA0:0xB0] = bytes.fromhex(payload)

    out = bytearray(b"\xff" * SIZE)
    out[0:HDR] = hdr
    out[K_OFF:K_OFF + K_LEN] = k
    out[R_OFF:R_OFF + R_LEN] = r
    outp = Path(args.out)
    outp.parent.mkdir(parents=True, exist_ok=True)
    outp.write_bytes(out)

    uboot = hdr[0x90:0xA0].hex()
    print(f"wrote {outp} ({len(out)} bytes)")
    print(f"  header +0x90 (u-boot md5 from template) = {uboot}")
    print(f"  header +0xa0 (payload md5 recomputed)    = {payload}")
    print(f"  md5    = {hashlib.md5(out).hexdigest()}")
    print(f"  sha256 = {hashlib.sha256(out).hexdigest()}")

    if not args.no_verify:
        ver = Path(__file__).with_name("verify_slot_image.py")
        rc = subprocess.run([sys.executable, str(ver), "--image", str(outp),
                             "--template", str(args.template), "--slot", args.slot]).returncode
        if rc != 0:
            fail("verify_slot_image.py did not return PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
