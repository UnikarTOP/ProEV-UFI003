#!/bin/sh
set -eu
action=$1
service=/etc/init.d/zz-proev-ecm
marker='# ProEV UFI003 ECM v1'
[ "$(id -u)" = 0 ]
[ -f /etc/openwrt_release ]
board=$(cat /tmp/sysinfo/board_name)
model=$(cat /tmp/sysinfo/model)
echo "Board: $board / $model"
[ "$board" = ufi003,mb-v02 ] || { echo 'Wrong board'; exit 1; }
[ ! -L "$service" ]
if [ -e "$service" ]; then
    grep -Fxq "$marker" "$service" || exit 1
    echo 'ProEV ECM installed'
    if [ "$action" = remove ]; then
        "$service" disable
        rm "$service"
        echo 'Removed. Reboot manually.'
        exit 0
    fi
    [ "$action" = check ]
else
    echo 'ProEV ECM absent'
    [ "$action" != remove ]
fi
[ "$(uci -q get usbgadget.usb.enabled)" = 1 ]
[ "$(uci -q get usbgadget.ecm.enabled)" = 1 ]
[ -x /usr/sbin/usb-gadget ]
grep -Eq '^START=(75|99)$' /etc/init.d/usb-gadget
[ ! -e /etc/init.d/proev-ecm ]
[ ! -e /etc/init.d/ecm-ethernet ]
[ ! -e /root/ecm-mac-test.sh ]
G=/sys/kernel/config/usb_gadget/g1
F=$G/functions/ecm.usb0
L=$G/configs/c.1/ecm.usb0
[ "$(readlink -f "$L")" = "$F" ]
[ "$(find "$G/configs" -type l | wc -l)" -eq 1 ]
[ "$(cat "$G/UDC")" = ci_hdrc.0 ]
[ "$(cat "$F/ifname")" = usb0 ]
[ "$(basename "$(readlink -f /sys/class/net/usb0/master)")" = br-lan ]
old=$(cat "$F/host_addr")
first=${old%%:*}
[ $((0x$first & 1)) -eq 0 ]
target=$(printf '%02x%s' "$((0x$first & 253))" "${old#??}")
[ "$target" != 00:00:00:00:00:00 ]
[ "$target" != "$(cat "$F/dev_addr")" ]
echo "ECM host_addr=$old target=$target"
[ "$action" = install ] || exit 0
[ "$old" != "$target" ]
umask 077
set -C
cat > "$service" <<'PROEV_INIT'
#!/bin/sh /etc/rc.common
# ProEV UFI003 ECM v1
START=99
boot() {
    start
}
start() {
    (
        set -e
        [ "$(uci -q get usbgadget.usb.enabled)" = 1 ]
        [ "$(uci -q get usbgadget.ecm.enabled)" = 1 ]
        [ "$(cat /sys/kernel/config/usb_gadget/g1/UDC)" = ci_hdrc.0 ]
        [ "$(cat /sys/kernel/config/usb_gadget/g1/functions/ecm.usb0/ifname)" = usb0 ]
        [ "$(basename "$(readlink -f /sys/class/net/usb0/master)")" = br-lan ]
        #INSERT_ECM
    ) 2>&1 | logger -t proev-ecm
}
PROEV_INIT
trap 'rm -f "$service"' EXIT
sh -n "$service"
chmod 755 "$service"
"$service" enable
trap - EXIT
echo 'Enabled. Reboot manually.'
