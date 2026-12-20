import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

from tv.catalog import parse_episode
from tv.channels import load_channels
from tv.playback import PlaybackController
from tv.scheduler import EpisodeScheduler
from tv.state import StateStore


ROOT = Path(__file__).resolve().parents[1]


class StationIdentTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = StateStore(Path(tmp.name) / "state.json")
        self.channels = load_channels(ROOT / "config/channels.json")
        tags = {tag for c in self.channels.values() for tag in c.required_tags}
        self.program = parse_episode("S01E01 - Program.mp4")
        self.backend = Mock()
        self.backend.play.return_value = 0
        self.ads = Mock()
        self.ads.choose_preroll.return_value = ()
        self.player = PlaybackController(
            self.channels, EpisodeScheduler([self.program], {"S01E01": {"tags": tags}}),
            self.store, self.backend, commercial_scheduler=self.ads,
            ident_directory=ROOT / "assets/idents",
        )

    def files(self):
        return [call[0][0].path.name for call in self.backend.play.call_args_list]

    def test_each_destination_once_and_no_boot_or_repeat_ident(self):
        self.player.play_next()
        self.assertEqual(self.files(), [self.program.path.name])
        for channel in list(self.channels)[1:] + ["springfield-tv"]:
            self.backend.play.reset_mock()
            self.store.set_channel(channel)
            self.player.play_next()
            self.store.set_channel(channel)
            self.player.play_next()
            self.assertEqual(self.files(), [channel + ".mp4", self.program.path.name,
                                            self.program.path.name])

    def test_ident_before_opening_ad_and_resume(self):
        self.player.play_next()
        self.backend.play.reset_mock()
        self.store.set_channel("holiday-special")
        self.ads.choose_preroll.return_value = [Mock(kind="ad", year=1992, path=Path("ad.mp4"))]
        self.player.break_cues = {"episode_cues": {"S01E01": 12}}
        self.player.play_next()
        name = self.program.path.name
        self.assertEqual(self.files(), ["holiday-special.mp4", name, "ad.mp4", name])

    def test_switch_during_ident_does_not_consume_program_or_ads(self):
        self.player.play_next()
        before = self.store.load().recent_ids
        self.ads.reset_mock()
        self.store.set_channel("sideshow-bob")

        def switch(item, should_stop, should_pause):
            self.store.set_menu_open(True)
            self.assertTrue(should_pause())
            self.store.set_channel("krusty-classics")
            self.store.set_menu_open(False)
            self.assertTrue(should_stop())
            return 0

        self.backend.play.side_effect = switch
        self.player.play_next()
        self.assertEqual(self.store.load().recent_ids, before)
        self.ads.choose_preroll.assert_not_called()
        self.backend.play.side_effect = None
        self.player.play_next()
        self.assertEqual(self.files()[-3:], ["sideshow-bob.mp4", "krusty-classics.mp4",
                                             self.program.path.name])

    def test_missing_and_failed_idents_do_not_block_programs(self):
        self.player.play_next()
        self.store.set_channel("sideshow-bob")
        self.backend.play.side_effect = [1, 0, OSError("bad clip"), 0, 0]
        self.assertEqual(self.player.play_next(), (self.program, 0))
        self.store.set_channel("holiday-special")
        self.assertEqual(self.player.play_next(), (self.program, 0))
        self.player.ident_directory = self.store.path.parent
        self.store.set_channel("springfield-tv")
        self.assertEqual(self.player.play_next(), (self.program, 0))
