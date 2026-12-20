"""Cold-boot ordering and failure cases without the Pi video hardware."""

from pathlib import Path
import signal
import tempfile
import unittest
from unittest.mock import Mock, patch

from tv import boot
from tv.playback import OmxPlayerBackend


ROOT = Path(__file__).resolve().parents[1]


class SignOnTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.marker = Path(tmp.name) / "on-air"
        self.clip = ROOT / boot.CLIP
        for name, value in (("ON_AIR", str(self.marker)), ("CLIP", str(self.clip))):
            override = patch.object(boot, name, value)
            override.start()
            self.addCleanup(override.stop)

    @patch("subprocess.Popen")
    def test_first_successful_launch_signals_once_after_spawn(self, spawn):
        backend = OmxPlayerBackend(on_first_launch=boot.signal_playback)
        item = Mock(path=Path("episode.mp4"))
        spawn.side_effect = OSError("missing player")
        with self.assertRaises(OSError):
            backend.play(item)
        self.assertFalse(self.marker.exists())

        def start(*args, **kwargs):
            self.assertFalse(self.marker.exists())
            return Mock(returncode=0, poll=lambda: 0)
        spawn.side_effect = start
        backend.play(item)
        self.assertTrue(self.marker.is_dir())
        self.marker.rmdir()
        backend.play(item)
        self.assertFalse(self.marker.exists())

    @patch("subprocess.Popen")
    def test_late_start_and_player_restart(self, spawn):
        boot.signal_playback()
        boot.signal_playback()
        boot.main()
        spawn.assert_not_called()

    @patch("subprocess.Popen")
    def test_missing_artwork(self, spawn):
        with patch.object(boot, "CLIP", str(self.marker)):
            boot.main()
        spawn.assert_not_called()

    @patch("os.mkdir", side_effect=PermissionError("read-only"))
    def test_notification_failure_does_not_block_program(self, mkdir):
        boot.signal_playback()
        mkdir.assert_called_once()

    @patch("os.killpg")
    @patch("subprocess.Popen")
    def test_handoff_only_stops_splash_group(self, spawn, kill):
        spawn.return_value = Mock(pid=1234, poll=lambda: None)
        with patch("time.sleep", side_effect=lambda seconds: boot.signal_playback()) as tick:
            boot.main()
        tick.assert_called_once_with(0.05)
        kill.assert_called_once_with(1234, signal.SIGTERM)
        self.assertTrue(spawn.call_args[1]["start_new_session"])
        self.assertIn(str(self.clip), spawn.call_args[0][0])
        self.assertIn("org.mpris.MediaPlayer2.omxplayer.tvboot", spawn.call_args[0][0])

    @patch("os.killpg")
    @patch("subprocess.Popen")
    def test_splash_ends_before_playback(self, spawn, kill):
        for status in (0, 1):
            spawn.return_value = Mock(returncode=status, poll=lambda: status)
            self.assertEqual(boot.main(), status)
        kill.assert_not_called()
        self.assertFalse(self.marker.exists())


class BootUnitTests(unittest.TestCase):
    def test_independent_boot_unit(self):
        self.assertTrue((ROOT / boot.CLIP).is_file())
        unit = (ROOT / "systemd/tvboot.service").read_text()
        self.assertIn("PrivateTmp=yes", unit)
        self.assertIn("KillMode=control-group", unit)
        self.assertIn("RuntimeMaxSec=45s", unit)
        self.assertIn("ConditionPathExists=!" + boot.ON_AIR, unit)
        self.assertNotIn("tvplayer", unit)
        for service in ("tvplayer", "tvconsole", "tvtouch"):
            self.assertNotIn("tvboot", (ROOT / ("systemd/%s.service" % service)).read_text())
