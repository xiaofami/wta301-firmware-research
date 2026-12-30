#!/usr/bin/env python3
"""Build stock scv1 1.0.12 restore slot images (rollback targets).

Wraps the repo baseline (firmware/scv1-1.0.12-baseline/kernel-1.0.12.fit +
rootfs-1.0.12.squashfs, byte-identical to the OTA official package) into
high/low slot images reusing a target-slot header template (only +0xa0
payload md5 recomputed). Use as the known-good slot to write back if a
trial image (e.g. adapted 2.0.2) misbehaves and no other good slot remains.
NOT flashed by this script.
"""
import argparse, hashlib, struct


def md5(b):
    return hashlib.md5(b).hexdigest()


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--kernel", default="firmware/scv1-1.0.12-baseline/kernel-1.0.12.fit")
    ap.add_argument("--rootfs", default="firmware/scv1-1.0.12-baseline/rootfs-1.0.12.squashfs")
    ap.add_argument("--tpl-high", default="/tmp/opencode/stockmod-check/op_single_high_1.0.18_0x4800000.bin")
    ap.add_argument("--tpl-low", default="/tmp/opencode/stockmod-check/op_single_low_1.0.18_0x800000.bin")
    ap.add_argument("--outdir", default="/tmp/opencode")
    a = ap.parse_args()

    k = open(a.kernel, "rb").read()
    assert k[:4] == b"\xd0\x0d\xfe\xed"
    ts = struct.unpack_from(">I", k, 4)[0]
    assert ts <= 0x400000, hex(ts)
    kpad = k[:ts].ljust(0x400000, b"\xff") if len(k) != 0x400000 else k
    if len(k) > ts:  # baseline may already be 4 MiB padded; keep first 4 MiB
        kpad = k[:0x400000]
    r_raw = open(a.rootfs, "rb").read()
    used = struct.unpack_from("<Q", r_raw, 0x28)[0]
    assert used <= 0xC00000
    assert set(r_raw[used:0xC00000]) == {0xFF} if len(r_raw) >= 0xC00000 else True
    rpad = r_raw[:0xC00000].ljust(0xC00000, b"\xff")
    payload = md5(kpad + rpad)
    print(f"kernel FIT totalsize={hex(ts)} rootfs used={hex(used)} payload={payload}")
    for tag, tpl in (("high", a.tpl_high), ("low", a.tpl_low)):
        hdr = bytearray(open(tpl, "rb").read()[:0x20000])
        assert hdr[:8] == bytes.fromhex("0000010055aa9dd1")
        open(f"{a.outdir}/hdr1012_{tag}.bin", "wb").write(bytes(hdr))  # template snapshot for verify
        hdr[0xA0:0xB0] = bytes.fromhex(payload)
        single = bytearray(b"\xff" * 0x13C0000)
        single[0:0x20000] = hdr
        single[0x80000:0x480000] = kpad
        single[0x7C0000:0x13C0000] = rpad
        name = f"{a.outdir}/op_single_{tag}_1.0.12restore.bin"
        open(name, "wb").write(single)
        print(name, len(single), "md5", md5(bytes(single)),
              "sha256", hashlib.sha256(bytes(single)).hexdigest())


if __name__ == "__main__":
    main()
