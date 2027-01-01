#!/bin/sh
# One-shot OpenWrt experiment. Run using nohup over independent Wi-Fi SSH.
set -ex
G=/sys/kernel/config/usb_gadget/g1
F=$G/functions/ecm.usb0
L=$G/configs/c.1/ecm.usb0
[ -d "$F" ]
[ "$(readlink -f "$L")" = "$(readlink -f "$F")" ]
[ "$(find "$G/configs" -type l | wc -l)" -eq 1 ]
OLD=$(cat "$F/host_addr")
DEV=$(cat "$F/dev_addr")
UDC=$(cat "$G/UDC")
IFACE=$(cat "$F/ifname")
MASTER=$(readlink -f "/sys/class/net/$IFACE/master" || true)
FIRST=${OLD%%:*}
[ $((0x$FIRST & 1)) -eq 0 ]
NEW=$(printf '%02x%s' "$((0x$FIRST & 253))" "${OLD#??}")
[ "$NEW" != "$DEV" ]
[ "$NEW" != 00:00:00:00:00:00 ]
[ -n "$UDC" ]
echo "HOST_BEFORE=$OLD HOST_TARGET=$NEW DEV_BEFORE=$DEV"
trap 'rc=$?; trap - 0; if [ "$rc" -ne 0 ]; then echo "FAILED=$rc; restoring manager configuration"; /etc/init.d/usb-gadget restart; fi; exit "$rc"' 0
printf '\n' > "$G/UDC"
rm "$L"
printf '%s\n' "$NEW" > "$F/host_addr"
[ "$(cat "$F/host_addr")" = "$NEW" ]
ln -s "$F" "$L"
printf '%s\n' "$UDC" > "$G/UDC"
[ "$(cat "$G/UDC")" = "$UDC" ]
[ "$(cat "$F/dev_addr")" = "$DEV" ]
IFACE=$(cat "$F/ifname")
if [ -n "$MASTER" ] && [ -d "$MASTER" ]; then
    ip link set dev "$IFACE" master "${MASTER##*/}"
fi
ip link set dev "$IFACE" up
echo "SUCCESS host_addr=$(cat "$F/host_addr") dev_addr=$(cat "$F/dev_addr") UDC=$(cat "$G/UDC")"
