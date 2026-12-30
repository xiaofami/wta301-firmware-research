#!/bin/sh
# prepare_overlay_1018.sh — WTA301 1.0.18 no-teardown trial:
# back up the stock 1.0.12 overlay, quarantine old configs, and seed a clean
# overlay with preserved SSH access + auto-rollback watchdog.
#
# RUN ON THE ROUTER (stock 1.0.12, as root), with files in /tmp:
#   /tmp/mtd                 (OpenList stock-mod/no-ttl/mtd)
#   /tmp/bootflag_01.bin     (OpenList stock-mod/no-ttl/bootflag_01.bin)
#   /tmp/bootflag_02.bin     (OpenList stock-mod/no-ttl/bootflag_02.bin)
#   /tmp/prepare_overlay_1018.sh (this script)
#
# Usage:
#   sh /tmp/prepare_overlay_1018.sh           # dry-run checks + inventory
#   sh /tmp/prepare_overlay_1018.sh --apply   # modify actual overlay upperdir (backup + clean + seed)
# ADAPTED for stock scv1: auto-detect overlayfs upperdir in /proc/mounts
# (actual: /tmp/overlay/root; /overlay is empty). 1.0.18 uses the same /tmp/overlay/root.
#
# What --apply does:
#   1. reads /dev/mtd14 boot_flag (01 => old=01/new=02; 02 => old=02/new=01)
#   2. tars the whole /overlay to /tmp/overlay_backup_<ts>.tar.gz  (COPY IT OFF-DEVICE!)
#   3. moves all old overlay entries to /overlay/wta301-1012-backup/<ts>/
#      (they stay on flash, visible as /wta301-1012-backup/<ts>, just not merged
#       into /etc anymore => 1.0.18 does not see old 1.0.12 configs)
#   4. seeds a clean overlay:
#        /etc/passwd, /etc/shadow, /etc/group, /etc/profile
#        dropbear binary + init + rc symlink + host keys + /root/.ssh + needed libs
#        /etc/config/network, /etc/config/dhcp (kept from current system for access)
#        /usr/local/sbin/mtd + /etc/wta301-trial/{config,bootflag_old.bin}
#        /etc/init.d/wta301-trial-rollback + /etc/rc.d/S99wta301-trial-rollback
#        /usr/local/sbin/wta301-confirm.sh, wta301-rollback-now.sh, wta301-restore-old.sh
#   5. everything else (old /etc/config/*, old init scripts noelink/nocloud/safety,
#      /etc/hosts, /etc/cloud, /root/autoPlugin, /lib/firmware symlinks, ...) is
#      quarantined under /wta301-1012-backup/<ts>/ and will be restored automatically
#      by the watchdog on rollback.
#
# Notes:
#   * No write to mtd13/mtd14 is done by this script.
#   * The watchdog only arms when current boot_flag == NEW_FLAG; after rollback
#     (old flag) it is inert.
#   * Requires working dropbear SSH (the overlay already provides it). If not
#     found, the script aborts before touching anything.
set -u

APPLY=0
[ "${1:-}" = "--apply" ] && APPLY=1

if [ -n "${WTA301_OV:-}" ]; then
	OV=$WTA301_OV
else
	OV=$(awk '/overlay/ && /upperdir=/{sub(/^.*upperdir=/,""); sub(/,.*/,""); print; exit}' /proc/mounts)
	[ -n "$OV" ] || OV=/tmp/overlay/root
fi
BFLAG_DEV=${WTA301_BOOTFLAG_DEV:-/dev/mtd14}
TRIAL_TIMEOUT=${WTA301_TRIAL_TIMEOUT:-900}

die() { echo "ERROR: $*" >&2; exit 1; }
log() { echo "[*] $*"; }

[ "$(id -u)" = "0" ] || die "must run as root on the router"
[ -d "$OV" ] || die "overlay dir $OV not found"

flag_hex() {
	head -c 8 "$BFLAG_DEV" 2>/dev/null | hexdump -C 2>/dev/null | \
		awk 'NR==1{printf "%s%s%s%s%s%s%s%s",$2,$3,$4,$5,$6,$7,$8,$9}'
}
cur=$(flag_hex)
case "$cur" in
	55aa424600000001) OLD=01; NEW=02 ;;
	55aa424600000002) OLD=02; NEW=01 ;;
	*) die "unexpected boot_flag [$cur]; refuse to continue" ;;
esac
log "boot_flag=$cur => OLD=$OLD NEW=$NEW"

[ -f /tmp/mtd ] || die "/tmp/mtd missing"
[ -x /tmp/mtd ] || chmod 755 /tmp/mtd || die "chmod /tmp/mtd failed"
[ -f /tmp/bootflag_01.bin ] || die "/tmp/bootflag_01.bin missing"
[ -f /tmp/bootflag_02.bin ] || die "/tmp/bootflag_02.bin missing"

check_md5() { # <file> <expected> <label>
	got=$(md5sum "$1" 2>/dev/null | awk '{print $1}')
	[ "$got" = "$2" ] || die "$3 md5 mismatch: [$got] != [$2]"
}
check_md5 /tmp/mtd c127ccf259c31dfa3995d7e0c5b9402a "mtd"
check_md5 /tmp/bootflag_01.bin 4b0bdac350d8c5009d9ff42f98685b07 "bootflag_01.bin"
check_md5 /tmp/bootflag_02.bin 736b1e17d628e1dbdf64e1c19157c477 "bootflag_02.bin"
log "asset md5 OK"

DROPBEAR=""
for c in /usr/sbin/dropbear /usr/bin/dropbear /sbin/dropbear; do
	[ -x "$c" ] && DROPBEAR="$c" && break
done
[ -n "$DROPBEAR" ] || die "dropbear binary not found (need working SSH/dropbear before trial)"
[ -f /etc/init.d/dropbear ] || die "/etc/init.d/dropbear missing (cannot guarantee SSH in 1.0.18)"
for f in passwd shadow; do
	[ -f "/etc/$f" ] || die "/etc/$f missing"
done
log "dropbear=$DROPBEAR ; /etc/init.d/dropbear present"

echo "--- overlay top level ($OV) ---"
ls -la "$OV" 2>/dev/null | head -n 50
echo "--- /etc/config (current merged) ---"
ls -la /etc/config 2>/dev/null | head -n 40
echo "--- /etc/rc.d/*dropbear* ---"
ls -la /etc/rc.d/*dropbear* 2>/dev/null || true

if [ "$APPLY" != 1 ]; then
	log "DRY-RUN only; nothing changed. Re-run with --apply to modify $OV"
	exit 0
fi

TS=$(date +%Y%m%d-%H%M%S)
BK="$OV/wta301-1012-backup/$TS"
STAGE=/tmp/wta301-overlay-seed-$$
cleanup() { rm -rf "$STAGE"; }
trap cleanup EXIT INT TERM

mkdir -p "$BK" "$STAGE/etc/config" "$STAGE/etc/init.d" "$STAGE/etc/rc.d" "$STAGE/usr/local/sbin" || die "mkdir failed"

# ---- 1. preserve access assets from the CURRENT merged system ----
cp -p /etc/passwd "$STAGE/etc/passwd" || die "copy passwd"
cp -p /etc/shadow "$STAGE/etc/shadow" || die "copy shadow"
[ -f /etc/group ] && cp -p /etc/group "$STAGE/etc/group"
[ -f /etc/profile ] && cp -p /etc/profile "$STAGE/etc/profile"

mkdir -p "$STAGE$(dirname "$DROPBEAR")"
cp -p "$DROPBEAR" "$STAGE$DROPBEAR" || die "copy dropbear"
cp -p /etc/init.d/dropbear "$STAGE/etc/init.d/dropbear" || die "copy dropbear init"
[ -f /etc/config/dropbear ] && cp -p /etc/config/dropbear "$STAGE/etc/config/dropbear"
if [ -d /etc/dropbear ]; then
	mkdir -p "$STAGE/etc/dropbear"
	cp -a /etc/dropbear/. "$STAGE/etc/dropbear/" 2>/dev/null || true
fi
if [ -d /root/.ssh ]; then
	mkdir -p "$STAGE/root"
	cp -a /root/.ssh "$STAGE/root/.ssh" 2>/dev/null || true
fi
have_rc=0
for l in /etc/rc.d/*dropbear*; do
	[ -e "$l" ] || [ -L "$l" ] || continue
	cp -a "$l" "$STAGE/etc/rc.d/" || true
	have_rc=1
done
[ "$have_rc" = 1 ] || ln -s ../init.d/dropbear "$STAGE/etc/rc.d/S50dropbear"

# keep network/dhcp for management connectivity on the same LAN IP
[ -f /etc/config/network ] && cp -p /etc/config/network "$STAGE/etc/config/network"
[ -f /etc/config/dhcp ] && cp -p /etc/config/dhcp "$STAGE/etc/config/dhcp"

# dropbear / mtd shared-library deps (skip loader/libc, each rootfs supplies its own)
for bin in "$DROPBEAR" /tmp/mtd; do
	if command -v ldd >/dev/null 2>&1 && ldd "$bin" >/tmp/wta301-ldd.txt 2>/dev/null; then
		for lib in $(awk '{for(i=1;i<=NF;i++) if ($i ~ /^\//) print $i}' /tmp/wta301-ldd.txt | sort -u); do
			case "$lib" in
				/lib/ld-musl*|/lib/libc.so*|/lib/libgcc_s.so*) continue ;;
				# 1.0.18 rootfs already ships its own compatible libubox (exports md5_*);
				# do not shadow it with the 1.0.12 copy in the shared overlay.
				*/libubox.so*) continue ;;
			esac
			[ -e "$lib" ] || continue
			mkdir -p "$STAGE$(dirname "$lib")"
			cp -L "$lib" "$STAGE$lib" 2>/dev/null || true
		done
	fi
done

# ---- 2. full overlay backup (tar) to /tmp ----
TAR="/tmp/overlay_backup_${TS}.tar.gz"
tar -czf "$TAR" -C "$OV" . 2>/tmp/wta301-overlay-tar.err || die "tar backup failed: $(cat /tmp/wta301-overlay-tar.err 2>/dev/null)"
log "overlay tar backup: $TAR"
md5sum "$TAR" 2>/dev/null || true

# ---- 3. quarantine ALL old overlay entries except backup dir ----
for p in "$OV"/* "$OV"/.[!.]* "$OV"/..?*; do
	[ -e "$p" ] || [ -L "$p" ] || continue
	b=${p##*/}
	[ "$b" = "wta301-1012-backup" ] && continue
	mv "$p" "$BK"/ || die "move failed: $p"
done

# ---- 4. install clean seed ----
cp -a "$STAGE"/. "$OV"/ || die "seed copy failed"

mkdir -p "$OV/usr/local/sbin" "$OV/etc/wta301-trial" "$OV/etc/init.d" "$OV/etc/rc.d" || die "mkdir seed dirs"
cp /tmp/mtd "$OV/usr/local/sbin/mtd" || die "copy mtd"
chmod 755 "$OV/usr/local/sbin/mtd"
cp "/tmp/bootflag_${OLD}.bin" "$OV/etc/wta301-trial/bootflag_old.bin" || die "copy old bootflag"
rm -f "$OV/etc/wta301-trial/confirmed"

cat > "$OV/etc/wta301-trial/config" <<EOF
OLD_FLAG=$OLD
NEW_FLAG=$NEW
TIMEOUT=$TRIAL_TIMEOUT
BACKUP_TS=$TS
EOF

cat > "$OV/usr/local/sbin/wta301-confirm.sh" <<'EOF'
#!/bin/sh
mkdir -p /etc/wta301-trial
date > /etc/wta301-trial/confirmed
echo "confirmed: watchdog rollback cancelled"
EOF
chmod 755 "$OV/usr/local/sbin/wta301-confirm.sh"

cat > "$OV/usr/local/sbin/wta301-trial-rollback.sh" <<'EOF'
#!/bin/sh
# Runs on each boot; only arms when boot_flag == NEW_FLAG and not confirmed.
TRIAL=/etc/wta301-trial
[ -f "$TRIAL/config" ] && . "$TRIAL/config"
[ -n "${NEW_FLAG:-}" ] || exit 0
flag_hex() {
	head -c 8 /dev/mtd14 2>/dev/null | hexdump -C 2>/dev/null | \
		awk 'NR==1{printf "%s%s%s%s%s%s%s%s",$2,$3,$4,$5,$6,$7,$8,$9}'
}
cur=$(flag_hex)
case "$cur" in
	55aa424600000001) curf=01 ;;
	55aa424600000002) curf=02 ;;
	*) exit 0 ;;
esac
[ "$curf" = "$NEW_FLAG" ] || exit 0
[ -f "$TRIAL/confirmed" ] && exit 0
echo "$(date) trial boot flag=$curf; waiting ${TIMEOUT:-900}s for $TRIAL/confirmed"
i=0
while [ "$i" -lt "${TIMEOUT:-900}" ]; do
	sleep 5
	i=$((i+5))
	[ -f "$TRIAL/confirmed" ] && { echo "$(date) confirmed after ${i}s"; exit 0; }
done
echo "$(date) timeout; rolling back"
/usr/local/sbin/wta301-rollback-now.sh
EOF
chmod 755 "$OV/usr/local/sbin/wta301-trial-rollback.sh"

cat > "$OV/usr/local/sbin/wta301-rollback-now.sh" <<'EOF'
#!/bin/sh
TRIAL=/etc/wta301-trial
[ -f "$TRIAL/config" ] && . "$TRIAL/config"
[ -n "${OLD_FLAG:-}" ] || { echo "no OLD_FLAG" >/dev/console; exit 1; }
want="55aa4246000000${OLD_FLAG}"
ok=0
n=0
while [ "$n" -lt 3 ]; do
	/usr/local/sbin/mtd -f -e /dev/mtd14 write "$TRIAL/bootflag_old.bin" /dev/mtd14 >/tmp/wta301-rollback.log 2>&1
	h=$(head -c 8 /dev/mtd14 2>/dev/null | hexdump -C 2>/dev/null | \
		awk 'NR==1{printf "%s%s%s%s%s%s%s%s",$2,$3,$4,$5,$6,$7,$8,$9}')
	if [ "$h" = "$want" ]; then ok=1; break; fi
	n=$((n+1))
	sleep 2
done
if [ "$ok" = 1 ]; then
	[ -x /usr/local/sbin/wta301-restore-old.sh ] && /usr/local/sbin/wta301-restore-old.sh >>/tmp/wta301-rollback.log 2>&1
	sync
	sleep 1
	reboot -f
fi
echo "ROLLBACK FAILED (flag write did not verify); new slot left as-is" >/dev/console
exit 1
EOF
chmod 755 "$OV/usr/local/sbin/wta301-rollback-now.sh"

cat > "$OV/usr/local/sbin/wta301-restore-old.sh" <<'EOF'
#!/bin/sh
# Move current (clean/seed) overlay entries aside and copy the old 1.0.12
# overlay backup back. Backup itself stays under /wta301-1012-backup.
OV=/tmp/overlay/root
[ -f /etc/wta301-trial/config ] && . /etc/wta301-trial/config
TB=${BACKUP_TS:-}
[ -n "$TB" ] || TB=$(ls -1 "$OV/wta301-1012-backup" 2>/dev/null | tail -n 1)
BK="$OV/wta301-1012-backup/$TB"
[ -d "$BK" ] || { echo "no overlay backup at $BK" >&2; exit 1; }
RUN="$OV/wta301-1018-run-$(date +%s)"
mkdir -p "$RUN" || exit 1
for p in "$OV"/* "$OV"/.[!.]* "$OV"/..?*; do
	[ -e "$p" ] || [ -L "$p" ] || continue
	b=${p##*/}
	case "$b" in
		wta301-1012-backup|wta301-1018-run-*) continue ;;
	esac
	mv "$p" "$RUN"/ 2>/dev/null
done
cp -a "$BK"/. "$OV"/ 2>/dev/null
sync
EOF
chmod 755 "$OV/usr/local/sbin/wta301-restore-old.sh"

cat > "$OV/etc/init.d/wta301-trial-rollback" <<'EOF'
#!/bin/sh
if [ -x /usr/local/sbin/wta301-trial-rollback.sh ]; then
	/usr/local/sbin/wta301-trial-rollback.sh >>/tmp/wta301-trial.log 2>&1 &
fi
exit 0
EOF
chmod 755 "$OV/etc/init.d/wta301-trial-rollback"
ln -sf ../init.d/wta301-trial-rollback "$OV/etc/rc.d/S99wta301-trial-rollback"

sync
log "APPLIED OK"
log "old overlay quarantined at: /wta301-1012-backup/$TS"
log "overlay backup tar: $TAR  (COPY THIS OFF-DEVICE BEFORE REBOOTING!)"
log "seeded: passwd/shadow/group/profile + dropbear(+libs) + config/network,dhcp + mtd + watchdog (timeout ${TRIAL_TIMEOUT}s)"
log "confirm after successful 1.0.18 boot: /usr/local/sbin/wta301-confirm.sh"
log "manual rollback while in new system: /usr/local/sbin/wta301-rollback-now.sh"
log "now check: ls -la $OV/etc $OV/etc/config $OV/etc/init.d $OV/usr/local/sbin"
