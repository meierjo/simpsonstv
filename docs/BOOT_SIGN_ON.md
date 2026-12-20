# KBBL-TV startup sign-on

This is optional on the Pi Zero running Raspberry Pi OS Buster. Install it on
the prototype first. The TV still boots directly into its usual programming.

## Compare two boots

On the Pi, update the checkout and install the unit without starting it.
Use the first reboot as a control without the splash. The SSH connection
closes at each reboot. Keep the TV on the same network for both runs.

```sh
cd ~/simpsonstv &&
git checkout main &&
git pull --ff-only origin main &&
sudo install -m 644 systemd/tvboot.service /etc/systemd/system/tvboot.service &&
sudo systemctl daemon-reload &&
sudo systemd-analyze verify /etc/systemd/system/tvboot.service &&
sudo systemctl disable tvboot.service &&
sudo reboot
```

After reconnecting, record the first launch time in seconds since startup.
Save it before rebooting because the Pi might have a volatile journal.

```sh
sudo journalctl -b -u tvplayer -o cat --no-pager | grep -m1 'Playback timing: OMXPlayer launched'
sudo systemctl enable tvboot.service && sudo reboot
```

Watch for the test card, tuning needle and messages. On a long startup there
is a static burst and the Channel 6 ident. A short startup can cut the sequence
short or skip it entirely. Check for prompt program video, clean audio and
working touch controls. No jingle should continue into the show.

```sh
sudo journalctl -b -u tvboot -u tvplayer -o short-monotonic --no-pager | grep -E 'KBBL|Playback timing|error|failed' | head -15
systemctl is-active tvplayer tvtouch
```

Compare the first program launch with the control. This measures process
launch, not the first visible episode frame. Also time power-on to visible
playback on both boots. Repeat if the results vary. A delay can still come
from shared CPU, disk or decoder load. Keep the splash disabled if it causes
a regression. A finished tvboot service is normally inactive.

## How the handoff works

The independent service starts after local filesystems are available, without
waiting for networking. Nothing in the player startup path depends on its
completion. The splash uses a private temporary directory to isolate the
OMXPlayer launcher's D-Bus files from the player and tuner. Its 640x480 H.264
clip plays once, then holds the station logo silently for up to 21 more seconds.
The unit times out at 45 seconds even if the media player hangs.

After the first successful OMXPlayer spawn, tvplayer creates an empty directory
in /dev/shm. Only the splash polls for it, every 50 ms. The marker lasts until
reboot. It prevents a late sign-on or a second showing after a service restart.
A missing asset or failed splash does not block normal playback. No change to
/boot/config.txt is needed.

## Rollback

```sh
sudo systemctl disable --now tvboot.service
```

Normal playback continues. Reboot when convenient to confirm a plain startup.
To restore the sign-on, enable tvboot.service and reboot. A player restart
alone does not simulate a cold boot.
