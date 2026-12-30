#!/bin/sh
# post_trial_acceptance_202.sh — read-only acceptance collection for the
# adapted-2.0.2 single-device trial (see docs/19, docs/20).
# Run on the router after confirming the trial boot. No flash writes.
set -u

echo "=== identity ==="
id; uname -a
cat /etc/build_info.conf 2>/dev/null
echo "--- device-tree model/compatible ---"
cat /proc/device-tree/model 2>/dev/null; echo
tr '\0' '\n' < /proc/device-tree/compatible 2>/dev/null

echo "=== boot slot / trial state ==="
head -c 8 /dev/mtd14 | hexdump -C
cat /etc/wta301-trial/config 2>/dev/null
if [ -e /etc/wta301-trial/confirmed ]; then echo "confirmed=yes"; cat /etc/wta301-trial/confirmed; else echo "confirmed=NO"; fi
grep -c psh /etc/profile 2>/dev/null || true

echo "=== kernel log: critical drivers (look for errors / deferred probe) ==="
dmesg 2>/dev/null | grep -i -E "cnss|qcn6122|nss|ess|rtl8367|gmac|eth0|panic|BUG:" | head -n 60

echo "=== services / listening ports ==="
ps w | grep -E "dropbear|dms|elink|ctcap" | grep -v grep
netstat -ltn 2>/dev/null | grep -E ':(22|23|80|443|2323) '

echo "=== network ==="
ip addr show br-lan 2>/dev/null | grep 'inet '
ip route 2>/dev/null | head -n 5
cat /tmp/etc/config/network.json 2>/dev/null | head -c 600; echo

echo "=== NSS / switch ==="
lsmod | grep -E '^(ecm|qca_mcs|qca_nss_pppoe|qca_nss_drv|qca_nss_dp|rtl8367sc_gsw|qca_ssdk|umac|qca_ol|wifi_3_0)' || lsmod | head -30

echo "=== Wi-Fi ==="
iw dev 2>/dev/null | grep -E '^Interface |type |channel ' | head -n 60
iw phy 2>/dev/null | grep -E '^Wiphy|Band' | head

echo "=== Wi-Fi calibration (qcn6122 expected on A-board; radioScheme patch) ==="
ls -l /lib/firmware/qcn6122/caldata_1.bin /tmp/qcn6122/caldata_1.bin /tmp/calTag_1 2>&1
cat /proc/cmdline 2>/dev/null | tr ' ' '\n' | grep -i radio || true

echo "=== Web (local, expect master/controller 200-ish, RE/agent 403) ==="
for u in http://127.0.0.1/ https://127.0.0.1/; do
  echo "-- $u"
  wget -S -O /dev/null "$u" 2>&1 | head -n 5
done

echo "=== Mesh ==="
ubus call ctcapd.wifi.mesh get 2>/dev/null
ubus call ctcapd.wifi.mesh topo 2>/dev/null | head -c 1500; echo

echo "=== connectivity ==="
GW=$(ip route 2>/dev/null | awk '/^default /{print $3; exit}')
[ -n "$GW" ] && ping -c 1 -W 2 "$GW" >/dev/null 2>&1 && echo "gateway=ok" || echo "gateway=fail-or-unknown"
ping -c 1 -W 2 223.5.5.5 >/dev/null 2>&1 && echo "internet=ok" || echo "internet=fail"
echo "=== done ==="
