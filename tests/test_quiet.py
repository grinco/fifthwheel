"""Music and games during a call. Only a made-up PipeWire, or the private one of conftest.py."""

import asyncio
import json
import time
from unittest.mock import Mock

import aiohttp
import pytest
from helpers import FakeSound
from test_app import running, until

import fifthwheel.app as program
from fifthwheel.apps import APPS, App
from fifthwheel.audio import CHROME, GAMES, MIC, OTHERS, SLACK, SPEAKERS, SPOTIFY, Audio, Target
from fifthwheel.calendar_reader import Meeting
from fifthwheel.device import DialAt, decode
from fifthwheel.focus import BREAK, FOCUS
from fifthwheel.meet import ORIGIN
from fifthwheel.quiet import GRACE_SECONDS, LOST_SECONDS, SETTLE_SECONDS, TRIES, Quiet, quiet_dials

STEP = 0.05


class PipeWire:
    """It remembers one volume for each app, and gives it to a new sound a moment too late."""

    def __init__(self):
        self.apps = APPS
        self.sounds, self.memory, self.writes = {}, {}, []
        self.next, self.answers, self.obeys = 100, True, True
        self.late, self.names = [], {}

    def play(self, app, dial=SPOTIFY, level=None, names=None):
        self.next += 1
        id = str(self.next)
        if level is not None:
            self.memory[app] = level
        self.sounds[id] = [dial, app, 1.0]
        self.names[id] = frozenset(names or {app.lower()})
        self.late.append((id, self.memory.setdefault(app, 1.0)))
        return id

    def settle(self):
        for id, level in self.late:
            if id in self.sounds:
                self.sounds[id][2] = level
        self.late.clear()

    def turn(self, id, level):
        self.sounds[id][2] = self.memory[self.sounds[id][1]] = round(level * 65536) / 65536

    def level(self, id):
        return round(self.sounds[id][2], 3)

    async def read(self):
        if not self.answers:
            return None
        found = {number: [] for number in range(MIC, OTHERS + 1)}
        found[MIC] = [Target("source", "mic", 0.8, False)]
        found[SPEAKERS] = [Target("sink", "speakers", 0.5, False)]
        for id, (dial, app, level) in self.sounds.items():
            found[dial].append(
                Target("sink-input", id, level, False, id, self.names[id], f"name:{app}")
            )
        return found

    async def set_level(self, target, level):
        assert target.kind == "sink-input"
        self.writes.append((target.id, round(level, 3)))
        if self.obeys and target.id in self.sounds:
            self.turn(target.id, level)

    async def set_muted(self, *_):
        raise AssertionError("a mute was changed")


class Desk:
    """Time, a call and the app's part between them. It looks when the real app would."""

    def __init__(self, pipewire=None, file=None, **settings):
        self.pipewire = pipewire or PipeWire()
        self.file = file
        self.quiet = Quiet(saved=file, **settings)
        self.now, self.calls, self.lost, self.disk = 1000.0, 0, False, True

    async def save(self, settings):
        if not self.disk:
            raise OSError("full")
        self.file = json.loads(json.dumps(settings))

    async def run(self, seconds, **call):
        vars(self).update(call)
        for step in range(round(seconds / STEP)):
            self.quiet.follow(self.calls > 0, self.lost, self.now)
            await self.look()
            if step == 1:
                self.pipewire.settle()
            self.now += STEP

    async def look(self):
        snapshot = await self.pipewire.read()
        return await self.quiet.apply(self.pipewire, snapshot, self.now, self.save)

    def restarted(self, **settings):
        """As after a crash: only the file is left."""
        return Desk(self.pipewire, self.file, **settings)


@pytest.fixture
async def desk():
    """Spotify plays at 80%, a game at 50%, and there is no call."""
    desk = Desk()
    desk.song = desk.pipewire.play("Spotify", level=0.8)
    desk.game = desk.pipewire.play("Game", GAMES, 0.5)
    await desk.run(2)
    assert not desk.pipewire.writes
    return desk


AFTER = GRACE_SECONDS + 1


async def test_down_in_a_call_and_back_after_it(desk):
    level = desk.pipewire.level
    others = [desk.pipewire.play(a, d, 0.6) for a, d in
              (("Chrome", CHROME), ("Slack", SLACK), ("VLC", OTHERS))]  # fmt: skip
    await desk.run(2)
    assert desk.quiet.words() == ""
    await desk.run(2, calls=1)
    assert (level(desk.song), level(desk.game)) == (0.16, 0.1)
    assert desk.quiet.words() == "Turned down for the call: Spotify, Games."
    await desk.run(AFTER, calls=0)
    assert (level(desk.song), level(desk.game)) == (0.8, 0.5)
    assert desk.quiet.words() == ""
    assert [level(other) for other in others] == [0.6] * 3
    assert len(desk.pipewire.writes) == 4  # each one once down and once up
    assert desk.file == {"owed": {}, "chosen": []}


async def test_every_call_does_it_again(desk):
    for _ in range(5):
        await desk.run(2, calls=1)
        assert desk.pipewire.level(desk.song) == 0.16
        await desk.run(AFTER, calls=0)
        assert desk.pipewire.level(desk.song) == 0.8


@pytest.mark.parametrize("new", [0.5, 0.05, 0.17, 0.8, 0.0])
async def test_a_volume_changed_in_the_desktop_stays(desk, new):
    await desk.run(2, calls=1)
    desk.pipewire.turn(desk.song, new)
    await desk.run(1)
    del desk.pipewire.sounds[desk.song]
    song = desk.pipewire.play("Spotify")  # the next song is not turned down either
    await desk.run(2)
    assert desk.pipewire.level(song) == new
    await desk.run(AFTER, calls=0)
    assert (desk.pipewire.level(song), desk.pipewire.level(desk.game)) == (new, 0.5)
    await desk.run(2, calls=1)  # the choice was for that call only
    assert desk.pipewire.level(song) == pytest.approx(new * 0.2, abs=0.001)


async def test_the_dial_decides_even_for_the_same_volume(desk):
    await desk.run(2, calls=1)
    desk.quiet.turned(SPOTIFY, 0.161)
    desk.pipewire.turn(desk.song, 0.161)
    await desk.run(1)
    assert desk.quiet.words() == "Turned down for the call: Games."
    await desk.run(AFTER, calls=0)
    assert desk.pipewire.level(desk.song) == 0.161


@pytest.mark.parametrize("wanted", [0.5, 0.8, 0.16, 0.0])
@pytest.mark.parametrize("ends", ["before the turn", "before the write", "after the write"])
@pytest.mark.parametrize("next_song", ["in the call", "after it"])
async def test_a_turn_as_the_song_ends_counts_for_the_next(desk, wanted, ends, next_song):
    await desk.run(2, calls=1)
    old = desk.pipewire.sounds.pop(desk.song)
    if ends == "before the turn":  # the app looked while the dial turned
        await desk.look()
    desk.quiet.turned(SPOTIFY, wanted)
    if ends == "after the write":
        desk.pipewire.sounds[desk.song] = old
        desk.pipewire.turn(desk.song, wanted)
        del desk.pipewire.sounds[desk.song]
    await desk.run(1)
    if next_song == "after it":
        await desk.run(AFTER, calls=0)
    song = desk.pipewire.play("Spotify")
    await desk.run(2)
    assert desk.pipewire.level(song) == wanted
    await desk.run(AFTER, calls=0)
    assert desk.pipewire.level(song) == wanted
    assert desk.pipewire.level(desk.game) == 0.5
    await desk.run(2, calls=1)  # the choice was for that call only
    assert desk.pipewire.level(song) == pytest.approx(wanted * 0.2, abs=0.001)


async def test_a_turn_that_fails_at_first_is_made_again(desk):
    await desk.run(2, calls=1)
    desk.quiet.turned(SPOTIFY, 0.5)  # and nothing changed
    await desk.run(1)
    assert desk.pipewire.level(desk.song) == 0.5


async def test_an_old_turn_does_not_come_back(desk):
    await desk.run(2, calls=1)
    desk.quiet.turned(SPOTIFY, 0.5)
    desk.pipewire.turn(desk.song, 0.5)
    await desk.run(AFTER, calls=0)
    desk.pipewire.turn(desk.song, 1.0)
    await desk.run(2, calls=1)
    assert desk.pipewire.level(desk.song) == 0.2


async def test_a_change_before_the_call_is_not_a_change_during_it(desk):
    desk.quiet.turned(SPOTIFY, 0.6)
    desk.pipewire.turn(desk.song, 0.6)
    await desk.run(1)
    await desk.run(1, calls=1)
    assert desk.pipewire.level(desk.song) == 0.12


async def test_a_silent_app_turned_up_in_the_call_stays_up(desk):
    desk.pipewire.turn(desk.song, 0)
    await desk.run(1, calls=1)
    assert [id for id, _ in desk.pipewire.writes] == [desk.game]
    second = desk.pipewire.play("Spotify", level=0.5)
    await desk.run(2)
    assert desk.pipewire.level(second) == 0.1
    desk.pipewire.turn(desk.song, 0.4)
    await desk.run(1)
    assert desk.pipewire.level(desk.song) == 0.4


async def test_the_next_song_goes_down_once(desk):
    await desk.run(2, calls=1)
    for _ in range(3):
        del desk.pipewire.sounds[desk.song]
        await desk.run(1)
        desk.song = desk.pipewire.play("Spotify")
        await desk.run(2)
        assert desk.pipewire.level(desk.song) == 0.16
    del desk.pipewire.sounds[desk.song]
    desk.song = desk.pipewire.play("Spotify", level=0.8)  # an app that sets its own volume
    await desk.run(2)
    assert desk.pipewire.level(desk.song) == 0.16
    await desk.run(AFTER, calls=0)
    assert desk.pipewire.level(desk.song) == 0.8


async def test_an_app_that_starts_in_the_call_is_judged_once_its_volume_is_there(desk):
    await desk.run(1, calls=1)
    late = desk.pipewire.play("Another game", GAMES, 0.4)
    await desk.run(SETTLE_SECONDS / 2)
    assert desk.pipewire.level(late) == 0.4
    await desk.run(1)
    assert desk.pipewire.level(late) == 0.08
    await desk.run(AFTER, calls=0)
    assert desk.pipewire.level(late) == 0.4


@pytest.mark.parametrize("on", [True, False])
async def test_an_app_closed_in_the_call_is_put_right_when_it_plays_again(desk, on):
    """Also days later, and with the feature turned off by then."""
    await desk.run(2, calls=1)
    del desk.pipewire.sounds[desk.song]
    await desk.run(AFTER, calls=0)
    assert desk.file["owed"] == {"name:Spotify": [0.8]}
    later = desk.restarted(on=on)
    await later.run(AFTER)
    song = later.pipewire.play("Spotify")
    await later.run(2)
    assert later.pipewire.level(song) == 0.8
    assert later.file["owed"] == {}


async def test_an_app_changed_since_the_call_is_left_alone(desk):
    await desk.run(2, calls=1)
    del desk.pipewire.sounds[desk.song]
    later = desk.restarted()
    await later.run(AFTER)
    song = later.pipewire.play("Spotify", level=0.3)
    await later.run(2)
    assert (later.pipewire.level(song), later.file["owed"]) == (0.3, {})
    later.pipewire.turn(song, 0.16)
    await later.run(2)
    assert later.pipewire.level(song) == 0.16


async def test_an_old_debt_does_not_stop_the_next_call(desk):
    await desk.run(2, calls=1)
    del desk.pipewire.sounds[desk.song]
    await desk.run(AFTER, calls=0)
    await desk.run(1, calls=1)
    song = desk.pipewire.play("Spotify", level=0.5)
    await desk.run(2)
    assert desk.pipewire.level(song) == 0.1
    assert desk.file["owed"]["name:Spotify"] == [0.5]
    await desk.run(AFTER, calls=0)
    assert desk.pipewire.level(song) == 0.5


async def test_the_number_of_a_sound_is_used_again(desk):
    """As after PipeWire starts again. It is a new sound, so its volume may come late."""
    await desk.run(2, calls=1)
    game = desk.pipewire.sounds.pop(desk.game)
    await desk.run(1)
    desk.pipewire.sounds[desk.game] = [*game[:2], 0.5]
    await desk.run(1)
    assert desk.pipewire.level(desk.game) == 0.1
    assert not desk.file["chosen"]


async def test_another_app_that_got_the_low_volume_from_pipewire(desk):
    """PipeWire has one volume for all apps that say they play music."""
    old = desk.pipewire.play("Spotify", OTHERS, 0.8)
    await desk.run(1)
    desk.pipewire.turn(old, 0.16)
    await desk.run(1, calls=1)
    new = desk.pipewire.play("Spotify", OTHERS)
    await desk.run(2)
    assert desk.pipewire.level(new) == 0.8
    assert desk.pipewire.level(old) == 0.16  # set by the player
    desk.pipewire.turn(new, 0.16)
    await desk.run(2)
    assert desk.pipewire.level(new) == 0.16
    later = desk.restarted()
    await later.run(AFTER)
    assert (later.pipewire.level(new), later.pipewire.level(old)) == (0.16, 0.16)


@pytest.mark.parametrize(
    ("gap", "lost", "goes_up"),
    [
        (GRACE_SECONDS - 1, False, False),
        (GRACE_SECONDS + 1, False, True),
        (LOST_SECONDS - 1, True, False),
        (LOST_SECONDS + 1, True, True),
    ],
)
async def test_a_short_gap_does_not_pump(desk, gap, lost, goes_up):
    await desk.run(2, calls=1)
    desk.pipewire.writes.clear()
    await desk.run(gap, calls=0, lost=lost)
    assert (desk.pipewire.level(desk.song) == 0.8) == goes_up
    await desk.run(2, calls=1, lost=False)
    assert desk.pipewire.level(desk.song) == 0.16
    assert bool(desk.pipewire.writes) == goes_up


async def test_a_crash_and_the_call_goes_on(desk):
    await desk.run(2, calls=1)
    desk.pipewire.turn(desk.game, 0.4)  # the player's choice
    await desk.run(1)
    desk.pipewire.writes.clear()
    later = desk.restarted()
    await later.run(5)
    await later.run(5, calls=1)
    assert not later.pipewire.writes
    await later.run(AFTER, calls=0)
    level = later.pipewire.level
    assert (level(desk.song), level(desk.game)) == (0.8, 0.4)


async def test_a_change_while_fifthwheel_was_not_running_stays(desk):
    await desk.run(2, calls=1)
    later = desk.restarted()
    desk.pipewire.turn(desk.song, 0.4)
    await later.run(2, calls=1)
    assert desk.pipewire.level(desk.song) == 0.4
    await later.run(AFTER, calls=0)
    assert desk.pipewire.level(desk.song) == 0.4


@pytest.mark.parametrize(
    "file",
    [
        None, 3, [], {"owed": 3}, {"owed": {"name:Spotify": 1.0}}, {"chosen": "Spotify"},
        {"owed": {"name:Spotify": [50]}}, {"owed": {"name:Spotify": [float("nan")]}},
        {"owed": {"name:Spotify": ["1"]}}, {"owed": {"name:Spotify": [True, None]}},
        {"owed": {"name:Spotify": [1.0]}, "chosen": [[]]},  # 20% of 100% is not what it has
    ],
)  # fmt: skip
async def test_a_wrong_file_changes_nothing(file):
    desk = Desk(file=file)
    song = desk.pipewire.play("Spotify", level=0.16)
    await desk.run(AFTER)
    assert desk.pipewire.level(song) == 0.16
    assert not desk.pipewire.writes


async def test_nothing_goes_down_that_is_not_in_the_file(desk, caplog):
    desk.disk = False
    await desk.run(2, calls=1)
    assert not desk.pipewire.writes
    assert len(caplog.records) == 1
    assert desk.quiet.words() == ""  # and the page does not say that something did


async def test_a_volume_that_does_not_obey_is_not_tried_forever(desk):
    desk.pipewire.obeys = False
    await desk.run(2, calls=1)
    assert len(desk.pipewire.writes) == 2 * TRIES
    assert desk.quiet.words() == ""
    desk.pipewire.obeys = True
    await desk.run(AFTER, calls=0)
    await desk.run(2, calls=1)
    assert desk.pipewire.level(desk.song) == 0.16


async def test_no_answer_for_a_moment_changes_nothing(desk):
    await desk.run(2, calls=1)
    desk.pipewire.writes.clear()
    desk.pipewire.answers = False
    await desk.run(2)
    desk.pipewire.answers = True
    await desk.run(2)
    assert not desk.pipewire.writes
    assert desk.quiet.words()


async def test_two_sounds_of_one_app_each_get_their_own_volume_back(desk):
    second = desk.pipewire.play("Spotify")
    await desk.run(1)
    desk.pipewire.turn(second, 0.4)
    await desk.run(1, calls=1)
    level = desk.pipewire.level
    assert (level(desk.song), level(second)) == (0.16, 0.08)
    await desk.run(AFTER, calls=0)
    assert (level(desk.song), level(second)) == (0.8, 0.4)


async def test_turned_off_it_does_nothing(desk):
    desk = desk.restarted(on=False)
    await desk.run(2, calls=1)
    await desk.run(AFTER, calls=0)
    assert not desk.pipewire.writes


@pytest.mark.parametrize("name", ["Chrome", "Slack"])
async def test_what_a_call_is_heard_through_stays_even_on_the_spotify_dial(name):
    desk = Desk(apps=APPS | {SPOTIFY: App(name, frozenset({name.lower()})), CHROME: App("None")})
    call = desk.pipewire.play(name, SPOTIFY)
    await desk.run(2, calls=1)
    assert desk.pipewire.level(call) == 1.0


@pytest.mark.parametrize(
    ("names", "level"),
    [
        ({"chromium"}, 1.0),
        ({"chromium-browser", "chromium"}, 1.0),
        ({"com.brave.browser", "brave"}, 1.0),
        ({"some-player", "chromium"}, 0.2),  # built with Chromium, but not a browser
    ],
)
async def test_a_browser_and_a_player_built_with_one(desk, names, level):
    sound = desk.pipewire.play("Other", names=names)
    await desk.run(2, calls=1)
    assert desk.pipewire.level(sound) == level


async def test_chrome_is_not_even_turned_up(desk):
    await desk.run(2, calls=1)
    chrome = desk.pipewire.play("Spotify", CHROME, names={"chrome"})
    await desk.run(2)
    assert desk.pipewire.level(chrome) == 0.16


async def test_news_from_the_call_during_a_stop(desk):
    await desk.run(2, calls=1)
    desk.quiet.end()
    await desk.run(2)  # the call goes on
    assert (desk.pipewire.level(desk.song), desk.pipewire.level(desk.game)) == (0.8, 0.5)


def test_the_dials_the_player_moved_them_to():
    assert quiet_dials(APPS) == {SPOTIFY: "Spotify", GAMES: "Games"}
    moved = APPS | {GAMES: App("Not used"), SLACK: App("Steam", steam_games=True)}
    assert sorted(quiet_dials(moved)) == [SPOTIFY, GAMES, SLACK]
    assert CHROME in quiet_dials(APPS | {CHROME: APPS[SPOTIFY], SPOTIFY: App("Not used")})


@pytest.mark.parametrize(("wanted", "mac"), [(True, False), (False, False), (True, True)])
async def test_the_setting_reaches_the_running_app(monkeypatch, wanted, mac, tmp_path):
    monkeypatch.setattr(program, "MiniLab", Mock())  # opens no MIDI port
    monkeypatch.setattr("fifthwheel.system.MAC", mac)
    app = program.Fifthwheel(FakeSound(), port=0, data=tmp_path, quiet=wanted)
    assert app.quiet.on == (wanted and not mac)


# The whole app, with a private PipeWire. It has no WirePlumber, so nothing is remembered there.


def spotify(desktop):
    text = desktop.pactl("-f", "json", "list", "sink-inputs")
    (sound,) = json.loads(text)
    return sound["volume"]["front-left"]["value_percent"], sound["mute"]


@pytest.fixture
def private(desktop, monkeypatch):
    monkeypatch.setattr("fifthwheel.quiet.GRACE_SECONDS", 0.5)
    desktop.play("Spotify", "spotify")
    index = desktop.pactl("list", "short", "sink-inputs").split()[0]
    desktop.pactl("set-sink-input-volume", index, "70%")
    desktop.pactl("set-sink-input-mute", index, "1")
    desktop.index = index
    return desktop


DIAL_12 = next(n for n in range(128) if decode([0xB0, n, 5]) == DialAt(12, 5))
IN_CALL = [{"mic": "off", "camera": "off", "hand": "off"}]


async def in_call(session, app):
    url = f"http://127.0.0.1:{app.display.port}/extension"
    chrome = await session.ws_connect(url, origin=ORIGIN)
    await chrome.send_json({"calls": IN_CALL})
    return chrome


async def test_a_call_through_the_whole_app(private, unused_tcp_port, tmp_path):
    audio = Audio(private.server)
    async with (
        running(unused_tcp_port, audio, data=tmp_path) as (app, fake),
        aiohttp.ClientSession() as session,
    ):
        chrome = await in_call(session, app)
        await until(lambda: spotify(private) == ("14%", True))
        await until(lambda: app.view()["quiet"] == "Turned down for the call: Spotify.")
        assert json.loads((tmp_path / "quiet.json").read_text())["owed"]
        await chrome.send_json({"calls": []})
        await until(lambda: spotify(private) == ("70%", True))
        await until(lambda: app.view()["quiet"] == "")

        await chrome.send_json({"calls": IN_CALL})
        await until(lambda: spotify(private) == ("14%", True))
        for position in (20, 40, 60, 80):  # dial 12
            fake.keys.send_message([0xB0, DIAL_12, position])
            await asyncio.sleep(0.05)
        await until(lambda: "application.name:Spotify" in app.quiet.chosen)
        chosen = spotify(private)
        assert chosen != ("14%", True)
        assert app.view()["quiet"] == ""
    assert spotify(private) == chosen


async def test_a_huddle_in_slack_does_what_a_meet_call_does(
    private, unused_tcp_port, tmp_path, monkeypatch
):
    """Everything that acts on a call, in the running app. The test plays the extension."""
    monkeypatch.setattr("fifthwheel.modes.IGNORE_SECONDS", 0)
    opened, chimes = [], []
    monkeypatch.setattr("fifthwheel.next_meeting.open_link", opened.append)
    private.play("Chrome", "chrome")
    private.play("Slack", "slack")

    def volumes():
        sounds = json.loads(private.pactl("-f", "json", "list", "sink-inputs"))
        return {
            s["properties"]["application.name"]: s["volume"]["front-left"]["value_percent"]
            for s in sounds
        }

    before = volumes()
    assert before["Spotify"] == "70%"
    async with (
        running(unused_tcp_port, Audio(private.server), data=tmp_path) as (app, fake),
        aiohttp.ClientSession() as session,
    ):
        monkeypatch.setattr(app.synth, "chime", chimes.append)
        soon = time.time() + 300
        app.meeting.meetings = [Meeting(soon, soon + 60, "https://meet.google.com/abc-defg-hij")]
        assert app.call.pads()[4].label == "Join Meet"
        url = f"http://127.0.0.1:{unused_tcp_port}/extension"
        chrome = await session.ws_connect(url, origin=ORIGIN)
        await chrome.send_json({"calls": []})  # Slack is open, without a huddle
        await until(lambda: app.link._open)
        await asyncio.sleep(1)
        assert app.modes.current is app.jam
        assert (volumes(), app.view()["call"]["timer"]) == (before, "")
        await chrome.send_json({"calls": [IN_CALL[0] | {"site": "Slack", "hand": "none"}]})
        await until(lambda: app.modes.current is app.call)
        await until(lambda: volumes()["Spotify"] == "14%")
        assert volumes() == before | {"Spotify": "14%"}
        assert app.view()["call"]["timer"] == "Call: 0 min"

        pad = app.call.pads()[4]
        assert (pad.colour, pad.role, pad.label) == ("off", "Not in Slack", "Raise hand")
        fake.pad(4)
        await until(lambda: "cannot raise a hand in Slack" in app.call.notice)
        assert not opened

        focus = app.code.focus
        focus.focus.set(1)
        focus.running, focus._length, focus._since = FOCUS, 5, -1e9
        await until(lambda: focus.running == BREAK)
        assert not chimes

        await chrome.send_json({"calls": []})
        await until(lambda: app.modes.current is app.jam)
        await until(lambda: volumes() == before)


async def test_stopping_in_a_call_turns_it_up_again(private, unused_tcp_port, tmp_path):
    async with (
        running(unused_tcp_port, Audio(private.server), data=tmp_path) as (app, _fake),
        aiohttp.ClientSession() as session,
    ):
        _chrome = await in_call(session, app)  # the call lasts as long as this is kept
        await until(lambda: spotify(private)[0] == "14%")
    assert spotify(private) == ("70%", True)
    assert json.loads((tmp_path / "quiet.json").read_text())["owed"] == {}


@pytest.mark.parametrize("fails", ["the first look", "every look"])
async def test_stopping_while_the_audio_system_does_not_answer(
    private, unused_tcp_port, tmp_path, monkeypatch, fails
):
    audio = Audio(private.server)
    read, failed = audio.read, []
    async with (
        running(unused_tcp_port, audio, data=tmp_path) as (app, _fake),
        aiohttp.ClientSession() as session,
    ):
        _chrome = await in_call(session, app)
        await until(lambda: spotify(private)[0] == "14%")

        async def bad_read():
            if app.quiet.on or (failed and fails == "the first look"):
                return await read()
            failed.append(time.monotonic())
            return None

        monkeypatch.setattr(audio, "read", bad_read)
    assert failed
    assert spotify(private)[0] == ("70%" if fails == "the first look" else "14%")
    assert failed[-1] - failed[0] <= program.QUIET_STOP_SECONDS


async def test_a_dial_without_a_sound_changes_nothing(private, unused_tcp_port, tmp_path):
    """The page says Idle. The next song is turned down like any other."""
    async with (
        running(unused_tcp_port, Audio(private.server), data=tmp_path) as (app, fake),
        aiohttp.ClientSession() as session,
    ):
        _chrome = await in_call(session, app)
        await until(lambda: spotify(private)[0] == "14%")
        private.apps.pop().kill()
        await until(lambda: not app.mixer.channels[SPOTIFY].targets)
        for position in (20, 40, 60, 80):
            fake.keys.send_message([0xB0, DIAL_12, position])
        await until(lambda: app.mixer.channels[SPOTIFY].dial.position == 80)
        assert not app.mixer.pending
        assert not app.quiet.chosen
        private.play("Spotify", "spotify")
        index = private.pactl("list", "short", "sink-inputs").split()[0]
        private.pactl("set-sink-input-volume", index, "14%")  # as WirePlumber does
        await until(lambda: app.view()["quiet"])
        assert spotify(private)[0] == "14%"


async def test_a_start_after_a_crash_in_a_call(private, unused_tcp_port, tmp_path):
    owed = {"application.name:Spotify": [0.7]}
    (tmp_path / "quiet.json").write_text(json.dumps({"owed": owed, "chosen": []}))
    private.pactl("set-sink-input-volume", private.index, "14%")
    async with running(unused_tcp_port, Audio(private.server), data=tmp_path):
        await until(lambda: spotify(private) == ("70%", True))
