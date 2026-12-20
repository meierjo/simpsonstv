"""OMXPlayer-backed channel menu for the Raspberry Pi Zero."""

import os
from pathlib import Path
import signal
import subprocess


# (left, top, width, height) at 640 x 480. The builder shares these
# rectangles with the Goodix hit tests so the on-air border follows the art.
PAGE_CARDS = (
    {
        "springfield-tv": (3, 116, 316, 229),
        "treehouse-after-dark": (321, 116, 316, 229),
    },
    {
        "holiday-special": (2, 116, 214, 236),
        "sideshow-bob": (218, 116, 204, 236),
        "krusty-classics": (424, 116, 213, 236),
    },
)
SHUTDOWN_CARD = (10, 354, 620, 99)
SHUTDOWN_CONFIRM_CARD = (36, 221, 566, 159)
MENU_PAGE_COUNT = len(PAGE_CARDS)


def channel_at(position, page=0):
    """Return the channel ID at a display coordinate, or None."""
    if 0 <= page < MENU_PAGE_COUNT:
        for channel, rect in PAGE_CARDS[page].items():
            if _contains(rect, *position):
                return channel
    return None


def page_for_channel(channel_id):
    if channel_id in PAGE_CARDS[1]:
        return 1
    return 0


def page_after_swipe(page, direction):
    if direction == "swipe-left":
        return min(MENU_PAGE_COUNT - 1, page + 1)
    if direction == "swipe-right":
        return max(0, page - 1)
    return page


def swipe_returns_to_playback(page, direction):
    """Return True for the outward swipe beyond the main tuner page."""
    return page == 0 and direction == "swipe-right"


def shutdown_at(position):
    """Return True when *position* is inside the guarded shutdown card."""
    return _contains(SHUTDOWN_CARD, position[0], position[1])


def shutdown_confirm_at(position):
    """Return True inside the second-step shutdown confirmation target."""
    return _contains(SHUTDOWN_CONFIRM_CARD, position[0], position[1])


def _contains(rectangle, x, y):
    left, top, width, height = rectangle
    return left <= x < left + width and top <= y < top + height


class OmxChannelMenu:
    """Display a pre-rendered menu clip using the proven video path."""

    def __init__(self, asset_directory, start_layer=10):
        self.asset_directory = Path(asset_directory)
        self.process = None
        self._processes = []
        self._next_layer = int(start_layer)
        self._buffered_pages = {}
        self._current_page = None

    def show(self, active_channel_id, page=None):
        if page is None:
            page = page_for_channel(active_channel_id)
        self.show_asset(self.menu_filename(active_channel_id, page))

    @staticmethod
    def menu_filename(active_channel_id, page):
        if active_channel_id not in PAGE_CARDS[page]:
            active_channel_id = "neutral"
        return "channel_menu_page%d_%s.mp4" % (
            page,
            active_channel_id.replace("-", "_"),
        )

    def show_buffered(self, active_channel_id, page):
        """Show *page* and preload its neighbor underneath for instant swipes."""
        self.show_current_page(active_channel_id, page)
        self.preload_neighbor(active_channel_id)

    def show_current_page(self, active_channel_id, page):
        """Start the visible page before spending a decoder on its neighbor."""
        current = self._start_asset(
            self.menu_filename(active_channel_id, page), layer=10
        )
        self._current_page = page
        self._buffered_pages = {page: current}
        self.process = current
        self._next_layer = 9

    def preload_neighbor(self, active_channel_id):
        """Prepare the other tuner page below the current page."""
        page = self._current_page
        if page is None:
            return
        other_page = 1 - page
        existing = self._buffered_pages.get(other_page)
        if existing is not None and existing.poll() is None:
            return
        if existing is not None:
            self._processes.remove(existing)
            del self._buffered_pages[other_page]
        try:
            other = self._start_asset(
                self.menu_filename(active_channel_id, other_page), layer=self._next_layer
            )
        except (OSError, RuntimeError, subprocess.SubprocessError) as error:
            # A spare decoder is optional. Keep the visible page usable.
            print("Menu preload failed for page %d: %s" % (other_page + 1, error), flush=True)
            return
        self._buffered_pages[other_page] = other
        self._next_layer -= 1

    def discard_preloaded_pages(self):
        """Keep the visible page but release hidden menu decoders."""
        for page, process in list(self._buffered_pages.items()):
            if process is self.process:
                continue
            self._close_process(process)
            if process in self._processes:
                self._processes.remove(process)
            del self._buffered_pages[page]

    def switch_buffered_page(self, active_channel_id, page):
        """Reveal a preloaded page and rebuild the old page below it."""
        if self._current_page == page:
            return
        target = self._buffered_pages.get(page)
        status = target.poll() if target is not None else "missing"
        if status is None:
            previous = self._buffered_pages.pop(self._current_page)
            self._close_process(previous)
            self._processes.remove(previous)
            self.process = None
            # The preload can exit while the old player shuts down.
            status = target.poll()
        if status is not None:
            print("Menu preload unavailable for page %d (status %s), opening in foreground"
                  % (page + 1, status), flush=True)
            self.close()
            # Use a single decoder for the rest of this menu session.
            self.show_current_page(active_channel_id, page)
            return

        self._current_page = page
        self.process = target
        self.preload_neighbor(active_channel_id)

    def show_asset(self, filename):
        self.process = self._start_asset(filename, layer=self._next_layer)
        self._next_layer += 1

    def _start_asset(self, filename, layer):
        asset = self.asset_directory / filename
        if not asset.is_file():
            raise RuntimeError("Menu asset is missing: %s" % asset)
        process = subprocess.Popen(
            [
                "omxplayer",
                "--no-osd",
                "--layer",
                str(layer),
                "--aspect-mode",
                "fill",
                str(asset),
            ],
            start_new_session=True,
        )
        self._processes.append(process)
        return process

    def close(self):
        processes = list(self._processes)
        if self.process is not None and self.process not in processes:
            processes.append(self.process)
        for process in reversed(processes):
            self._close_process(process)
        self._processes = []
        self.process = None
        self._buffered_pages = {}
        self._current_page = None

    @staticmethod
    def _close_process(process):
        if process is None or process.poll() is not None:
            return
        try:
            os.killpg(process.pid, signal.SIGTERM)
        except ProcessLookupError:
            return
        try:
            process.wait(timeout=2)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            process.wait()


class OmxInfoOverlay(OmxChannelMenu):
    """Show a short, silent program card above uninterrupted playback."""

    def __init__(self, asset_directory, runtime_directory):
        super().__init__(asset_directory)
        self.runtime_directory = Path(runtime_directory)

    def show_details(self, details):
        name = {
            "springfield-tv": "now_playing_springfield.mp4",
            "channel-0001": "now_playing_dreamland.mp4",
        }.get(details.get("channel_id"), "now_playing_background.mp4")
        asset = self.asset_directory / name
        if not asset.is_file():
            raise RuntimeError("Now-playing background is missing: %s" % asset)
        if self.process is not None and self.process.poll() is None:
            return False
        self.runtime_directory.mkdir(parents=True, exist_ok=True)
        subtitle = self.runtime_directory / "now_playing.srt"
        subtitle.write_text(self._subtitle_text(details))
        self.process = subprocess.Popen(
            [
                "omxplayer",
                "--no-osd",
                "--no-keys",
                "--layer",
                "10",
                "--win",
                "0,320,640,480",
                "--aspect-mode",
                "stretch",
                "--vol",
                "-6000",
                "--subtitles",
                str(subtitle),
                "--font-size",
                "140",
                "--align",
                "center",
                "--no-ghost-box",
                "--lines",
                "4",
                str(asset),
            ],
            start_new_session=True,
        )
        return True

    @staticmethod
    def _subtitle_text(details):
        title = str(details.get("title") or details.get("episode_id") or "UNKNOWN")
        title = title.replace("\r", " ").replace("\n", " ")
        season = details.get("season", "?")
        episode = details.get("episode", "?")
        year = details.get("air_year")
        channel = str(details.get("channel_name") or "SPRINGFIELD TV")
        return (
            "1\n00:00:00,100 --> 00:00:03,900\n"
            "%s\nSEASON %s  |  EPISODE %s%s\n%s\n\n"
            % (title, season, episode, "  |  %s" % year if year else "", channel)
        )

