# KBBL-TV startup sign-on

## Static card on the Pi Zero W

Run these commands as pi. The installer compiles a small C helper with the
Pi's system compiler and checks the display through read-only ioctls before
changing modes. Keep the prototype powered until it prints the reboot message.

```sh
cd ~/simpsonstv &&
git checkout main &&
git pull --ff-only origin main &&
sh tools/boot-card.sh static &&
sudo reboot
```

The old movie unit is disabled. The static service starts independently during
early system initialization. Its executable and artwork are installed on the
root filesystem, outside the checkout. Rerun the installer after updating these
files. The optional console drop-in keeps cursor hiding but skips the usual
clear while the card is visible. The player never waits for the card.

The supported display is 640x480 with 32-bit pixels, 2,560 bytes per row and
red at bit 16 or 0. The helper swaps red and blue when needed. It never changes
display mode. It paints once, watches the existing /dev/shm/simpsonstv-on-air
marker, then clears the underlying framebuffer to opaque black three seconds
after player launch. This grace period runs entirely in the splash service.
The card clears after 75 seconds if the player never signals.

### Check on the hardware

Time power-on to the first visible card and the first visible episode. Look
for an upright yellow and navy card, no music, no console text, and a clean
transition to the show. Check that the card stays gone when opening and closing
the menu, changing channels, and crossing a commercial break.

```sh
sudo journalctl -b -o short-monotonic -u tvcard -u tvconsole -u tvplayer --no-pager |
  grep -Ei 'KBBL|Playback timing|failed|error|skipped' | head -20
systemctl is-active tvplayer tvtouch
systemctl is-enabled tvcard tvboot
```

Expect card drawn, first player launch, handoff and card cleared in that order.
The card service normally exits. Both TV services should be active, tvcard
enabled and tvboot disabled. A drawn timestamp measures the framebuffer write,
not when the panel lights up. Compare the first player launch against the old
35.241-second reference and the 40.990-second movie run. For a controlled
comparison repeat with off and static on the same card and network. Do not
assume a single boot proves a speed change.

### Switch modes on the next boot

Run one command from ~/simpsonstv, then reboot. Both alternatives disable
the static unit and remove only its console override. The off mode disables
both startup displays. The movie mode restores the previous animation.

```sh
sh tools/boot-card.sh off
sh tools/boot-card.sh movie
```

### Artwork

The raw file is 1,228,800 bytes. Regenerate it on the Mac with
`ffmpeg -i assets/kbbl-standby.png -pix_fmt bgra -f rawvideo assets/kbbl-standby.bgra`
and update the checksum in tests/test_tvcard.py when changing the design.

## Previous animated sign-on

Use `sh tools/boot-card.sh movie` and reboot if you want to compare the
animated option. The sequence can be cut short during startup.

### Movie handoff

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
