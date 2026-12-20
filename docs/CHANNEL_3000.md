# Channel 3000

The player and touch listener scan `~/simpsonstv/.futurama/` at startup.
Copy completed MP4s there, including season subfolders. Use an SxxExx code in
each filename. Keep these files outside `videos/` because episode numbers
overlap with Springfield TV. The media directory is ignored by Git.

This build pairs `display_rotate=3` in the Pi's boot config with
`touch_rotation` of 270 in `config/display.json`. Older mounts using
`display_rotate=1` use 90. Reboot after changing the boot config.

After copying the branch files and media to the Pi, restart both services
with `sudo systemctl restart tvplayer tvtouch`. For logs use
`journalctl -fu tvplayer -u tvtouch`.

## Manual reception

1. Swipe left from playback to open the tuner. Swipe left to reach specials.
2. Swipe left three more times within five seconds. A different gesture
   clears the count. No card is added to the tuner.
3. Watch the ship ident and two programs. There should be no ads or second
   ident. Tap to check the episode title and Channel 3000 label.
4. Open the tuner and swipe right to resume. To leave, select any channel,
   including the previous channel. Both pages stay neutral while hidden
   programming is on air. The restore clip plays once.
   Restarting the player also clears the hidden mode.

## Random reception

Only a completed Springfield TV episode can trigger the 1% roll. A successful
roll plays the ident, one episode and the restore clip. The next 25 completed
Springfield episodes skip the roll. The cooldown and separate 12-item
Futurama history survive restarts. A channel selection interrupts playback.

To exercise the random path quickly, use a separate test copy with a fresh
runtime directory, a short S01E01 MP4 in videos, and two short clips in
.futurama. Set `random_probability` in the test copy of
`config/channel_3000.json` to 1.0. Disable ads in that copy. Let the first
Springfield clip finish without touching the tuner. Expect one interception
followed by normal playback. Try the manual sequence during cooldown.

Missing transition clips are skipped. An empty library disables both
triggers. A failed Futurama playback returns to the selected normal channel.
To disable the feature, set `enabled` to false in `config/channel_3000.json`
and restart both services.
