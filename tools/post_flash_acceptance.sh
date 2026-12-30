#!/bin/sh
# Run on a rooted WTA301 after switching to the 1.0.18 slot.
# Collects post-flash acceptance evidence; read-only, no flash writes.
set -u

echo "=== identity ==="
id
uname -a
cat /etc/build_info.conf 2>/dev/null | head -n 12

echo "=== boot slot ==="
head -c 8 /dev/mtd14 | hexdump -C
cat /etc/wta301-trial/config 2>/dev/null
if [ -e /etc/wta301-trial/confirmed ]; then
    echo "confirmed=yes"
else
    echo "confirmed=NO"
fi

echo "=== profile / ssh ==="
grep -c psh /etc/profile 2>/dev/null || true
ps w | grep dropbear | grep -v grep
netstat -ltn | grep -E ':(22|23|80|443|2323) '

echo "=== network ==="
ip addr show br-lan 2>/dev/null | grep 'inet '
ip route 2>/dev/null | head -n 5
cat /tmp/etc/config/network.json 2>/dev/null

echo "=== NSS / ECM ==="
lsmod | grep -E '^(ecm|qca_mcs|qca_nss_pppoe|qca_nss_drv|qca_nss_dp|rtl8367sc_gsw|qca_ssdk)'

echo "=== Wi-Fi ==="
iw dev 2>/dev/null | grep -E '^Interface |type |channel ' | head -n 60

echo "=== Mesh ==="
ubus call ctcapd.wifi.mesh get 2>/dev/null
ubus call ctcapd.wifi.mesh topo 2>/dev/null | head -c 2000
echo

echo "=== connectivity ==="
GW=$(ip route 2>/dev/null | awk '/^default /{print $3; exit}')
if [ -n "$GW" ]; then
    ping -c 1 -W 2 "$GW" >/dev/null 2>&1 && echo 'gateway=ok' || echo 'gateway=fail'
else
    echo 'gateway=unknown'
fi
ping -c 1 -W 2 223.5.5.5 >/dev/null 2>&1 && echo 'internet=ok' || echo 'internet=fail'
echo "=== done ==="
