#!/bin/sh
# Repair a corrupted WTA301 overlay UBI volume (ubi0_0 on mtd7, rootfs_data)
# from a 2.0.2 fallback root shell (telnet 2323).
#
# Usage on the device (BusyBox ash, root):
#   sh /tmp/repair_overlay_ubi.sh <seed-url> <seed-md5> [volume-size-bytes]
#
# Or pre-download the seed and skip the URL fetch:
#   SEED_LOCAL=/tmp/seed-overlay.tar.gz sh /tmp/repair_overlay_ubi.sh x <seed-md5>
#
# What it does (only touches ubi0_0 / mtd7, never another MTD):
#   1. mounts /proc,/sys and tmpfs on /tmp,/dev; creates device nodes with mknod
#      (the fallback root has an empty /dev and read-only /tmp);
#   2. releases the old read-only UBIFS held by PID 1 (/proc/1/root/tmp/overlay);
#   3. ubirmvol -n 0 then ubimkvol -n 0 -N 0 -s <size> -t dynamic
#      (BusyBox 1.19 ubimkvol has no -m; 20570112 = 162 LEB x 126976);
#   4. mounts the empty volume at /tmp/overlay (kernel auto-formats UBIFS);
#   5. verifies the seed tarball md5, extracts it into /tmp/overlay/root;
#   6. sync, umount, prints the boot flag and REPAIR_OK.
# After REPAIR_OK run:  sync; reboot
#
# The 2.0.2 fallback shell must be obtained first (SSH is down while the overlay
# is broken).  See docs/24 for the macOS-local e-Link bootstrap helper.
set -u

SEED_URL=${1:?"usage: sh repair_overlay_ubi.sh <seed-url> <seed-md5> [volume-size]"}
SEED_MD5=${2:?"usage: sh repair_overlay_ubi.sh <seed-url> <seed-md5> [volume-size]"}
VOL_SIZE=${3:-20570112}
SEED_LOCAL=${SEED_LOCAL:-/tmp/seed-overlay.tar.gz}

PATH=/usr/sbin:/usr/bin:/sbin:/bin
export PATH
cd /

echo "[*] repair_overlay_ubi start"
# No /dev/null exists yet: redirect errors to stdout (harmless if already mounted).
mount -t proc proc /proc 2>&1 || true
mount -t sysfs sysfs /sys 2>&1 || true
mount -t tmpfs tmpfs /tmp 2>&1 || true
mount -t tmpfs tmpfs /dev 2>&1 || true
mkdir -p /dev /tmp
[ -c /dev/null ] || mknod /dev/null c 1 3
[ -c /dev/zero ] || mknod /dev/zero c 1 5
[ -c /dev/console ] || mknod /dev/console c 5 1
# UBI/mtd character devices on WTA301 (4.4.60): ubi_ctrl 10:59, ubi0 244:0,
# ubi0_0 244:1, mtd7 90:14, mtd14 90:28.
for spec in "ubi_ctrl c 10 59" "ubi0 c 244 0" "ubi0_0 c 244 1" "mtd7 c 90 14" "mtd14 c 90 28"; do
	set -- $spec
	[ -e "/dev/$1" ] || mknod "/dev/$1" "$2" "$3" "$4" 2>/dev/null || true
done
ls -l /dev/ubi_ctrl /dev/ubi0 /dev/ubi0_0 /dev/mtd7 /dev/mtd14 2>/dev/null || {
	echo "FAIL_NODES"; exit 1; }

echo "[*] release old ubi0_0 if PID 1 holds it read-only"
umount /proc/1/root/tmp/overlay 2>/dev/null || true
umount /tmp/overlay 2>/dev/null || true

echo "[*] remove old volume 0"
if ! ubirmvol /dev/ubi0 -n 0; then
	echo "[*] rmvol busy, trying ubidetach/ubiattach (mtd7)"
	ubidetach -d 0 /dev/ubi_ctrl 2>/dev/null || true
	sleep 1
	ubiattach -m 7 /dev/ubi_ctrl || { echo FAIL_ATTACH; exit 1; }
	sleep 2
	ubirmvol /dev/ubi0 -n 0 || { echo FAIL_RMVOL; exit 1; }
fi
sleep 1

echo "[*] create volume 0 ($VOL_SIZE bytes)"
ubimkvol /dev/ubi0 -n 0 -N 0 -s "$VOL_SIZE" -t dynamic || { echo FAIL_MKVOL; exit 1; }
sleep 1
echo "[*] new ubi0_0 name=$(cat /sys/class/ubi/ubi0_0/name 2>/dev/null) data=$(cat /sys/class/ubi/ubi0_0/data_bytes 2>/dev/null) leb=$(cat /sys/class/ubi/ubi0_0/usable_eb_size 2>/dev/null)"

echo "[*] mount fresh UBIFS at /tmp/overlay"
mkdir -p /tmp/overlay
mount -t ubifs ubi0_0 /tmp/overlay || { echo FAIL_MOUNT; exit 1; }
mkdir -p /tmp/overlay/root /tmp/overlay/work

if [ ! -f "$SEED_LOCAL" ]; then
	echo "[*] fetch seed from $SEED_URL"
	cd /tmp
	wget -q -O "$SEED_LOCAL" "$SEED_URL" || { echo FAIL_WGET; exit 1; }
fi
S=$(md5sum "$SEED_LOCAL" | awk '{print $1}')
echo "seed_md5=$S"
echo "expected=$SEED_MD5"
[ "$S" = "$SEED_MD5" ] || { echo FAIL_MD5; exit 1; }

echo "[*] extract seed"
tar -xzf "$SEED_LOCAL" -C /tmp/overlay/root || { echo FAIL_TAR; exit 1; }
chown -R 0:0 /tmp/overlay/root 2>/dev/null || true
chmod 700 /tmp/overlay/root/root 2>/dev/null || true
sync
ls -la /tmp/overlay/root/etc/wta301-trial /tmp/overlay/root/etc/rc.d /tmp/overlay/root/usr/local/sbin 2>/dev/null | head -n 40
cat /tmp/overlay/root/etc/wta301-trial/config 2>/dev/null

echo "[*] sync + umount"
umount /tmp/overlay && sync || { echo FAIL_UMOUNT; exit 1; }
echo "[*] boot flag before reboot:"
head -c 8 /dev/mtd14 | hexdump -C
echo REPAIR_OK
echo "now run: sync; reboot"
