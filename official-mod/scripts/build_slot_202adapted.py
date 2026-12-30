#!/usr/bin/env python3
"""Build an A-DTB-adapted 2.0.2 slot image for WTA301scv1 (offline, not flashed).

Replaces the three B-group FDTs (fdt@mp03.3/mp03.1/mp02.1) in the stock 2.0.2
kernel FIT with the A-group FDTs from 1.0.18, recomputes every FIT hash node
(crc32 + sha1; property name is "algo"), keeps kernel@1 and the 2.0.2 rootfs
byte-identical, then wraps kernel+rootfs into high/low slot images reusing the
target slot's own header template (only +0xa0 payload md5 is recomputed).

Requires: pip install pyfdt; rootfs202 must be the PATCHED rootfs produced by
          official-mod/scripts/patch_rootfs202_radio_scheme.sh (official 2.0.2
          rootfs + radioScheme default fix), padded to 12 MiB with 0xFF.
Inputs (defaults point at this research host's unpack dirs):
  /tmp/opencode/wta301-1018/unpacked-2.0.2/kernel.fit
  /tmp/opencode/rootfs202_patched.squashfs        (patched; see above)
  /tmp/opencode/wta301-1018/unpacked-1.0.18/kernel.fit
  /tmp/opencode/stockmod-check/op_single_{high,low}_1.0.18_*.bin  (header templates)
Outputs: /tmp/opencode/op_single_{high,low}_2.0.2adapted.bin (+ hdr_*.bin)

NOT flashed by this script. Flashing must follow docs/15 no-teardown flow
(non-active slot only, md5 readback, watchdog, confirm within 900 s) and is
at the owner's risk; 2.0.2-adapted remains UNVERIFIED on hardware.
"""
import argparse, hashlib, os, struct, sys, zlib
from io import BytesIO

try:
    sys.path.insert(0, "/tmp/opencode/pyfdt_lib")  # research-host local install
    from pyfdt.pyfdt import FdtBlobParse, FdtNode
except ImportError:
    raise SystemExit("需要 pyfdt： pip install pyfdt")


def load(p):
    return FdtBlobParse(BytesIO(open(p, "rb").read())).to_fdt()


def _get(item):
    if hasattr(item, "words"):
        return b"".join(struct.pack(">I", w & 0xFFFFFFFF) for w in item.words)
    if hasattr(item, "bytes"):
        v = item.bytes
        return bytes((x & 0xFF) for x in v) if isinstance(v, (tuple, list)) else bytes(v)
    if hasattr(item, "strings"):
        return item.strings[0] if item.strings else ""
    return getattr(item, "value", None)


def _set(item, value):
    if hasattr(item, "words"):
        v = bytes(value)
        assert len(v) % 4 == 0
        item.words = list(struct.unpack(">" + "I" * (len(v) // 4), v))
    elif hasattr(item, "bytes"):
        item.bytes = tuple(struct.unpack("b" * len(value), bytes(value)))
    elif hasattr(item, "strings"):
        item.strings = [value]
    else:
        item.value = value


def getdata(fdt, path):
    n = fdt.resolve_path(path)
    for it in n.subdata:
        if getattr(it, "name", None) == "data":
            return _get(it)
    raise KeyError(path)


def setdata(fdt, path, blob):
    n = fdt.resolve_path(path)
    for it in n.subdata:
        if getattr(it, "name", None) == "data":
            _set(it, blob)
            return
    raise KeyError(path)


def digest(algo, data):
    if algo == "crc32":
        return struct.pack(">I", zlib.crc32(data) & 0xFFFFFFFF)
    return hashlib.new(algo, data).digest()


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--fit202", default="/tmp/opencode/wta301-1018/unpacked-2.0.2/kernel.fit")
    ap.add_argument("--fit1018", default="/tmp/opencode/wta301-1018/unpacked-1.0.18/kernel.fit")
    ap.add_argument("--rootfs202", default="/tmp/opencode/rootfs202_patched.squashfs")
    ap.add_argument("--tpl-high", default="/tmp/opencode/stockmod-check/op_single_high_1.0.18_0x4800000.bin")
    ap.add_argument("--tpl-low", default="/tmp/opencode/stockmod-check/op_single_low_1.0.18_0x800000.bin")
    ap.add_argument("--outdir", default="/tmp/opencode")
    a = ap.parse_args()

    srcA = load(a.fit1018)
    dst = load(a.fit202)
    for nm in ("fdt@mp03.3", "fdt@mp03.1", "fdt@mp02.1"):
        setdata(dst, "/images/" + nm, getdata(srcA, "/images/" + nm))
        print("replaced", nm)
    for pth in ("/images/kernel@1", "/images/fdt@mp03.3", "/images/fdt@mp03.1", "/images/fdt@mp02.1"):
        data = getdata(dst, pth)
        node = dst.resolve_path(pth)
        for item in node.subdata:
            if isinstance(item, FdtNode) and item.name.startswith("hash"):
                algo = vp = None
                for pp in item.subdata:
                    if pp.name == "algo":
                        algo = _get(pp)
                    if pp.name == "value":
                        vp = pp
                if algo and vp is not None:
                    _set(vp, digest(algo, data))
                    print(f"  {pth} {item.name} {algo} recomputed")
    out = dst.to_dtb()
    assert len(out) <= 0x400000, hex(len(out))
    os.makedirs(a.outdir, exist_ok=True)

    def md5(b):
        return hashlib.md5(b).hexdigest()

    kpad = out.ljust(0x400000, b"\xff")
    r_raw = open(a.rootfs202, "rb").read()
    used = struct.unpack_from("<Q", r_raw, 0x28)[0]
    assert used <= 0xC00000
    rpad = r_raw[:used] + b"\xff" * (0xC00000 - used)
    payload = md5(kpad + rpad)
    for tag, tpl in (("high", a.tpl_high), ("low", a.tpl_low)):
        hdr = bytearray(open(tpl, "rb").read()[:0x20000])
        assert hdr[:8] == bytes.fromhex("0000010055aa9dd1")
        hdr[0xA0:0xB0] = bytes.fromhex(payload)
        single = bytearray(b"\xff" * 0x13C0000)
        single[0:0x20000] = hdr
        single[0x80000:0x480000] = kpad
        single[0x7C0000:0x13C0000] = rpad
        name = f"{a.outdir}/op_single_{tag}_2.0.2adapted.bin"
        open(name, "wb").write(single)
        open(f"{a.outdir}/hdr_{tag}.bin", "wb").write(hdr)
        print(name, len(single), "md5", md5(bytes(single)),
              "sha256", hashlib.sha256(bytes(single)).hexdigest())
    print("payload(+0xa0) =", payload)
    print("adapted FIT len", len(out), "totalsize", hex(struct.unpack_from('>I', out, 4)[0]))


if __name__ == "__main__":
    main()
