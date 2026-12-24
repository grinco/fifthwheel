"""A dial's value, which can differ from where the real dial points."""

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
            return self.value + (1 - self.value) * (position - old) / (127 - old)
        return self.value * position / old
