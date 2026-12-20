# Channels 3000 and 0001

Both services scan these directories under `~/simpsonstv/` at startup.

| Station | Episode folder | Settings |
| --- | --- | --- |
| Springfield and specials | `videos/` | Regular tuner |
| 3000 · Futurama | `.futurama/` | `config/channel_3000.json` |
| 0001 · Disenchantment | `.disenchantment/` | `config/channel_0001.json` |

Use Pi-ready MP4s with an episode code such as `S01E01 - Title.mp4`.
Season subfolders work. Keep the libraries separate because episode numbers
overlap. Git ignores both hidden libraries. An empty or disabled station
cannot be tuned or intercept playback. Dreamland requires a working Channel 3000.
To disable a station, set its `enabled` flag to false.

This build pairs `display_rotate=3` in the Pi's boot config with
`touch_rotation` of 270 in `config/display.json`. Older mounts using
`display_rotate=1` use 90. Reboot after changing the boot config.

After copying the updates and media to the Pi, restart both services
with `sudo systemctl restart tvplayer tvtouch`. For logs use
`journalctl -fu tvplayer -u tvtouch`.

## Touch paths

| Starting point | Gesture | Destination |
| --- | --- | --- |
| Playback | Tap | Now Playing for four seconds |
| Playback | Swipe left once | Main tuner, Springfield TV and Treehouse After Dark |
| Playback | Swipe left twice | Specials, Festive Favorites, Sideshow Bob and Krusty Classics |
| Either page | Tap Good Night, Springfield | Shutdown confirmation, hold one second to confirm |
| Specials | Swipe right | Main tuner |
| Main tuner | Swipe right | Resume playback |

For each hidden jump, swipe left five times from playback. The first two open
the tuner and specials. Make the last three within five seconds. A different
gesture clears the count. Wait for playback before repeating the sequence.

1. From a regular channel, tune into 3000 and watch the ship intro.
2. From 3000, tune into 0001 and watch the dragon intro.
3. From 0001, return to Springfield TV.

Manual tuning plays continuously without ads. Tap to verify the live episode
title. Both tuner pages stay neutral. Select any ordinary card to leave early.
A player restart clears hidden tuning and preserves each station's separate
12-episode history and the Springfield cooldown.

## Random interceptions

After each eligible Springfield TV episode there's a 1% chance of one Futurama
episode. The next 25 completed Springfield episodes skip that roll.
Every completed Futurama episode, including a random one, has a 5% chance
of one Disenchantment episode. The double surprise has a 1 in 2,000 chance
per eligible Springfield episode with both libraries available.

Dreamland returns to New New York if you tuned to 3000 manually. A double
interception returns directly to Springfield. Missing transition clips are skipped.

To test, use a separate copy with fresh runtime state, ads disabled and short
S01E01 MP4s in all three folders. Set both random_probability values to 1.0
in that copy and restart both services. Expect Springfield → 3000 → 0001 →
Springfield, then a normal episode during cooldown. Tune to 3000 manually
and check that 0001 returns to 3000 after one episode.
