# KBBL-TV test card on Raspberry Pi OS Buster

From the prototype checkout, run these commands once.

```sh
sh tools/install-plymouth.sh && sudo reboot
```

The installer backs up the original kernel command line and stock splash in
`/var/backups/simpsonstv-plymouth/`. It installs the five Plymouth packages,
selects the stock pix theme with our 640×480 PNG and retires tvboot and tvcard.
It leaves display rotation and the TV services alone. Reapply the installer
if a package upgrade replaces the artwork.

Watch for a silent, upright card, then normal playback. Plymouth controls
when the card disappears. Check for a blank interval and try the touch menu.

```sh
systemctl is-active tvplayer tvtouch
sudo journalctl -b -o short-monotonic -u plymouth-start -u plymouth-quit -u tvplayer --no-pager | head -30
```

Compare the first OMXPlayer launch with earlier boots. To restore the stock art,
run these commands and reboot.

```sh
sudo install -m 644 /var/backups/simpsonstv-plymouth/splash.png /usr/share/plymouth/themes/pix/splash.png
sudo plymouth-set-default-theme -R pix
```
