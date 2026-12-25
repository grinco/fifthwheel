"""The drum beats. One bar each, split into 8 or 16 equal steps."""

from dataclasses import dataclass

BAR = 4  # beats in one bar of drums
LEAD_SECONDS = 0.02  # from asking for a beat to its first sound


@dataclass(frozen=True)
class Beat:
    name: str
    drums: str  # k kick, s snare, g soft snare, b kick and snare together
    ride: str = ""  # x where the ride cymbal plays; without it the hi-hat plays eight times
    swing: bool = False  # the second half of each beat comes late


BEATS = (
    Beat("Slow rock", "k-s-kks-"),
    Beat("Pop", "k-s-k-s-"),
    Beat("Ballad", "k---s---"),
    Beat("Driving", "k-skk-s-"),
    Beat("Shuffle", "k-s-k-s-", swing=True),
    Beat("Swing", "k-------", ride="x-xxx-xx", swing=True),
    Beat("Train", "kgsgkgsgkgsgkgsg"),
    Beat("Funk", "k-k-s--g-gk-s--g"),
    Beat("Disco", "k-b-k-b-"),
)
