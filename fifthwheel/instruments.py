"""The instruments the keys can play."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Instrument:
    name: str
    program: int  # its General MIDI number, counted from 0
    balance: float = 1.0  # softens the hit, so that all are about equally loud


INSTRUMENTS = (
    Instrument("Piano", 0),
    Instrument("Electric piano", 4),
    Instrument("Organ", 16),
    Instrument("Strings", 48),
    Instrument("Vibraphone", 11, balance=0.8),
    Instrument("Synth lead", 80),
)
