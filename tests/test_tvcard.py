"""Run the native card against a file-backed display, without hardware."""
import hashlib
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
ART = ROOT / "assets/kbbl-standby.bgra"
SIZE = 640 * 480 * 4


class CardServiceTests(unittest.TestCase):
    def test_static_unit_has_no_player_or_mount_gate(self):
        unit = (ROOT / "systemd/tvcard.service").read_text()
        for word in ("tvplayer", "local-fs.target", "omxplayer", "PrivateTmp", "/boot/"):
            self.assertNotIn(word, unit)
        self.assertIn("WantedBy=sysinit.target", unit)
        self.assertIn("DefaultDependencies=no", unit)
        self.assertIn("RuntimeMaxSec=85s", unit)
        self.assertIn("/dev/shm/simpsonstv-on-air", unit)
        console = (ROOT / "systemd/tvcard-console.conf").read_text()
        self.assertIn("/run/tvcard/visible", console)
        self.assertIn("--clear all", console.split("else")[1])
        self.assertNotIn("--clear", console.split("else")[0])
        subprocess.run(["sh", "-n", str(ROOT / "tools/boot-card.sh")], check=True)

    def test_card_dimensions_and_integrity(self):
        raw = ART.read_bytes()
        self.assertEqual(len(raw), SIZE)
        self.assertEqual(hashlib.sha256(raw).hexdigest(),
                         "484ec5964262bd99316036ecea4a81e6f851e1bb77ac0a09a63a019cbd6cd3f9")


@unittest.skipUnless(shutil.which("cc"), "C compiler required for framebuffer simulation")
class FramebufferTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.root = Path(cls.tmp.name)
        # The mock ioctl fills only the fields the real driver supplies to us.
        if not Path("/usr/include/linux/fb.h").exists():
            (cls.root / "linux").mkdir()
            (cls.root / "linux/fb.h").write_text("""
#pragma once
#define FBIOGET_FSCREENINFO 0x4602
#define FBIOGET_VSCREENINFO 0x4600
struct fb_fix_screeninfo { unsigned line_length, smem_len; };
struct fb_var_screeninfo {
    unsigned xres, yres, xoffset, yoffset, bits_per_pixel;
    struct { unsigned offset, length; } red, green, blue, transp;
};
""")
        (cls.root / "driver.c").write_text("""
#define _POSIX_C_SOURCE 200809L
#include <sys/ioctl.h>
#include <linux/fb.h>
#include <stdlib.h>
static int red;
static int mock_ioctl(int fd, unsigned long query, void *p) {
    (void)fd;
    if (query == FBIOGET_FSCREENINFO) {
        struct fb_fix_screeninfo info = {.line_length=2560, .smem_len=1228800};
        *(struct fb_fix_screeninfo *)p = info;
    } else {
        struct fb_var_screeninfo v = {.xres=640, .yres=480, .bits_per_pixel=32};
        v.red.offset = red;
        v.blue.offset = 16 - red;
        v.green.offset = 8;
        v.red.length = v.green.length = v.blue.length = 8;
        *(struct fb_var_screeninfo *)p = v;
    }
    return 0;
}
#define main card_entry
#define ioctl mock_ioctl
#include "tvcard.c"
#undef main
int main(int argc, char **argv) {
    (void)argc;
    red = atoi(argv[2]);
    return run_card(open("fb", O_RDWR), argv[1], "visible", "air", 2, 0, atoi(argv[3]));
}
""")
        subprocess.run(["cc", "-std=c11", "-Wall", "-Wextra", "-Werror",
                        "-I.", "-I" + str(ROOT / "tools"), "driver.c", "-o", "simulate"],
                       cwd=cls.root, check=True)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name)
        self.fb = self.work / "fb"
        self.fb.write_bytes(bytes(SIZE))

    def launch(self, red=16, asset=ART, check=0):
        p = subprocess.Popen([str(self.root / "simulate"), str(asset), str(red), str(check)],
                             cwd=self.work)
        self.addCleanup(p.wait)
        self.addCleanup(p.kill)
        return p

    def test_display_then_clear(self):
        for offset in (16, 0):
            with self.subTest(red=offset):
                p = self.launch(offset)
                marker = self.work / "visible"
                deadline = time.monotonic() + 2
                while not marker.exists() and p.poll() is None and time.monotonic() < deadline:
                    time.sleep(.01)
                self.assertTrue(marker.exists())
                expected = bytearray(ART.read_bytes())
                if offset == 0:
                    expected[0::4], expected[2::4] = expected[2::4], expected[0::4]
                self.assertEqual(self.fb.read_bytes(), expected)
                air = self.work / "air"
                air.mkdir()
                self.assertEqual(p.wait(timeout=3), 0)
                self.assertFalse(marker.exists())
                self.assertEqual(self.fb.read_bytes(), bytes([0, 0, 0, 255]) * (640 * 480))
                air.rmdir()

    def test_invalid_and_late_launch_cannot_paint(self):
        self.assertEqual(self.launch(check=1).wait(), 0)
        self.assertEqual(self.launch(8).wait(), 1)
        bad = self.work / "bad"
        bad.write_bytes(b"truncated")
        self.assertEqual(self.launch(asset=bad).wait(), 1)
        (self.work / "air").mkdir()
        self.assertEqual(self.launch().wait(), 0)
        self.assertEqual(self.fb.read_bytes(), bytes(SIZE))
