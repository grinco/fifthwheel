"""What dials 1-16 have in common, and the press of dials 1 and 9."""

from dataclasses import dataclass


@dataclass
class Dial:
    label: str
    value: float  # 0 to 1
    low: int = 0
    high: int = 100
    position: int | None = None  # where the real dial is, once it has moved

    @property
    def number(self) -> int:
        return round(self.low + self.value * (self.high - self.low))

    def set(self, number: int) -> None:
        self.value = (number - self.low) / (self.high - self.low)

    def follow(self, position: int) -> float:
        """The value after the real dial moved, without jumping.

        The first reading only shows where the dial is. After that, each move covers the same
        share of the remaining range on both sides, so value and dial reach the ends together.
        """
        old, self.position = self.position, position
        if old is None or position == old:
            return self.value
        if position > old:
            # Rounding could otherwise end a hair above 1.
            return min(1.0, self.value + (1 - self.value) * (position - old) / (127 - old))
        return self.value * position / old


class Press:
    """Tells a quick tap of a dial from a press that was used for something else."""

    TAP_SECONDS = 0.5

    def __init__(self) -> None:
        self._since: float | None = None
        self._only_tapped = False

    @property
    def held(self) -> bool:
        return self._since is not None

    def down(self, now: float) -> None:
        self._since, self._only_tapped = now, True

    def used(self) -> None:
        self._only_tapped = False

    def up(self, now: float) -> bool:
        """True when it was only a tap."""
        since, tapped = self._since, self._only_tapped
        self.release()
        return tapped and since is not None and now - since < self.TAP_SECONDS

    def release(self) -> None:
        self._since, self._only_tapped = None, False
