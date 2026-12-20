#!/bin/sh
# One-time migration for Raspberry Pi OS Buster. Run as pi.
set -eu
cd "$(dirname "$0")/.."
card=assets/kbbl-standby.png
theme=/usr/share/plymouth/themes/pix
cmdline=/boot/cmdline.txt
backup=/var/backups/simpsonstv-plymouth
units=/etc/systemd/system

test -s "$card"
if ! awk 'END {exit !(NR == 1 && NF > 0)}' "$cmdline" ||
    grep -Eq '(^|[[:space:]])(nosplash|plymouth.enable=0)([[:space:]]|$)' "$cmdline"; then
    echo "Check $cmdline for conflicting splash settings or multiple lines." >&2
    exit 1
fi
sudo install -d -m 755 "$backup"
sudo cp -n "$cmdline" "$backup/cmdline.txt"
sudo apt-get install --no-remove --no-install-recommends \
    libplymouth4 plymouth plymouth-label plymouth-themes rpd-plym-splash

grep -Fq 'Image("splash.png")' "$theme/pix.script"
sudo cp -n "$theme/splash.png" "$backup/splash.png"
sudo install -m 644 "$card" "$theme/splash.png"
for flag in quiet splash plymouth.ignore-serial-consoles; do
    if ! tr '[:space:]' '\n' < "$cmdline" | grep -Fxq "$flag"; then
        sudo sed -i "1s/$/ $flag/" "$cmdline"
    fi
done
sudo plymouth-set-default-theme -R pix
test "$(sudo plymouth-set-default-theme)" = pix
cmp "$card" "$theme/splash.png"

for service in tvboot.service tvcard.service; do
    if [ -f "$units/$service" ]; then
        sudo systemctl disable --now "$service"
        sudo mv "$units/$service" "$backup/"
    fi
done
for file in "$units/tvconsole.service.d/50-kbbl-card.conf" \
    "$units/tvboot.service.d/priority.conf" /usr/local/bin/simpsonstv-card \
    /usr/local/share/simpsonstv/kbbl-standby.bgra; do
    if [ -f "$file" ]; then sudo mv "$file" "$backup/"; fi
done
sudo systemctl daemon-reload
echo "Verified pix theme and KBBL artwork. Reboot to check the display."
