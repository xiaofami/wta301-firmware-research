#!/usr/bin/env python3
"""Rebuild a WTA301 single-slot image against the target slot's real header.

Why this exists
---------------
The first-stage u-boot validates a slot using the slot header stored at the
start of the inactive slot (read through /dev/mtd13, whichever physical slot
that is).  After switching slots once (e.g. 1.0.12 -> 1.0.18 -> 2.0.2) the
inactive slot's u-boot changes, so an image whose header came from the other
slot / older firmware will fail `+0x90` and the bootloader falls back.

This tool takes the payload (kernel + rootfs regions) of an existing slot image
and wraps it with the target device's CURRENT `/dev/mtd13` first 0x20000 bytes as
header, recomputing only `+0xa0` (md5 of kernel[4 MiB] || rootfs[12 MiB]).
Nothing in the payload is changed.

Usage
-----
  python3 tools/rebuild_slot_image.py \
      --source  op_single_high_2.0.2adapted.bin \
      --template mtd13_header_template.bin \
      --slot high --out by-node/<node>/op_single_high_2.0.2adapted.bin

Get the template from the target device (read-only, no flash write):
  dd if=/dev/mtd13 bs=131072 count=1 of=/tmp/mtd13_header_template.bin
  # then copy it to the PC.  WTA301 stock rootfs has no python3; run this on PC.

`--slot` must match the geometry already present in the template:
  low  (image_1): 0x48=0x700000 ... 0x60=0xFC0000
  high (image_2): 0x48=0x4700000 ... 0x60=0x4FC0000
The result is verified with tools/verify_slot_image.py before success is
reported.  Only the non-active slot /dev/mtd13 may be written afterwards.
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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", required=True, help="existing 0x13C0000 slot image (payload is reused byte-for-byte)")
    ap.add_argument("--template", required=True, help="first 0x20000 bytes of target device's /dev/mtd13")
    ap.add_argument("--slot", choices=["low", "high"], required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--no-verify", action="store_true")
    args = ap.parse_args()

    src = Path(args.source).read_bytes()
    tpl_raw = Path(args.template).read_bytes()
    if len(tpl_raw) < HDR:
        fail(f"template is {len(tpl_raw)} bytes, need at least 0x20000 from /dev/mtd13")
    if len(src) != SIZE:
        fail(f"source is {len(src)} bytes, need 0x{SIZE:x} (0x13C0000)")
    tpl = tpl_raw[:HDR]

    if tpl[:8] != bytes.fromhex("0000010055aa9dd1"):
        fail(f"unexpected template tphdr magic {tpl[:8].hex()}")
    tgeom = tuple(be32(tpl, o) for o in GEOM_OFFS)
    if tgeom != EXPECTED_GEOM[args.slot]:
        fail(f"template geometry does not match slot {args.slot}: "
             f"{[hex(x) for x in tgeom]} != {[hex(x) for x in EXPECTED_GEOM[args.slot]]}")
    sgeom = tuple(be32(src, o) for o in GEOM_OFFS)
    if sgeom != EXPECTED_GEOM[args.slot]:
        fail(f"source geometry does not match slot {args.slot} either; wrong source image?")

    k = src[K_OFF:K_OFF + K_LEN]
    r = src[R_OFF:R_OFF + R_LEN]
    if k[:4] != b"\xd0\x0d\xfe\xed":
        fail("source kernel region is not FIT")
    if r[:4] != b"hsqs":
        fail("source rootfs region is not SquashFS")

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
