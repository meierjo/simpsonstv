"""Hidden broadcasts use a separate catalog, independent of Simpsons episode IDs."""

import json
import re
from pathlib import Path
import random
import subprocess

from dataclasses import replace

from tv.catalog import Episode, scan_library
from tv.channels import Channel
from tv.scheduler import EpisodeScheduler
from tv.state import DEFAULT_CHANNEL_ID


CHANNEL = Channel("channel-3000", "Channel 3000", ())


def display_episode(episode):
    # Release names often contain dot separators and encoding details.
    title = re.split(r"(?i)[ ._-]+(?:480p|720p|1080p|2160p|dvdrip|bluray|web-dl)\b",
                     episode.title, maxsplit=1)[0]
    return replace(episode, title=title.replace(".", " ").strip() or episode.episode_id)


class DeadChannel:
    """Count only outward swipes from the final tuner page."""

    def __init__(self, count, seconds):
        self.count = count
        self.seconds = seconds
        self.times = []

    def reset(self):
        self.times.clear()

    def release(self, page, kind, now):
        if page != 1 or kind != "swipe-left":
            self.reset()
            return False
        self.times = [t for t in self.times if now - t <= self.seconds]
        self.times.append(now)
        if len(self.times) < self.count:
            return False
        self.reset()
        return True


class Channel3000:
    def __init__(self, root):
        self.root = Path(root)
        self.episodes = ()
        self.unlock = DeadChannel(3, 5)
        try:
            config = json.loads((self.root / "config/channel_3000.json").read_text())
            library = self.root / ".futurama"
            if config["enabled"] is not True or not library.is_dir():
                return
            self.probability = float(config["random_probability"])
            self.cooldown = int(config["cooldown"])
            self.limit = int(config["recent_limit"])
            self.unlock = DeadChannel(int(config["unlock_swipes"]), float(config["unlock_seconds"]))
            if (not 0 <= self.probability <= 1 or min(self.cooldown, self.limit) < 0
                    or self.unlock.count < 1 or self.unlock.seconds <= 0):
                raise ValueError("invalid Channel 3000 settings")
            self.episodes = tuple(
                display_episode(ep) for ep in scan_library(library).episodes
                if not ep.path.name.startswith(".") and ep.path.stat().st_size
            )
        except (OSError, ValueError, TypeError, KeyError, OverflowError) as error:
            print("Channel 3000 unavailable: %s" % error, flush=True)

    def completed(self, store, state):
        if state.channel_id != DEFAULT_CHANNEL_ID or state.future_mode or state.menu_open:
            return
        if state.cooldown:
            store.finish_springfield(state, False, 0)
        elif self.episodes and random.random() < self.probability:
            store.finish_springfield(state, True, self.cooldown)

    def transition(self, kind, controller, changed):
        path = self.root / "assets" / ("channel_3000_%s.mp4" % kind)
        if not path.is_file():
            return
        try:
            code = controller.backend.play(
                Episode("3000-" + kind, 0, 0, kind, path),
                should_stop=changed,
                should_pause=lambda: controller.state_store.load().menu_open,
            )
            if code:
                print("Skipping Channel 3000 %s (%s)" % (kind, code), flush=True)
        except (OSError, subprocess.SubprocessError) as error:
            print("Skipping Channel 3000 %s (%s)" % (kind, error), flush=True)

    def play(self, controller, state, entering):
        store = controller.state_store

        def changed():
            return store.load().future_mode != state.future_mode

        scheduler = EpisodeScheduler(self.episodes, {}, recent_limit=self.limit,
                                     recent_ids=state.future_recent)
        episode = scheduler.choose_next(CHANNEL)
        code = 1
        try:
            if entering:
                self.transition("entry", controller, changed)
            if changed():
                return episode, 0
            store.set_future_history(scheduler.recent_ids)
            if controller.now_playing_store is not None:
                controller.now_playing_store.save(episode, CHANNEL)
            print("Channel 3000 (%s): %s" % (state.future_mode, episode.path.name), flush=True)
            code = controller.backend.play(
                episode, should_stop=changed, should_pause=lambda: store.load().menu_open
            )
            return episode, code
        finally:
            if code or state.future_mode == "random":
                store.finish_future(state.future_mode)
