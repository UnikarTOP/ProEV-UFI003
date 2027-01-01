#!/bin/sh
# Called by /etc/init.d/boot after the distribution first-boot scripts.
uci set cpu-perf.config.enabled=1
for d in /sys/devices/system/cpu/cpufreq/policy*; do
    [ -d "$d" ] || continue
    grep -qw schedutil "$d/scaling_available_governors" || continue
    uci set "cpu-perf.${d##*/}=cpu_freq_policy"
    uci set "cpu-perf.${d##*/}.scaling_governor=schedutil"
done
uci commit cpu-perf
uci set modem-watchdog.general.enabled=1
uci commit modem-watchdog
chmod 600 /etc/config/network /etc/config/wireless 2>/dev/null || true
if [ '@CLEAN@' = 1 ]; then
    pkgs=''
    for pkg in luci-app-tailscale tailscale luci-app-update-notify luci-app-wol etherwake luci-proto-wireguard wireguard-tools zerotier bt-spp bt-ssp-guard bluez-daemon bluez-tools bluez-utils-extra bluez-utils bluez-libs; do
        if apk info -e "$pkg" >/dev/null 2>&1; then pkgs="$pkgs $pkg"; fi
    done
    if [ -n "$pkgs" ]; then
        apk --no-network del $pkgs >/tmp/proev-cleanup.log 2>&1 || logger -t proev "Optional package cleanup incomplete"
    fi
fi
logger -t proev 'Local profile applied'
exit 0
