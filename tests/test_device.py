from helpers import recording

from fifthwheel.device import (
    BankButton,
    Bend,
    DialAt,
    DialTurn,
    Key,
    Modulation,
    Pad,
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


def test_bank_button_counts_presses_only():
    seen = events("bank_and_mod.log")
    assert sum(isinstance(e, BankButton) for e in seen) == 12
    assert any(isinstance(e, Modulation) and e.value == 127 for e in seen)


def test_details():
    assert decode([0x90, 60, 100]) == Key(60, 100)
    assert decode([0x90, 60, 0]) == decode([0x80, 60, 0]) == Key(60, 0)
    assert decode([0xE0, 0, 64]) == Bend(0)
    assert decode([0xE0, 127, 127]) == Bend(8191)
    assert decode([0xB0, 112, 64]) is None
    assert decode([0xB0, 112, 62]) == DialTurn(1, -2)
    assert decode([0xA9, 36, 90]) is None  # pad pressure
    assert decode([0xB0, 99, 1]) is None
    assert decode([]) is None
    assert light_message(16, "white") == [
        0xF0, 0, 0x20, 0x6B, 0x7F, 0x42, 2, 0, 0x10, 0x7F, 0x7F, 0xF7,
    ]  # fmt: skip
