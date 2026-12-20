import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from tv.catalog import parse_episode
from tv.channel_3000 import Channel3000, display_episode
from tv.channels import Channel
from tv.now_playing import NowPlayingStore
from tv.playback import PlaybackController
from tv.scheduler import EpisodeScheduler
from tv.state import DEFAULT_CHANNEL_ID, StateStore


class ChannelTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for folder in ("assets", "config", ".futurama"):
            (self.root / folder).mkdir()
        for name in ("entry", "exit"):
            (self.root / ("assets/channel_3000_%s.mp4" % name)).touch()
        config = Path(__file__).resolve().parents[1] / "config/channel_3000.json"
        (self.root / "config/channel_3000.json").write_bytes(config.read_bytes())
        for name in ("S01E01", "S01E02"):
            (self.root / ".futurama" / (name + ".mp4")).write_bytes(b"test")
        idents = self.root / "assets/idents"
        idents.mkdir()
        (idents / "springfield-tv.mp4").touch()
        self.future = Channel3000(self.root)
        self.store = StateStore(self.root / "state.json")
        self.backend = Mock()
        self.backend.play.return_value = 0
        self.normal = parse_episode(self.root / "S01E01 - Simpsons.mp4")
        self.ads = Mock()
        self.ads.choose_preroll.return_value = ()
        self.player = PlaybackController(
            {key: Channel(key, key, ()) for key in (DEFAULT_CHANNEL_ID, "holiday-special")},
            EpisodeScheduler([self.normal], {}), self.store, self.backend,
            commercial_scheduler=self.ads, future=self.future,
            ident_directory=idents,
            now_playing_store=NowPlayingStore(self.root / "now.json"),
        )

    def played(self):
        return [call[0][0].episode_id for call in self.backend.play.call_args_list]

    def test_release_name_for_overlay(self):
        episode = parse_episode("Futurama.S01E01.Space.Pilot.3000.DVDRip.x264.mp4")
        self.assertEqual(display_episode(episode).title, "Space Pilot 3000")

    def test_three_extra_swipes_within_window(self):
        unlock = self.future.unlock
        self.assertFalse(unlock.release(0, "swipe-left", 0))
        self.assertFalse(unlock.release(1, "swipe-left", 1))
        self.assertFalse(unlock.release(1, "swipe-left", 2))
        self.assertFalse(unlock.release(1, "swipe-left", 6.1))
        self.assertTrue(unlock.release(1, "swipe-left", 7))
        for kind in ("tap", "swipe-right", None):
            unlock.reset()
            unlock.release(1, "swipe-left", 1)
            unlock.release(1, "swipe-left", 2)
            self.assertFalse(unlock.release(1, kind, 3))
            self.assertFalse(unlock.release(1, "swipe-left", 4))

    def test_manual_until_selection_including_same_channel(self):
        self.store.start_manual()
        first, _ = self.player.play_next()
        second, _ = self.player.play_next()
        self.assertNotEqual(first, second)
        self.assertEqual(self.played(), ["3000-entry", first.episode_id, second.episode_id])
        self.assertEqual(self.store.load().recent_ids, ())
        self.assertEqual(len(self.store.load().future_recent), 2)
        self.assertEqual(self.player.now_playing_store.load()["channel_id"], "channel-3000")
        self.ads.choose_preroll.assert_not_called()
        self.store.set_channel(DEFAULT_CHANNEL_ID)
        self.assertEqual(self.player.play_next()[0], self.normal)
        self.assertEqual(self.played()[-3:], ["3000-exit", "ident-springfield-tv", "S01E01"])

    @patch("tv.channel_3000.random.random", return_value=0.009)
    def test_one_shot_and_persistent_cooldown(self, roll):
        self.assertEqual(self.player.play_next()[0], self.normal)
        self.assertEqual(self.store.load().future_mode, "random")
        ep, _ = self.player.play_next()
        self.assertEqual(self.store.load().future_mode, "")
        self.assertEqual(self.player.play_next()[0], self.normal)
        self.assertEqual(self.played(), ["S01E01", "3000-entry", ep.episode_id,
                                         "3000-exit", "ident-springfield-tv", "S01E01"])
        fresh = StateStore(self.store.path)
        self.assertEqual(fresh.load().cooldown, 24)
        for _ in range(24):
            self.future.completed(fresh, fresh.load())
        roll.assert_called_once()
        self.future.completed(fresh, fresh.load())
        self.assertEqual(fresh.load().future_mode, "random")

    @patch("tv.channel_3000.random.random", return_value=0.01)
    def test_threshold_and_other_channel(self, roll):
        self.player.play_next()
        self.assertFalse(self.store.load().future_mode)
        self.store.set_channel("holiday-special")
        self.player.play_next()
        roll.assert_called_once()

    @patch("tv.channel_3000.random.random")
    def test_no_roll_after_failure_or_interruption(self, roll):
        self.backend.play.return_value = 1
        self.player.play_next()

        def interrupt(item, should_stop, **options):
            self.store.start_manual()
            self.assertTrue(should_stop())
            return 0

        self.backend.play.side_effect = interrupt
        self.player.play_next()
        roll.assert_not_called()
        self.assertEqual(self.store.load().future_mode, "manual")

    def test_no_overwrite_of_concurrent_tuner_choice(self):
        previous = self.store.load()
        self.store.set_channel("holiday-special")
        self.store.finish_springfield(previous, True, 25)
        self.assertFalse(self.store.load().future_mode)
        self.assertEqual(self.store.load().channel_id, "holiday-special")

    def test_missing_library_or_disabled_config(self):
        config = self.root / "config/channel_3000.json"
        config.write_text(json.dumps({"enabled": False}))
        self.assertFalse(Channel3000(self.root).episodes)
        config.write_text(json.dumps({"enabled": True}))
        (self.root / ".futurama").rename(self.root / "offline")
        self.player.future = Channel3000(self.root)
        self.store.start_manual()
        self.assertEqual(self.player.play_next()[0], self.normal)
        self.assertFalse(self.store.load().future_mode)

    def test_bad_file_exits_and_missing_transitions_do_not_block(self):
        for asset in (self.root / "assets").rglob("*.mp4"):
            asset.unlink()
        self.store.start_manual()
        self.backend.play.return_value = 1
        self.assertEqual(self.player.play_next()[1], 1)
        self.assertFalse(self.store.load().future_mode)
        self.backend.play.return_value = 0
        self.assertEqual(self.player.play_next()[0], self.normal)
        self.assertEqual(len(self.played()), 2)

    def test_cancel_during_entry(self):
        def select(item, should_stop, should_pause):
            self.store.set_menu_open(True)
            self.assertTrue(should_pause())
            self.store.set_channel("holiday-special")
            self.store.set_menu_open(False)
            self.assertTrue(should_stop())
            return 0
        self.store.start_manual()
        self.backend.play.side_effect = select
        self.player.play_next()
        self.assertEqual(self.played(), ["3000-entry"])
        self.assertEqual(self.store.load().channel_id, "holiday-special")
        self.assertFalse(self.store.load().future_recent)

    def enable_dreamland(self):
        src = Path(__file__).resolve().parents[1] / "config/channel_0001.json"
        (self.root / "config/channel_0001.json").write_bytes(src.read_bytes())
        folder = self.root / ".disenchantment/Season 1"
        folder.mkdir(parents=True)
        for episode in ("S01E01", "S01E02"):
            (folder / ("Dreamland.%s.Pilot.360p.mp4" % episode)).write_bytes(b"test")
        for kind in ("entry", "exit", "exit_future"):
            (self.root / ("assets/channel_0001_%s.mp4" % kind)).touch()
        self.future = Channel3000(self.root)
        self.player.future = self.future

    def swipe_sequence(self):
        # Opening swipe enters page zero. The next swipe enters specials.
        self.store.set_menu_open(True)
        unlock = self.future.unlock
        unlock.reset()
        results = [unlock.release(page, "swipe-left", t)
                   for t, page in enumerate((0, 1, 1, 1))]
        self.assertEqual(results, [False, False, False, True])
        self.assertTrue(self.future.advance(self.store))
        self.store.set_menu_open(False)

    @patch("tv.channel_3000.random.random", return_value=0.05)
    def test_full_manual_loop_and_threshold(self, roll):
        self.enable_dreamland()
        self.swipe_sequence()
        future, _ = self.player.play_next()
        self.assertEqual(self.store.load().hidden_channel, "channel-3000")
        self.swipe_sequence()
        first, _ = self.player.play_next()
        second, _ = self.player.play_next()
        self.assertNotEqual(first, second)
        self.assertEqual(self.played(), ["3000-entry", future.episode_id, "0001-entry",
                                         first.episode_id, second.episode_id])
        self.ads.choose_preroll.assert_not_called()
        self.assertEqual(self.store.load().future_recent, (future.episode_id,))
        self.assertEqual(self.store.load().dream_recent, (first.episode_id, second.episode_id))
        details = self.player.now_playing_store.load()
        self.assertEqual(details["channel_id"], "channel-0001")
        self.assertEqual(details["title"], "Pilot")
        roll.assert_called_once()
        self.swipe_sequence()
        self.assertEqual(self.player.play_next()[0], self.normal)
        self.assertEqual(self.played()[-3:], ["0001-exit", "ident-springfield-tv", "S01E01"])

    @patch("tv.channel_3000.random.random", side_effect=[0.009, 0.049])
    def test_double_interception_ends_in_springfield(self, roll):
        self.enable_dreamland()
        self.player.play_next()
        future, _ = self.player.play_next()
        self.assertEqual(self.store.load().modes, ("", "random"))
        dream, _ = self.player.play_next()
        self.assertEqual(self.store.load().modes, ("", ""))
        self.assertEqual(self.store.load().cooldown, 25)
        self.player.play_next()
        self.assertEqual(roll.call_count, 2)
        self.assertEqual(self.played(), [
            "S01E01", "3000-entry", future.episode_id, "0001-entry",
            dream.episode_id, "0001-exit", "ident-springfield-tv", "S01E01"
        ])

    @patch("tv.channel_3000.random.random", side_effect=[0.01, 0.9])
    def test_single_dreamland_interception_resumes_manual_futurama(self, roll):
        self.enable_dreamland()
        self.swipe_sequence()
        first, _ = self.player.play_next()
        self.assertEqual(self.store.load().modes, ("manual", "random"))
        self.player.play_next()
        self.assertEqual(self.store.load().modes, ("manual", ""))
        second, _ = self.player.play_next()
        self.assertNotEqual(first, second)
        self.assertEqual(self.played()[-3:], ["0001-exit_future", "3000-entry", second.episode_id])
        self.ads.choose_preroll.assert_not_called()

    @patch("tv.channel_3000.random.random")
    def test_unavailable_dreamland_preserves_channel_3000(self, roll):
        self.swipe_sequence()
        self.assertFalse(self.future.advance(self.store))
        self.player.play_next()
        self.assertEqual(self.store.load().modes, ("manual", ""))
        roll.assert_not_called()
        self.enable_dreamland()
        (self.root / "config/channel_0001.json").write_text('{"enabled":false}')
        self.assertFalse(Channel3000(self.root).advance(self.store))

    @patch("tv.channel_3000.random.random", return_value=0)
    def test_tuner_overrides_pending_random_return(self, roll):
        self.enable_dreamland()
        self.swipe_sequence()
        self.player.play_next()

        def escape(item, should_stop, should_pause):
            if item.episode_id != "0001-entry":
                self.store.set_channel("holiday-special")
                self.assertTrue(should_stop())
            return 0

        self.backend.play.side_effect = escape
        self.player.play_next()
        self.assertEqual(self.store.load().modes, ("", ""))
        self.assertEqual(self.store.load().channel_id, "holiday-special")
        roll.assert_called_once()

    @patch("tv.channel_3000.random.random")
    def test_no_interception_after_interrupted_or_failed_futurama(self, roll):
        self.enable_dreamland()
        self.swipe_sequence()
        self.backend.play.side_effect = [0, 1]
        self.assertEqual(self.player.play_next()[1], 1)
        self.assertFalse(self.store.load().hidden_channel)
        self.swipe_sequence()

        def advance(item, should_stop, should_pause):
            self.swipe_sequence()
            self.assertTrue(should_stop())
            return 0

        self.backend.play.side_effect = advance
        self.player.play_next()
        self.assertEqual(self.store.load().modes, ("", "manual"))
        roll.assert_not_called()
