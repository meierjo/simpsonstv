#!/usr/bin/env python3
"""Build a standalone, exact-year commercial pool using local source files."""

import argparse
from html import escape
import json
from pathlib import Path
import subprocess


ROOT = Path(__file__).resolve().parents[1]


def build(reels, output, review_reel=None):
    selection = json.loads((ROOT / "commercials/twin-cities-selection.json").read_text())
    rows = [row for row in selection if row["scope"] == "twin-cities-aircheck"]
    sources = []
    for row in rows:
        source = (reels / row["source_reel"] if "source_reel" in row
                  else ROOT / row["source_clip"])
        if not source.is_file():
            raise SystemExit("Missing source: %s" % source)
        sources.append(source)

    # Build into a fresh directory so stale manifests can never enter this pool.
    output.mkdir(parents=True, exist_ok=False)
    manifests = output / "manifests"
    manifests.mkdir()
    years = {}
    for row, source in zip(rows, sources):
        year = row["year"]
        start = row.get("clip_start", row["source_start"] if "source_reel" in row else 0)
        end = row.get("clip_end", start + row["source_end"] - row["source_start"])
        relative = Path(str(year)) / row["placement"] / (row["id"] + ".mp4")
        target = output / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        video_filters = ["scale=-2:480", "setsar=1", "fps=30000/1001"]
        if "source_crop" in row:
            video_filters.insert(0, "crop=" + row["source_crop"])
        subprocess.run(
            ["ffmpeg", "-v", "error", "-n", "-ss", str(start), "-i", str(source),
             "-t", "%.3f" % (end - start), "-map", "0:v:0", "-map", "0:a:0",
             "-vf", ",".join(video_filters),
             "-c:v", "libx264", "-threads", "2", "-profile:v", "baseline",
             "-level", "3.0", "-pix_fmt", "yuv420p", "-crf", "21",
             "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", str(target)],
            check=True,
        )
        print("%s %s" % (year, row["title"]), flush=True)
        years.setdefault(year, []).append(dict(row, file=relative.as_posix(),
                                                  duration=round(end - start, 3),
                                                  approved=row.get("approved", True)))

    new_cards = []
    earlier_cards = []
    approved_sections = []
    for year, clips in sorted(years.items()):
        (manifests / ("%d.json" % year)).write_text(
            json.dumps({"year": year, "clips": clips}, indent=2) + "\n", encoding="utf-8"
        )
        approved_cards = []
        for clip in clips:
            card = (
                '<article><video controls preload="none" src="%s"></video>'
                '<h3>%s</h3><p>%d · %s · %.1f s</p><a href="%s">Source reel</a></article>'
                % (escape(clip["file"]), escape(clip["title"]), year,
                   escape(clip["placement"]), clip["duration"], escape(clip["source_url"]))
            )
            if clip["approved"]:
                approved_cards.append(card)
            elif review_reel and clip.get("source_reel") == review_reel:
                new_cards.append(card)
            else:
                earlier_cards.append(card)
        if approved_cards:
            approved_sections.append("<h3>%d</h3><section>%s</section>" % (
                year, "".join(approved_cards),
            ))

    sections = []
    if new_cards:
        sections.append('<h2 id="new-review">New for review (%d)</h2><section>%s</section>'
                        % (len(new_cards), "".join(new_cards)))
    if earlier_cards:
        sections.append('<details%s><summary>%s (%d)</summary><section>%s</section></details>'
                        % ("" if new_cards else " open",
                           "Earlier clips awaiting review" if new_cards else "Clips awaiting review",
                           len(earlier_cards), "".join(earlier_cards)))
    if approved_sections:
        sections.append('<details><summary>Approved clips</summary>%s</details>'
                        % "".join(approved_sections))
    (output / "index.html").write_text(
        '<!doctype html><html lang="en"><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        '<title>Twin Cities ad pool</title>'
        '<style>body{font:16px system-ui;margin:2rem auto;max-width:70rem;padding:0 1rem}'
        'section{display:grid;grid-template-columns:repeat(auto-fit,minmax(230px,1fr));gap:1rem}'
        'article{padding:1rem;background:#efeff5}video{width:100%;aspect-ratio:4/3;background:#000}'
        'details{margin-top:1.5rem}summary{cursor:pointer;font-weight:700;padding:.5rem 0}'
        '</style><h1>Twin Cities ad pool</h1>'
        + "\n".join(sections) + "</html>\n", encoding="utf-8"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reels", type=Path, required=True, help="directory with the KITN reel")
    parser.add_argument("--output", type=Path, default=ROOT / "commercials/twin-cities-only",
                        help="new directory for the standalone pool")
    parser.add_argument("--review-reel", help="source filename to feature under New for review")
    args = parser.parse_args()
    build(args.reels, args.output, args.review_reel)
