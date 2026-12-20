"""Optional, interruptible KBBL sign-on. Only the splash waits for anything."""

import os
import signal
import subprocess
import time


# RAM only, shared across systemd PrivateTmp namespaces and empty at power-on.
# Never remove it during this boot, even when the player or splash restarts.
ON_AIR = "/dev/shm/simpsonstv-on-air"
CLIP = "assets/kbbl-boot.mp4"


def signal_playback():
    """Called once, after the first successful program process launch."""
    try:
        os.mkdir(ON_AIR, 0o700)
    except FileExistsError:
        pass
    except OSError as error:
        print("Could not signal boot splash: %s" % error, flush=True)


def main():
    if os.path.lexists(ON_AIR) or not os.path.isfile(CLIP):
        print("KBBL sign-on skipped", flush=True)
        return
    # The launcher script and its omxplayer.bin child share a process group.
    # Its D-Bus daemon runs in the splash unit's private /tmp.
    process = subprocess.Popen(
        ["/usr/bin/omxplayer", "--no-osd", "--no-keys",
         "--dbus_name", "org.mpris.MediaPlayer2.omxplayer.tvboot",
         "--aspect-mode", "fill", CLIP],
        start_new_session=True,
    )
    print("KBBL sign-on launched monotonic=%.3f" % time.monotonic(), flush=True)
    while process.poll() is None:
        if os.path.lexists(ON_AIR):
            print("KBBL handoff monotonic=%.3f" % time.monotonic(), flush=True)
            try:
                os.killpg(process.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
            # systemd collects any remaining processes in this unit only.
            return
        time.sleep(0.05)
    print("KBBL sign-on ended (status %d)" % process.returncode, flush=True)
    return process.returncode


if __name__ == "__main__":
    raise SystemExit(main())
