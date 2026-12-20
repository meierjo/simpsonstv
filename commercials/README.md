# Local commercial library

Commercial video files are deliberately excluded from Git. Organize converted
clips by their original broadcast year:

```text
commercials/
  1989/
  1990/
  1991/
  ...
  1999/
```

Prefer one advertisement per file. Use a descriptive filename without relying
on it for rights or year metadata, for example:

```text
commercials/1993/1993 - Brand - Product - Short description.mp4
```

Encode for the existing player:

```bash
ffmpeg -i "input-file" -vf scale=-2:480 \
  -c:v libx264 -profile:v baseline -level 3.0 \
  -preset fast -crf 23 -pix_fmt yuv420p "output-file.mp4"
```

## Twin Cities playback pool

The configured playback root is `commercials/twin-cities-only`. Each eligible
clip in [twin-cities-selection.json](twin-cities-selection.json) comes from a
Minneapolis–St. Paul aircheck. Prefer KITN/WFTC recordings, especially from
*The Simpsons*. A year stays ad-free until it has a verified local clip.
The earlier mixed pool and `commercials/v2` remain available as source material.

Build the pool on the Mac from the existing local files:

```bash
python3 tools/build_twin_cities_pool.py --reels "/path/to/Fox reels.nosync"
```

Open `commercials/twin-cities-only/index.html` to review the finished clips.
Placement tags describe intended use. The current scheduler uses its existing
placement behavior. The builder requires a fresh output directory so older
manifests cannot be mixed into it.

## Automatic reel importer

The importer downloads a saved source, detects black-screen transitions,
groups them into plausible 10-60 second advertisements, encodes Pi-compatible
candidate clips, and creates a manifest plus an HTML review page:

```bash
python3 tools/import_commercial_reel.py --year 1994
```

Use a local download instead of `yt-dlp` when preferred:

```bash
python3 tools/import_commercial_reel.py \
  --year 1994 --input "/path/to/commercial-break-reel.mp4"
```

Preview the proposed timestamps without encoding:

```bash
python3 tools/import_commercial_reel.py \
  --year 1994 --input "/path/to/reel.mp4" --dry-run
```

URL imports require `yt-dlp` and `ffmpeg` on the computer doing the
import. Detection is intentionally conservative. Watch the generated review
page before transferring clips to the TV.

Standard 13-35 second clips are now auto-classified as approved commercials.
Short clips are retained as possible sponsor bumpers, while clips longer than
35 seconds and unusual fragments remain unapproved for focused review. Tracked
overrides preserve confirmed examples such as the 1989 Simpsons sponsor bumper.

After watching every clip in a generated review index, record that approval in
the manifests so the TV is allowed to play them:

```bash
python3 tools/review_commercials.py commercials/v2
```

This opens a private browser UI on `127.0.0.1`. Its Keep checkboxes save
directly into each manifest when you press **Save this year**. Press `Ctrl+C`
in Terminal when finished. To return to a cautious baseline that keeps only
normal-length commercials and confirmed sponsor bumpers:

```bash
python3 tools/approve_commercials.py commercials/v2 --reset-conservative
```

`--confirm-reviewed` remains available when every candidate really should be
enabled, but it is deliberately broader than the normal review workflow.

## Transcript-assisted review

Run transcription on the Mac, not the Pi. The analyzer transcribes each
original reel once with local MLX Whisper, maps word timestamps onto the
existing clip boundaries, checks silence around each cut, and adds evidence to
the review cards. Generated raw JSON, searchable TXT, and timestamped VTT files
stay in the ignored `commercials/v2/analysis/` directory.

Start with recommendation-only mode. This adds analysis but never changes a
Keep checkbox:

```bash
python3 tools/analyze_commercials.py commercials/v2 --year 1995
python3 tools/review_commercials.py commercials/v2
```

The defaults reuse this project's local `mlx-whisper` environment and
`whisper-large-v3-turbo` model. Use `--cli` and `--model` to select different
installations.

After reviewing recommendations, strict mode only unchecks questionable clips;
it never turns a previously rejected clip back on:

```bash
python3 tools/analyze_commercials.py commercials/v2 --year 1995 --apply-strict
```

Repeat `--year` to process several years without touching reviewed ones:

```bash
python3 tools/analyze_commercials.py commercials/v2 \
  --year 1990 --year 1991 --year 1993 --apply-strict
```

Credits, show promos, sentence fragments, speech crossing a cut, silent clips,
and uncertain material remain unchecked for human review. A manual exclusion
in `config/commercials.json` always wins.

The player reads only approved clips whose files still exist. By default it
selects one exact-year commercial before each episode, avoids recent repeats,
and adds an approved sponsor bumper first when that year has one. Copy the
configured pool—including `manifests/`—to the Pi:

```bash
rsync -av --progress commercials/twin-cities-only pi@simpsonstv.local:~/simpsonstv/commercials/
```

Set `enabled` to `false` in `config/commercials.json` to return to episode-only
playback. A missing or damaged commercial library also falls back to episodes.

Download availability does not establish permission to redistribute a
commercial. Keep source, year, and rights notes for every clip. Do not include
commercial media in cloned cards or public releases unless its license or
permission allows that use.
