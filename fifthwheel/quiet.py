"""Music and games go down during a call in Meet or Slack, and back after it. Pure logic, except for
`apply`.

PipeWire remembers one volume for each app and gives it to the app's next sound. So an app that is
closed during a call stays quiet until somebody turns it up again. What is owed to each app is
therefore kept in a file, and paid when the app is next heard at the volume it was turned down to.
"""

import logging
from collections import Counter
from collections.abc import Awaitable, Callable

from .apps import APPS, Apps
from .audio import CHROME, GAMES, SLACK, SPOTIFY, Desktop, Snapshot, Target
from .memory import Saved, is_number

log = logging.getLogger(__name__)

SHARE = 0.2  # of the volume an app had
SAME = 0.003  # two volumes this close are the same, only rounded; a dial's step is 0.008
LEAST = 0.02  # an app below this is as good as silent, and is left alone
LOUDEST = 1.5  # what a file can ask for; the desktop's own sliders end here
SETTLE_SECONDS = 0.5  # PipeWire gives a new sound its remembered volume a moment after it starts
GRACE_SECONDS = 15.0  # after a call, for a page that is loaded again or the next call
LOST_SECONDS = 60.0  # the same without the extension: the call may go on, or Chrome was closed
TRIES = 3  # to change one volume
# Never turned down, whichever dial they are on: a call is heard through them.
TALKING = (
    APPS[CHROME].names
    | APPS[SLACK].names
    | {"org.chromium.chromium", "brave", "com.brave.browser"}
    | {"msedge", "microsoft edge", "com.microsoft.edge"}
)
CHROMIUM = {"chromium", "chromium-browser"}  # some music players add one of these to their own name


def quiet_dials(apps: Apps) -> dict[int, str]:
    """The dials of Spotify and the games, also where the player moved one, with their labels."""
    return {
        number: app.label
        for number, app in apps.items()
        if number in (SPOTIFY, GAMES) or app.steam_games or app.names & APPS[SPOTIFY].names
    }


def _is_talking(sound: Target) -> bool:
    return bool(sound.names & TALKING) or (bool(sound.names) and sound.names <= CHROMIUM)


def _same(one: float, other: float) -> bool:
    return abs(one - other) <= SAME


class Quiet:
    def __init__(self, apps: Apps = APPS, on: bool = True, saved: object = None) -> None:
        self.on = on
        self.dials = quiet_dials(apps)
        self.held: set[int] = set()  # the dials with an app that is turned down now
        wrong: list[str] = []
        file = Saved(saved, wrong)
        # By app, the volumes it had. Each was turned down to SHARE of it, so that says which.
        self.owed: dict[str, list[float]] = file.get("owed", _is_owed, {})
        # The apps whose volume the player chose during this call.
        self.chosen: set[str] = set(file.get("chosen", _is_names, []))
        if wrong:
            log.warning("Volumes from before a call could not be used: %s", ", ".join(wrong))
        self._saved = self.settings()
        self._save_failed = False
        # In a call, waiting to see if it comes back, or neither. With something in the file this
        # start may be in the middle of a call.
        self._call, self._waiting = False, bool(self.owed or self.chosen)
        self._ended = 0.0  # when the last call ended; unknown at a start
        self._ours = set(self.owed)  # the apps turned down during this call
        # By the number of a sound, which is good for as long as it plays.
        self._first: dict[str, float] = {}  # when it was first seen
        self._seen: set[str] | None = None  # on other dials, and looked at once
        self._low: set[str] = set()  # seen turned down
        self._left: set[str] = set()  # left alone for the rest of the call
        self._tries: Counter[str] = Counter()
        self._playing: dict[int, set[str]] = {}  # by dial, the apps that played last
        self._wanted: dict[str, float] = {}  # by app, a turn of the dial not seen to work yet
        self.settling = False  # a sound is too new to be judged
        self._look_at: float | None = None  # when a new sound can be judged

    def settings(self) -> dict[str, object]:
        return {
            "owed": {app: list(levels) for app, levels in sorted(self.owed.items())},
            "chosen": sorted(self.chosen),
        }

    def words(self) -> str:
        """For the page."""
        names = ", ".join(self.dials[number] for number in sorted(self.held))
        return f"Turned down for the call: {names}." if names else ""

    # The call

    def follow(self, in_call: bool, lost: bool, now: float) -> bool:
        """Call it many times a second. True when it is time to look at the volumes."""
        before = (self._call, self._waiting)
        if in_call and self.on:
            self._call, self._waiting = True, False
        elif self._call or (self._waiting and not self._ended):
            self._call, self._waiting, self._ended = False, True, now
        elif self._waiting and now >= self._ended + (LOST_SECONDS if lost else GRACE_SECONDS):
            self._waiting = False
            for forgotten in (self.chosen, self._ours, self._left, self._low):
                forgotten.clear()
        due = self._look_at is not None and now >= self._look_at
        if due:
            self._look_at = None
        if before == (self._call, self._waiting):
            return due
        self._tries.clear()
        return True

    def end(self) -> None:
        """Fifthwheel stops, and nothing else would turn the apps up again."""
        self.on = False  # or news from the call would turn them down once more
        self._call = self._waiting = False
        self._tries.clear()

    def turned(self, number: int, level: float) -> None:
        """The player turned a dial, which decides, whatever volume it lands on.

        The sound may have ended a moment ago. Then the app's next one gets this volume.
        """
        if self._call or self._waiting:
            for app in self._playing.get(number, ()):
                self.chosen.add(app)
                self._wanted[app] = level

    # The volumes

    def update(self, snapshot: Snapshot | None, now: float) -> list[tuple[Target, float]]:
        """The volumes to change, after a look at what is true now."""
        self.held, self.settling = set(), False
        if snapshot is None:
            return []
        sounds = [(n, t) for n, found in snapshot.items() if n >= CHROME for t in found if t.app]
        playing = {t.id for _, t in sounds}
        if self._seen is None:
            self._seen = set(playing)  # those that played before Fifthwheel started
        self._forget_ended(self._seen, playing, now)
        owed = {app: list(levels) for app, levels in self.owed.items()}
        ours = set(self._ours)
        heard: set[str] = set()  # apps that can be judged
        low: set[str] = set()  # apps with a sound that is still turned down, or may be
        changes = []
        now_playing: dict[int, set[str]] = {}
        for number, sound in sounds:
            talking = _is_talking(sound)
            mine = number in self.dials and not talking
            if mine:
                now_playing.setdefault(number, set()).add(sound.app)
            if now - self._first[sound.id] < SETTLE_SECONDS:
                due = self._first[sound.id] + SETTLE_SECONDS
                self._look_at = min(due, self._look_at or due)
                self.settling = True
                low.add(sound.app)
                continue
            before = min(
                (b for b in owed.get(sound.app, []) if _same(sound.level, b * SHARE)),
                key=lambda b: abs(sound.level - b * SHARE),
                default=None,
            )
            if not mine:
                # Another app with the same place in PipeWire's memory: it got the low volume too.
                if sound.id not in self._seen:
                    self._seen.add(sound.id)
                    if before and not talking:
                        changes += self._change(sound, before)
                continue
            heard.add(sound.app)
            if sound.id in self._left:
                self._choose(sound)
            elif before and sound.app in self._wanted:
                if not _same(sound.level, self._wanted[sound.app]):
                    low.add(sound.app)
                    changes += self._change(sound, self._wanted[sound.app])
                elif self._call or self._waiting:
                    self._left.add(sound.id)
            elif before:
                low.add(sound.app)
                if self._call or self._waiting:
                    self.held.add(number)
                    self._low.add(sound.id)
                    self._ours.add(sound.app)
                else:
                    changes += self._change(sound, before)
            elif self._call or self._waiting:
                changes += self._judge(sound, owed.get(sound.app, []), sound.app in ours)
        self._playing |= now_playing
        for app in heard - low:
            self._wanted.pop(app, None)
            if app in self.chosen or not (self._call or self._waiting):
                self.owed.pop(app, None)
        return changes

    def _judge(self, sound: Target, owed: list[float], ours: bool) -> list[tuple[Target, float]]:
        """A sound that is not turned down, in a call or shortly after it."""
        back = any(_same(sound.level, before) for before in owed)
        if sound.id in self._low or (ours and not back):
            self._left.add(sound.id)  # turned by the player in the desktop
            self._choose(sound)
        elif not self._call or sound.app in self.chosen:
            pass
        elif sound.level < LEAST:
            self._left.add(sound.id)
        else:
            before = min(sound.level, LOUDEST)
            if sound.app not in self._ours:  # what is left from an earlier call is out of date
                self._ours.add(sound.app)
                self.owed[sound.app] = []
            if not any(_same(before, other) for other in self.owed.get(sound.app, [])):
                self.owed.setdefault(sound.app, []).append(before)
            return self._change(sound, before * SHARE)
        return []

    def _choose(self, sound: Target) -> None:
        if (self._call or self._waiting) and sound.level >= LEAST:
            self.chosen.add(sound.app)

    def _change(self, sound: Target, level: float) -> list[tuple[Target, float]]:
        self._tries[sound.id] += 1
        return [(sound, level)] if self._tries[sound.id] <= TRIES else []

    def _forget_ended(self, seen: set[str], playing: set[str], now: float) -> None:
        self._first = {id: self._first.get(id, now) for id in playing}
        for ids in (seen, self._low, self._left):
            ids.intersection_update(playing)
        for id in set(self._tries) - playing:
            del self._tries[id]

    async def apply(
        self,
        audio: Desktop,
        snapshot: Snapshot | None,
        now: float,
        save: Callable[[dict[str, object]], Awaitable[None]],
    ) -> bool:
        """Turns down only what is safely in the file. True when a volume was changed."""
        changes = self.update(snapshot, now)
        settings = self.settings()
        if settings != self._saved:
            try:
                await save(settings)
                self._saved, self._save_failed = settings, False
            except OSError as error:
                if not self._save_failed:
                    log.warning("Music and games are not turned down for a call: %s", error)
                self._save_failed = True
                changes = [(sound, level) for sound, level in changes if level > sound.level]
        for sound, level in changes:
            await audio.set_level(sound, level)
        return bool(changes)


def _is_names(value: object) -> bool:
    return isinstance(value, list) and all(isinstance(name, str) for name in value)


def _is_owed(value: object) -> bool:
    return isinstance(value, dict) and all(
        isinstance(levels, list) and all(is_number(level, LEAST, LOUDEST) for level in levels)
        for levels in value.values()
    )
