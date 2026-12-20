"""Small atomic state file shared by playback and future touch controls."""

from dataclasses import dataclass, replace
from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import tempfile


DEFAULT_CHANNEL_ID = "springfield-tv"


@dataclass(frozen=True)
class PlayerState:
    channel_id: str = DEFAULT_CHANNEL_ID
    recent_ids: tuple = ()
    menu_open: bool = False
    future_mode: str = ""
    future_recent: tuple = ()
    cooldown: int = 0
    dream_mode: str = ""
    dream_recent: tuple = ()

    @property
    def hidden_channel(self):
        # A random Dreamland visit can temporarily cover a manual Futurama session.
        if self.dream_mode:
            return "channel-0001"
        return "channel-3000" if self.future_mode else ""

    @property
    def modes(self):
        return self.future_mode, self.dream_mode


class StateStore:
    """Read and atomically replace persistent player state."""

    def __init__(self, path):
        self.path = Path(path)

    def load(self):
        with self._lock(exclusive=False):
            return self._load_unlocked()

    def _load_unlocked(self):
        if not self.path.is_file():
            return PlayerState()
        try:
            with self.path.open() as state_file:
                data = json.load(state_file)
            if not isinstance(data, dict):
                raise ValueError("invalid state")
            mode = data.get("future_mode", "")
            history = data.get("future_recent", [])
            dream_mode = data.get("dream_mode", "")
            dream_history = data.get("dream_recent", [])
            cooldown = data.get("cooldown", 0)
            channel_id = data.get("channel", DEFAULT_CHANNEL_ID)
            recent_ids = data.get("recent", [])
            menu_open = data.get("menu_open", False)
            if (
                mode not in ("", "manual", "random")
                or dream_mode not in ("", "manual", "random")
                or not isinstance(dream_history, list)
                or not all(isinstance(item, str) for item in dream_history)
                or not isinstance(history, list)
                or not all(isinstance(item, str) for item in history)
                or not isinstance(cooldown, int) or cooldown < 0
                or not isinstance(channel_id, str)
                or not isinstance(recent_ids, list)
                or not isinstance(menu_open, bool)
            ):
                raise ValueError("invalid state values")
            return PlayerState(
                channel_id, tuple(recent_ids), menu_open, mode, tuple(history),
                cooldown, dream_mode, tuple(dream_history),
            )
        except (OSError, ValueError):
            # State is convenience, not media. A partial write or manual edit
            # must never keep the television off the air.
            return PlayerState()

    def save(self, state):
        with self._lock(exclusive=True):
            self._save_unlocked(state)

    def _save_unlocked(self, state):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        descriptor, temporary_name = tempfile.mkstemp(
            prefix="state-", suffix=".json", dir=str(self.path.parent)
        )
        try:
            with os.fdopen(descriptor, "w") as temporary_file:
                json.dump(
                    {
                        "channel": state.channel_id,
                        "menu_open": state.menu_open,
                        "future_mode": state.future_mode,
                        "future_recent": list(state.future_recent),
                        "cooldown": state.cooldown,
                        "dream_mode": state.dream_mode,
                        "dream_recent": list(state.dream_recent),
                        "recent": list(state.recent_ids),
                    },
                    temporary_file,
                    indent=2,
                    sort_keys=True,
                )
                temporary_file.write("\n")
                temporary_file.flush()
                os.fsync(temporary_file.fileno())
            os.replace(temporary_name, str(self.path))
        except Exception:
            try:
                os.unlink(temporary_name)
            except OSError:
                pass
            raise

    @contextmanager
    def _lock(self, exclusive):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.with_suffix(self.path.suffix + ".lock").open("a+") as lock_file:
            operation = fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH
            fcntl.flock(lock_file.fileno(), operation)
            try:
                yield
            finally:
                fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)

    def _update(self, expected=None, expected_mode=None, **changes):
        with self._lock(exclusive=True):
            state = self._load_unlocked()
            # A touch selection wins over a finishing episode.
            if expected is not None and state != expected:
                return state
            if expected_mode is not None and state.modes != expected_mode:
                return state
            updated = replace(state, **changes)
            self._save_unlocked(updated)
            return updated

    def set_channel(self, channel_id):
        return self._update(channel_id=channel_id, future_mode="", dream_mode="")

    def set_menu_open(self, menu_open):
        return self._update(menu_open=bool(menu_open))

    def set_recent_ids(self, recent_ids):
        return self._update(recent_ids=tuple(recent_ids))

    def start_manual(self):
        return self._update(future_mode="manual", dream_mode="")

    def advance_hidden(self, state):
        if state.dream_mode:
            return self._update(expected=state, channel_id=DEFAULT_CHANNEL_ID,
                                future_mode="", dream_mode="")
        if state.future_mode:
            return self._update(expected=state, future_mode="", dream_mode="manual")
        return self._update(expected=state, future_mode="manual")

    def set_hidden_history(self, state, ids):
        key = "dream_recent" if state.dream_mode else "future_recent"
        return self._update(expected_mode=state.modes, **{key: tuple(ids)})

    def leave_hidden(self, state):
        return self._update(expected_mode=state.modes, future_mode="", dream_mode="")

    def intercept_dreamland(self, state):
        # A single intercepted Futurama episode has already finished.
        resume = "manual" if state.future_mode == "manual" else ""
        return self._update(expected_mode=state.modes, future_mode=resume, dream_mode="random")

    def finish_dreamland(self, state):
        return self._update(expected_mode=state.modes, dream_mode="")

    def finish_springfield(self, expected, intercept, cooldown):
        if intercept:
            return self._update(expected=expected, future_mode="random", cooldown=cooldown)
        if expected.cooldown:
            return self._update(expected=expected, cooldown=expected.cooldown - 1)
        return expected
