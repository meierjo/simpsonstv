#!/bin/sh
# Run as pi. The installed early-boot unit uses only root-owned files.
set -eu
cd "$(dirname "$0")/.."
units=/etc/systemd/system
dropin=$units/tvconsole.service.d/50-kbbl-card.conf
case "${1:-}" in
    static)
        build=$(mktemp -d)
        trap 'rm -f "$build/card"; rmdir "$build"' EXIT
        cc -std=c11 -O2 -Wall -Wextra tools/tvcard.c -o "$build/card"
        "$build/card" --check assets/kbbl-standby.bgra
        sudo install -D -m 755 "$build/card" /usr/local/bin/simpsonstv-card
        sudo install -D -m 644 assets/kbbl-standby.bgra /usr/local/share/simpsonstv/kbbl-standby.bgra
        sudo install -m 644 systemd/tvcard.service "$units/tvcard.service"
        sudo systemd-analyze verify "$units/tvcard.service"
        sudo install -D -m 644 systemd/tvcard-console.conf "$dropin"
        sudo systemctl daemon-reload
        if [ -f "$units/tvboot.service" ]; then sudo systemctl disable tvboot.service; fi
        sudo systemctl enable tvcard.service
        ;;
    off|movie)
        if [ -f "$units/tvcard.service" ]; then sudo systemctl disable tvcard.service; fi
        sudo rm -f "$dropin"
        if [ "$1" = movie ]; then
            sudo install -m 644 systemd/tvboot.service "$units/tvboot.service"
        fi
        sudo systemctl daemon-reload
        if [ "$1" = movie ]; then
            sudo systemctl enable tvboot.service
        elif [ -f "$units/tvboot.service" ]; then
            sudo systemctl disable tvboot.service
        fi
        ;;
    *) echo 'Usage: sh tools/boot-card.sh static|off|movie' >&2; exit 2 ;;
esac
echo "Boot display set to $1 for the next boot. Reboot when ready."
