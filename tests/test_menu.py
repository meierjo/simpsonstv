import signal
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tv.menu import OmxChannelMenu, OmxInfoOverlay


class MenuTests(unittest.TestCase):
    def test_off_page_and_hidden_channels_use_neutral_art(self):
        for page, other in ((0, "sideshow-bob"), (1, "treehouse-after-dark")):
            for name in (other, "channel-3000", "channel-0001"):
                self.assertEqual(OmxChannelMenu.menu_filename(name, page),
                                 "channel_menu_page%d_neutral.mp4" % page)

    @mock.patch("tv.menu.subprocess.Popen")
    def test_station_bug_and_live_episode_title(self, popen):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            assets = Path(__file__).resolve().parents[1] / "assets"
            for channel, background in (("springfield-tv", "springfield"),
                                        ("channel-3000", "background"),
                                        ("channel-0001", "dreamland")):
                overlay = OmxInfoOverlay(assets, root)
                overlay.show_details({"title": "Pilot", "channel_id": channel,
                                      "channel_name": channel, "episode": 1, "season": 1})
                self.assertEqual(Path(popen.call_args[0][0][-1]).name,
                                 "now_playing_%s.mp4" % background)
                subtitle = (root / "now_playing.srt").read_text()
                self.assertIn("Pilot", subtitle)
                self.assertIn(channel, subtitle)
                self.assertNotIn("YEAR UNKNOWN", subtitle)

    @mock.patch("tv.menu.subprocess.Popen")
    def test_menu_uses_omxplayer_with_the_active_channel_asset(self, popen):
        with tempfile.TemporaryDirectory() as temporary_directory:
            asset_directory = Path(temporary_directory)
            asset = asset_directory / "channel_menu_page0_springfield_tv.mp4"
            asset.touch()

            OmxChannelMenu(asset_directory).show("springfield-tv")

            popen.assert_called_once_with(
                [
                    "omxplayer",
                    "--no-osd",
                    "--layer",
                    "10",
                    "--aspect-mode",
                    "fill",
                    str(asset),
                ],
                start_new_session=True,
            )

    @mock.patch("tv.menu.os.killpg")
    def test_menu_stops_its_complete_player_group(self, killpg):
        menu = OmxChannelMenu("assets")
        process = mock.Mock(pid=321)
        process.poll.return_value = None
        menu.process = process

        menu.close()

        killpg.assert_called_once_with(321, signal.SIGTERM)
        process.wait.assert_called_once_with(timeout=2)

    def test_missing_menu_asset_has_clear_error(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            menu = OmxChannelMenu(temporary_directory)

            with self.assertRaisesRegex(RuntimeError, "asset is missing"):
                menu.show("springfield-tv")

    @mock.patch("tv.menu.subprocess.Popen")
    def test_special_channel_opens_on_special_page(self, popen):
        with tempfile.TemporaryDirectory() as temporary_directory:
            asset_directory = Path(temporary_directory)
            asset = asset_directory / "channel_menu_page1_krusty_classics.mp4"
            asset.touch()

            OmxChannelMenu(asset_directory).show("krusty-classics")

            self.assertEqual(popen.call_args.args[0][-1], str(asset))

    @mock.patch("tv.menu.subprocess.Popen")
    def test_goodnight_clip_uses_same_player_path(self, popen):
        with tempfile.TemporaryDirectory() as temporary_directory:
            asset_directory = Path(temporary_directory)
            asset = asset_directory / "good_night_springfield.mp4"
            asset.touch()

            OmxChannelMenu(asset_directory).show_asset(asset.name)

            popen.assert_called_once_with(
                [
                    "omxplayer",
                    "--no-osd",
                    "--layer",
                    "10",
                    "--aspect-mode",
                    "fill",
                    str(asset),
                ],
                start_new_session=True,
            )

    @mock.patch("tv.menu.subprocess.Popen")
    def test_confirmation_overlay_uses_foreground_layer(self, popen):
        with tempfile.TemporaryDirectory() as temporary_directory:
            asset_directory = Path(temporary_directory)
            asset = asset_directory / "shutdown_confirmation.mp4"
            asset.touch()

            OmxChannelMenu(asset_directory, start_layer=20).show_asset(asset.name)

            command = popen.call_args.args[0]
            self.assertEqual(command[command.index("--layer") + 1], "20")

    @mock.patch("tv.menu.os.killpg")
    @mock.patch("tv.menu.subprocess.Popen")
    def test_menu_pages_are_preloaded_for_an_instant_handoff(self, popen, killpg):
        with tempfile.TemporaryDirectory() as temporary_directory:
            assets = Path(temporary_directory)
            (assets / "channel_menu_page0_springfield_tv.mp4").touch()
            (assets / "channel_menu_page1_neutral.mp4").touch()
            processes = [mock.Mock(pid=100 + index) for index in range(3)]
            for process in processes:
                process.poll.return_value = None
            popen.side_effect = processes
            menu = OmxChannelMenu(assets)

            menu.show_buffered("springfield-tv", page=0)
            menu.switch_buffered_page("springfield-tv", page=1)

            first_command = popen.call_args_list[0].args[0]
            second_command = popen.call_args_list[1].args[0]
            replacement_command = popen.call_args_list[2].args[0]
            self.assertEqual(first_command[first_command.index("--layer") + 1], "10")
            self.assertEqual(second_command[second_command.index("--layer") + 1], "9")
            self.assertEqual(
                replacement_command[replacement_command.index("--layer") + 1], "8"
            )
            self.assertIs(menu.process, processes[1])
            killpg.assert_called_once_with(100, signal.SIGTERM)

    @mock.patch("tv.menu.os.killpg")
    @mock.patch("tv.menu.subprocess.Popen")
    def test_failed_preload_reopens_in_foreground_and_swipes_back(self, popen, killpg):
        for station in ("springfield-tv", "channel-3000", "channel-0001"):
            for failure in ("launch", "exited", "during-switch"):
                with self.subTest(station=station, failure=failure):
                    popen.reset_mock()
                    killpg.reset_mock()
                    menu = OmxChannelMenu(Path(__file__).resolve().parents[1] / "assets")
                    first, spare, second, back = [mock.Mock(pid=i) for i in range(101, 105)]
                    for process in (first, second, back):
                        process.poll.return_value = None
                    spare.poll.return_value = 1
                    if failure == "during-switch":
                        spare.poll.side_effect = [None, 1, 1]
                    preload = OSError("busy") if failure == "launch" else spare
                    popen.side_effect = [first, preload, second, back]

                    menu.show_buffered(station, 0)
                    self.assertIs(menu.process, first)
                    menu.switch_buffered_page(station, 1)
                    self.assertIs(menu.process, second)
                    killpg.assert_called_once_with(first.pid, signal.SIGTERM)
                    menu.switch_buffered_page(station, 0)
                    self.assertIs(menu.process, back)
                    killpg.assert_called_with(second.pid, signal.SIGTERM)
                    for page, call in zip((1, 0), popen.call_args_list[2:]):
                        command = call[0][0]
                        self.assertEqual(command[command.index("--layer") + 1], "10")
                        self.assertEqual(Path(command[-1]).name, menu.menu_filename(station, page))
                    menu.close()
                    self.assertEqual(killpg.call_count, 3)

    @mock.patch("tv.menu.os.killpg")
    @mock.patch("tv.menu.subprocess.Popen")
    def test_failed_foreground_launch_leaves_no_stale_menu(self, popen, killpg):
        menu = OmxChannelMenu(Path(__file__).resolve().parents[1] / "assets")
        first = mock.Mock(pid=100)
        first.poll.return_value = None
        popen.side_effect = [first, OSError("busy"), OSError("busy")]
        menu.show_buffered("channel-0001", 0)
        with self.assertRaises(OSError):
            menu.switch_buffered_page("channel-0001", 1)
        self.assertIsNone(menu.process)
        self.assertIsNone(menu._current_page)
        self.assertFalse(menu._buffered_pages)
        menu.close()
        killpg.assert_called_once_with(100, signal.SIGTERM)

    @mock.patch("tv.menu.subprocess.Popen")
    def test_info_overlay_uses_higher_layer_and_dynamic_subtitles(self, popen):
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            assets = root / "assets"
            assets.mkdir()
            background = assets / "now_playing_background.mp4"
            background.touch()
            overlay = OmxInfoOverlay(assets, root / "runtime")

            shown = overlay.show_details(
                {
                    "title": "Springfield",
                    "season": 5,
                    "episode": 10,
                    "air_year": 1993,
                    "channel_name": "Channel 6",
                }
            )

            command = popen.call_args.args[0]
            self.assertIn("--layer", command)
            self.assertEqual(command[command.index("--layer") + 1], "10")
            self.assertEqual(command[command.index("--win") + 1], "0,320,640,480")
            self.assertEqual(command[command.index("--font-size") + 1], "140")
            self.assertNotIn("--alpha", command)
            self.assertIn("--no-ghost-box", command)
            self.assertIn("--subtitles", command)
            self.assertTrue(shown)
            subtitle = root / "runtime" / "now_playing.srt"
            self.assertIn("Springfield", subtitle.read_text())
            self.assertIn("SEASON 5  |  EPISODE 10  |  1993", subtitle.read_text())

    @mock.patch("tv.menu.subprocess.Popen")
    def test_info_overlay_ignores_repeat_tap_while_visible(self, popen):
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            assets = root / "assets"
            assets.mkdir()
            (assets / "now_playing_background.mp4").touch()
            popen.return_value.poll.return_value = None
            overlay = OmxInfoOverlay(assets, root / "runtime")
            details = {"title": "Springfield"}

            self.assertTrue(overlay.show_details(details))
            self.assertFalse(overlay.show_details(details))

            popen.assert_called_once()


if __name__ == "__main__":
    unittest.main()

