"""Player backend and one-episode broadcast controller."""

import os
import pwd
import re
import signal
import subprocess
import time

from tv.breaks import break_cue_for_episode, format_omx_position
from tv.catalog import Episode
from tv.commercials import broadcast_year_for_episode
from tv.state import DEFAULT_CHANNEL_ID


class OmxPlayerBackend:
    """Play one video with the original lightweight Raspberry Pi player."""

    DBUS_NAME = "org.mpris.MediaPlayer2.omxplayer.tvplayer"

    def __init__(self, on_first_launch=None):
        self.on_first_launch = on_first_launch

    def build_command(self, path, start_at=None):
        command = [
            "omxplayer",
            "--no-osd",
            "--dbus_name",
            self.DBUS_NAME,
            "--aspect-mode",
            "fill",
        ]
        if start_at is not None and start_at > 0:
            command.extend(["--pos", format_omx_position(start_at)])
        command.append(str(path))
        return command

    def play(
        self,
        episode,
        should_stop=None,
        should_pause=None,
        start_at=None,
        stop_after=None,
    ):
        # OMXPlayer may launch omxplayer.bin as a child. Give the complete
        # player tree its own process group so a channel change cannot leave
        # the decoder child running behind the next episode.
        process = subprocess.Popen(
            self.build_command(episode.path, start_at=start_at),
            start_new_session=True,
        )
        started_at = time.monotonic()
        print(
            "Playback timing: OMXPlayer launched monotonic=%.3f item=%s"
            % (started_at, episode.path.name),
            flush=True,
        )
        if self.on_first_launch is not None:
            notify, self.on_first_launch = self.on_first_launch, None
            notify()
        paused = False
        paused_at = None
        media_position_seen = False
        target_position = None
        if stop_after is not None:
            target_position = max(0.0, float(start_at or 0.0)) + float(stop_after)
        while process.poll() is None:
            if should_stop is not None and should_stop():
                self._stop_process_group(process)
                return 0
            wants_pause = should_pause is not None and should_pause()
            if wants_pause and not paused:
                try:
                    self._toggle_pause()
                    self._set_layer(-10)
                except Exception:
                    self._stop_process_group(process)
                    raise
                paused = True
                paused_at = time.monotonic()
                print("Playback paused for touch menu monotonic=%.3f" % paused_at, flush=True)
            elif paused and not wants_pause:
                try:
                    self._set_layer(0)
                    self._toggle_pause()
                except Exception:
                    self._stop_process_group(process)
                    raise
                paused = False
                started_at += time.monotonic() - paused_at
                paused_at = None
                print("Playback resumed after touch menu", flush=True)
            if not paused and stop_after is not None:
                elapsed = time.monotonic() - started_at
                probe_after = max(0.0, float(stop_after) - 3.0)
                media_position = None
                if elapsed >= probe_after:
                    media_position = self._read_position_safely()
                    media_position_seen = media_position is not None or media_position_seen

                if media_position is not None and media_position >= target_position:
                    print(
                        "Break timing cutoff: target=%.3fs media=%.3fs "
                        "elapsed=%.3fs offset=%+.3fs"
                        % (
                            target_position,
                            media_position,
                            elapsed,
                            media_position - target_position,
                        ),
                        flush=True,
                    )
                    self._stop_process_group(process)
                    return 0

                no_position_fallback = (
                    not media_position_seen and elapsed >= float(stop_after)
                )
                stalled_position_fallback = (
                    media_position_seen and elapsed >= float(stop_after) + 10.0
                )
                if no_position_fallback or stalled_position_fallback:
                    print(
                        "Break timing cutoff: target=%.3fs media=unavailable "
                        "elapsed=%.3fs fallback=wall-clock"
                        % (target_position, elapsed),
                        flush=True,
                    )
                    self._stop_process_group(process)
                    return 0
            time.sleep(0.25)
        return process.returncode

    def _read_position_safely(self):
        """Return OMXPlayer's media position in seconds, or ``None``.

        Position probing is diagnostic for now. A missing D-Bus service must
        never interrupt an episode or prevent its commercial break.
        """
        try:
            result = subprocess.run(
                [
                    "dbus-send",
                    "--print-reply=literal",
                    "--session",
                    "--reply-timeout=250",
                    "--dest=%s" % self.DBUS_NAME,
                    "/org/mpris/MediaPlayer2",
                    "org.freedesktop.DBus.Properties.Get",
                    "string:org.mpris.MediaPlayer2.Player",
                    "string:Position",
                ],
                env=self._dbus_environment(),
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                check=True,
                timeout=0.5,
                universal_newlines=True,
            )
        except (OSError, subprocess.SubprocessError, ValueError):
            return None

        values = re.findall(r"-?\d+", result.stdout)
        if not values:
            return None
        return int(values[-1]) / 1000000.0

    def _toggle_pause(self):
        self._send_dbus(
            "org.mpris.MediaPlayer2.Player.Action",
            "int32:16",
        )

    def _set_layer(self, layer):
        self._send_dbus(
            "org.mpris.MediaPlayer2.Player.SetLayer",
            "int64:%d" % int(layer),
        )

    def _send_dbus(self, method, argument):
        subprocess.run(
            [
                "dbus-send",
                "--print-reply=literal",
                "--session",
                "--reply-timeout=2000",
                "--dest=%s" % self.DBUS_NAME,
                "/org/mpris/MediaPlayer2",
                method,
                argument,
            ],
            env=self._dbus_environment(),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            check=True,
            timeout=3,
        )

    @staticmethod
    def _dbus_environment():
        user = os.environ.get("USER") or pwd.getpwuid(os.geteuid()).pw_name
        address_path = "/tmp/omxplayerdbus.%s" % user
        pid_path = address_path + ".pid"
        with open(address_path) as address_file:
            address = address_file.read().strip()
        with open(pid_path) as pid_file:
            bus_pid = pid_file.read().strip()
        environment = os.environ.copy()
        environment["DBUS_SESSION_BUS_ADDRESS"] = address
        environment["DBUS_SESSION_BUS_PID"] = bus_pid
        return environment

    def _stop_process_group(self, process):
        try:
            os.killpg(process.pid, signal.SIGTERM)
        except ProcessLookupError:
            return

        try:
            process.wait(timeout=3)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            process.wait()


class PlaybackController:
    """Select and play one episode using the latest persisted channel."""

    def __init__(
        self,
        channels,
        scheduler,
        state_store,
        backend,
        commercial_scheduler=None,
        episode_metadata=None,
        broadcast_years=None,
        break_cues=None,
        suppress_initial_preroll=True,
        now_playing_store=None,
        future=None,
        ident_directory=None,
    ):
        self.ident_directory = ident_directory
        self._last_channel_id = None
        self.future = future
        self.hidden_station = None
        self.channels = channels
        self.scheduler = scheduler
        self.state_store = state_store
        self.backend = backend
        self.commercial_scheduler = commercial_scheduler
        self.episode_metadata = episode_metadata or {}
        self.broadcast_years = broadcast_years or {}
        self.break_cues = break_cues or {}
        self.now_playing_store = now_playing_store
        self._initial_broadcast_pending = bool(suppress_initial_preroll)

    def play_transition(self, clip, changed):
        """Optional station clips share the program's pause and retune controls."""
        if not clip.path.is_file():
            print("Missing station clip: %s" % clip.path, flush=True)
            return
        print("Station clip: %s" % clip.path.name, flush=True)
        try:
            code = self.backend.play(
                clip, should_stop=changed,
                should_pause=lambda: self.state_store.load().menu_open,
            )
            if code:
                print("Skipping %s (status %s)" % (clip.path.name, code), flush=True)
        except (OSError, subprocess.SubprocessError) as error:
            print("Skipping %s (%s)" % (clip.path.name, error), flush=True)

    def play_next(self):
        state = self.state_store.load()
        previous = self.hidden_station
        # Jump directly from the future into Dreamland. On the way out,
        # restore the broadcast once, then play the destination ident.
        returning = previous is not None and not state.hidden_channel
        resuming_future = previous is not None and previous is not self.future and (
            state.hidden_channel == "channel-3000"
        )
        if returning or resuming_future:
            self.hidden_station = None
            kind = "exit_future" if resuming_future else "exit"
            target = state.hidden_channel
            previous.transition(kind, self, lambda: self.state_store.load().hidden_channel != target)
            state = self.state_store.load()
        if state.hidden_channel:
            station = self.future
            if station and state.dream_mode:
                station = station.dreamland
            if station and station.episodes:
                entering = station is not self.hidden_station
                self.hidden_station = station
                return station.play(self, state, entering)
            state = self.state_store.leave_hidden(state)
        channel = self.channels.get(state.channel_id)
        if channel is None:
            channel = self.channels[DEFAULT_CHANNEL_ID]

        selected_channel_id = channel.channel_id

        def channel_changed():
            current = self.state_store.load()
            return current.channel_id != selected_channel_id or bool(current.hidden_channel)

        def menu_open():
            return self.state_store.load().menu_open

        # Boot directly into a program. After a retune, wait until the ident
        # finishes before consuming any episode history or commercial slots.
        retuned = returning or self._last_channel_id not in (None, selected_channel_id)
        self._last_channel_id = selected_channel_id
        if retuned and self.ident_directory is not None:
            path = self.ident_directory / (selected_channel_id + ".mp4")
            ident = Episode("ident-" + selected_channel_id, 0, 0, channel.name, path)
            self.play_transition(ident, channel_changed)
            if channel_changed():
                return ident, 0

        episode = self.scheduler.choose_next(channel)
        playing = self.state_store.set_recent_ids(self.scheduler.recent_ids)
        year = broadcast_year_for_episode(
            episode, self.episode_metadata, self.broadcast_years
        )
        if self.now_playing_store is not None:
            self.now_playing_store.save(episode, channel, air_year=year)

        preroll = ()
        if self.commercial_scheduler is not None:
            preroll = self.commercial_scheduler.choose_preroll(year)

        cue = break_cue_for_episode(episode, self.break_cues)
        if self._initial_broadcast_pending and cue is None:
            # A cold boot should look like a television coming to life, not an
            # advertisement player. Reviewed cues are different: the episode
            # opening is shown before its first commercial.
            preroll = ()
        if cue is not None and preroll:
            print("Playing opening of %s to %.1f seconds" % (episode.episode_id, cue), flush=True)
            return_code = self.backend.play(
                episode,
                should_stop=channel_changed,
                should_pause=menu_open,
                stop_after=cue,
            )
            if channel_changed():
                return episode, 0
            if return_code:
                return episode, return_code
            self._initial_broadcast_pending = False

        for clip in preroll:
            print(
                "Playing %s for %d: %s" % (clip.kind, clip.year, clip.path.name),
                flush=True,
            )
            return_code = self.backend.play(
                clip, should_stop=channel_changed, should_pause=menu_open
            )
            if channel_changed():
                return episode, 0
            if return_code:
                print(
                    "Skipping failed preroll %s (status %s)"
                    % (clip.path.name, return_code),
                    flush=True,
                )

        print(
            "%s %s - %s [%s]"
            % (
                "Resuming" if cue is not None and preroll else "Playing",
                episode.episode_id,
                episode.title,
                channel.name,
            ),
            flush=True,
        )
        self._initial_broadcast_pending = False
        result = self.backend.play(
            episode,
            should_stop=channel_changed,
            should_pause=menu_open,
            start_at=cue if cue is not None and preroll else None,
        )
        if self.future and not result and playing.channel_id == selected_channel_id and not channel_changed():
            self.future.completed(self.state_store, playing)
        return episode, result
