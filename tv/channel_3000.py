"""Hidden broadcasts use a separate catalog, independent of Simpsons episode IDs."""

from dataclasses import replace
import json
from pathlib import Path
import random
import re

from tv.catalog import Episode, scan_library
from tv.channels import Channel
from tv.scheduler import EpisodeScheduler
from tv.state import DEFAULT_CHANNEL_ID


CHANNEL = Channel("channel-3000", "Channel 3000", ())
DREAMLAND = Channel("channel-0001", "Channel 0001 - Dreamland", ())


def display_episode(episode):
    # Release names often contain dot separators and encoding details.
    title = re.split(r"(?i)[ ._-]+(?:360p|480p|720p|1080p|2160p|dvdrip|bluray|web-dl)\b",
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


class HiddenStation:
    """An optional local library with its own idents and shuffle history."""

    def __init__(self, root, channel, directory):
        self.root = Path(root)
        self.channel = channel
        self.number = channel.channel_id.split("-")[-1]
        self.episodes = ()
        library = self.root / directory
        if not library.is_dir():
            return
        try:
            config = json.loads((self.root / "config" / ("channel_%s.json" % self.number)).read_text())
            if config["enabled"] is not True:
                return
            self.probability = float(config["random_probability"])
            self.limit = int(config["recent_limit"])
            self.configure(config)
            if not 0 <= self.probability <= 1 or self.limit < 0:
                raise ValueError("invalid probability or history limit")
            self.episodes = tuple(
                display_episode(ep) for ep in scan_library(library).episodes
                if not ep.path.name.startswith(".") and ep.path.stat().st_size
            )
        except (OSError, ValueError, TypeError, KeyError, OverflowError) as error:
            print("%s unavailable: %s" % (channel.name, error), flush=True)

    def configure(self, config):
        """Allow the entry station to configure the shared swipe sequence."""

    def transition(self, kind, controller, changed):
        path = self.root / "assets" / ("channel_%s_%s.mp4" % (self.number, kind))
        clip = Episode(self.number + "-" + kind, 0, 0, kind, path)
        controller.play_transition(clip, changed)

    def play(self, controller, state, entering):
        store = controller.state_store

        def changed():
            return store.load().modes != state.modes

        history = state.dream_recent if state.dream_mode else state.future_recent
        scheduler = EpisodeScheduler(self.episodes, {}, recent_limit=self.limit, recent_ids=history)
        episode = scheduler.choose_next(self.channel)
        code = 1
        try:
            if entering:
                self.transition("entry", controller, changed)
            if changed():
                return episode, 0
            store.set_hidden_history(state, scheduler.recent_ids)
            if controller.now_playing_store is not None:
                controller.now_playing_store.save(episode, self.channel)
            print("%s (%s): %s" % (self.channel.name, state.dream_mode or state.future_mode,
                                   episode.path.name), flush=True)
            code = controller.backend.play(
                episode, should_stop=changed, should_pause=lambda: store.load().menu_open
            )
            return episode, code
        finally:
            if not changed():
                self.finished(store, state, code)

    def finished(self, store, state, code):
        if code or state.dream_mode == "random":
            store.finish_dreamland(state)


class Channel3000(HiddenStation):
    def __init__(self, root):
        self.unlock = DeadChannel(3, 5)
        super().__init__(root, CHANNEL, ".futurama")
        self.dreamland = HiddenStation(root, DREAMLAND, ".disenchantment")

    def configure(self, config):
        self.cooldown = int(config["cooldown"])
        unlock = DeadChannel(int(config["unlock_swipes"]), float(config["unlock_seconds"]))
        if self.cooldown < 0 or unlock.count < 1 or unlock.seconds <= 0:
            raise ValueError("invalid swipe or cooldown settings")
        self.unlock = unlock

    def advance(self, store):
        """Take one step around the loop on a completed hidden gesture."""
        state = store.load()
        if not state.dream_mode:
            destination = self.dreamland if state.future_mode else self
            if not destination.episodes:
                return False
        return store.advance_hidden(state) != state

    def completed(self, store, state):
        if state.channel_id != DEFAULT_CHANNEL_ID or state.hidden_channel or state.menu_open:
            return
        if state.cooldown:
            store.finish_springfield(state, False, 0)
        elif self.episodes and random.random() < self.probability:
            store.finish_springfield(state, True, self.cooldown)

    def finished(self, store, state, code):
        if not code and self.dreamland.episodes and random.random() < self.dreamland.probability:
            store.intercept_dreamland(state)
        elif code or state.future_mode == "random":
            store.leave_hidden(state)
