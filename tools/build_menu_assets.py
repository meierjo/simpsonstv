#!/usr/bin/env python3
"""Build the Springfield Cable tuner and silent Pi playback clips on the Mac."""

from pathlib import Path
import subprocess
import sys

from PIL import Image, ImageDraw, ImageFont

REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPOSITORY_ROOT))
from tv.menu import PAGE_CARDS, OmxChannelMenu  # noqa: E402

ASSET_DIRECTORY = REPOSITORY_ROOT / "assets"
ART = ASSET_DIRECTORY / "artwork"
SIZE = (640, 480)
# Artwork registration in display pixels. The small top-left flag keeps
# Treehouse's branches and the circus marquee visible.
FLAGS = {
    "treehouse-after-dark": (334, 128),
    "holiday-special": (68, 122),
    "sideshow-bob": (270, 127),
    "krusty-classics": (435, 125),
}


def artwork(name):
    with Image.open(ART / (name + ".png")) as source:
        if source.size != (1448, 1086):
            raise ValueError("Unexpected artwork size for %s: %s" % (name, source.size))
        return source.convert("RGB")


def paste_badge(canvas, badge, position):
    mask = Image.new("L", badge.size)
    width, height = badge.size
    ImageDraw.Draw(mask).rounded_rectangle(
        (0, 0, width - 1, height - 1), radius=height // 3, fill=255
    )
    canvas.paste(badge, position, mask)


def build_image(active_channel, page=0):
    art = artwork(("main", "specials")[page])
    scale = art.width / SIZE[0]
    draw = ImageDraw.Draw(art)
    badge = artwork("main").crop((35, 290, 265, 354))
    for channel, (x, y, width, height) in PAGE_CARDS[page].items():
        active = channel == active_channel
        if active or channel == "springfield-tv":
            rectangle = (x, y, x + width - 1, y + height - 1)
            draw.rounded_rectangle(
                tuple(round(p * scale) for p in rectangle),
                radius=32, outline="#ffed12" if active else "#bf94ef", width=13,
            )
        if channel == "springfield-tv" and not active:
            draw.rounded_rectangle((33, 288, 267, 356), 20, "#241546", "black", 5)
            font = ImageFont.load_default(size=34)
            draw.text((150, 322), "CHANNEL 6", fill="#fff2c5", font=font, anchor="mm")
        if active and channel != "springfield-tv":
            fx, fy = FLAGS[channel]
            if channel == "holiday-special":
                badge = badge.resize((186, 52))
            paste_badge(art, badge, (round(fx * scale), round(fy * scale)))
    return art.resize(SIZE, Image.Resampling.LANCZOS)


def build_now_playing_background(channel_six=False):
    # Reserve the full width below the masthead for OMXPlayer's centered
    # subtitles. Only the station bug and label come from the design sample.
    source = artwork("now_playing")
    banner = Image.new("RGB", (640, 160), "#170b45")
    stripe = source.crop((0, 730, 1448, 790)).resize((640, 15))
    banner.paste(stripe)
    bug = source.crop((36, 789, 342, 1062)).resize((62, 54))
    badge = source.crop((398, 806, 880, 876)).resize((208, 30))
    if channel_six:
        banner.paste(bug, (180, 16))
    paste_badge(banner, badge, (252 if channel_six else 216, 24))
    return banner


def encode_clip(png_path, mp4_path, duration=12):
    subprocess.run(
        [
            "ffmpeg",
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-loop",
            "1",
            "-framerate",
            "25",
            "-i",
            str(png_path),
            "-t",
            str(duration),
            "-c:v",
            "libx264",
            "-profile:v",
            "baseline",
            "-level",
            "3.0",
            "-preset",
            "slow",
            "-crf",
            "20",
            "-pix_fmt",
            "yuv420p",
            "-movflags",
            "+faststart",
            "-an",
            str(mp4_path),
        ],
        check=True,
    )


def write_asset(stem, image, duration=12):
    png = ASSET_DIRECTORY / (stem + ".png")
    image.save(png)
    encode_clip(png, png.with_suffix(".mp4"), duration)
    print("Built %s" % stem)


def main():
    for page, cards in enumerate(PAGE_CARDS):
        for channel in (*cards, "neutral"):
            filename = OmxChannelMenu.menu_filename(channel, page)
            write_asset(Path(filename).stem, build_image(channel, page))
    write_asset("now_playing_background", build_now_playing_background(), 4)
    write_asset("now_playing_springfield", build_now_playing_background(True), 4)
    dreamland = ASSET_DIRECTORY / "now_playing_dreamland.png"
    encode_clip(dreamland, dreamland.with_suffix(".mp4"), 4)
    write_asset("good_night_springfield", artwork("signoff").resize(SIZE))
    write_asset("shutdown_confirmation", artwork("shutdown").resize(SIZE))


if __name__ == "__main__":
    main()
