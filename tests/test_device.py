import rtmidi
from helpers import recording

from fifthwheel.device import (
    BankButton,
    DialAt,
    DialTurn,
    Key,
    MiniLab,
    Pad,
    Shift,
    decode,
    light_message,
)  # fmt: skip


def events(name):
    return [e for e in map(decode, recording(name)) if e is not None]


def test_recording_uses_every_control():
    seen = events("full_pass.log")
    assert {e.number for e in seen if isinstance(e, Pad)} == set(range(1, 17))
    assert {e.number for e in seen if isinstance(e, DialTurn)} == {1, 9}
    assert {e.number for e in seen if isinstance(e, DialAt)} == {*range(2, 9), *range(10, 17)}
    # The player turned the dials in order, so their first moves come in order too.
    order = [e.number for e in seen if isinstance(e, DialTurn | DialAt)]
    assert list(dict.fromkeys(order)) == list(range(1, 17))


def test_recording_presses_match_releases():
    down = set()
    for e in events("full_pass.log"):
        if isinstance(e, Pad):
            assert (e.number in down) != e.down
            (down.add if e.down else down.discard)(e.number)
    assert not down


def test_bank_button_presses_and_releases():
    seen = events("bank_and_mod.log")
    assert sum(isinstance(e, BankButton) for e in seen) == 24


def test_shift_as_the_real_minilab_sends_it():
    sent = "F0 00 20 6B 7F 42 02 00 00 2E 7F F7"
    assert decode(list(bytes.fromhex(sent))) == Shift(True)
    assert decode(list(bytes.fromhex(sent.replace("7F F7", "00 F7")))) == Shift(False)


def test_details():
    assert decode([0x90, 60, 100]) == Key(60, 100)
    assert decode([0x90, 60, 0]) == decode([0x80, 60, 0]) == Key(60, 0)
    # The strips could bend a safe note into a wrong one, so they do nothing.
    assert decode([0xE0, 0, 90]) is None
    assert decode([0xB0, 1, 127]) is None
    assert decode([0xB0, 112, 64]) is None
    assert decode([0xB0, 112, 62]) == DialTurn(1, -2)
    assert decode([0xA9, 36, 90]) is None  # pad pressure
    assert decode([0xB0, 99, 1]) is None
    assert decode([]) is None
    assert light_message(16, "white") == [
        0xF0, 0, 0x20, 0x6B, 0x7F, 0x42, 2, 0, 0x10, 0x7F, 0x7F, 0xF7,
    ]  # fmt: skip


def test_closing_gives_back_every_midi_connection(monkeypatch):
    opened = []

    class Port:
        def __init__(self, name):
            opened.append(self)

        def get_ports(self):
            return ["MiniLab"]

        def open_port(self, number): ...
        def ignore_types(self, sysex): ...

        def delete(self):
            opened.remove(self)

    monkeypatch.setattr("fifthwheel.device.rtmidi.MidiIn", Port)
    monkeypatch.setattr("fifthwheel.device.rtmidi.MidiOut", Port)
    minilab = MiniLab()
    assert minilab.check() and len(opened) == 3
    minilab.close()
    assert opened == []


def test_a_port_that_vanishes_during_the_look_does_no_harm(monkeypatch):
    class Scan:
        def __init__(self, name): ...

        def get_ports(self):
            raise rtmidi.InvalidPortError("error looking for port name!")

    monkeypatch.setattr("fifthwheel.device.rtmidi.MidiIn", Scan)
    assert MiniLab().check() is False
