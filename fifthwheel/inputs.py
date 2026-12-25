"""Which inputs there are, who listens to them, and how late sound goes out and comes in.

Pure functions, which read what `pactl` and `pw-dump` say.
"""

from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

OWN_NAME = "fifthwheel-voice"  # how our own recording is called in PipeWire
# The names of channels in pactl, and in pw-record. "aux3" is AUX3.
NO_SOURCE = 0xFFFFFFFF  # what pactl says of a recording that is not linked yet
CHANNELS = {
    "mono": "MONO", "front-left": "FL", "front-right": "FR", "front-center": "FC", "lfe": "LFE",
    "rear-left": "RL", "rear-right": "RR", "rear-center": "RC", "side-left": "SL",
    "side-right": "SR", "front-left-of-center": "FLC", "front-right-of-center": "FRC",
}  # fmt: skip


@dataclass(frozen=True)
class Input:
    name: str  # for the player, as the desktop calls it
    source: str  # for PipeWire
    index: int
    channels: tuple[str, ...]
    muted: bool


def inputs(everything: dict[str, Any]) -> list[Input]:
    """Real devices with something plugged in. Not what the speakers play, and no virtual ones."""
    found: dict[str, Input] = {}
    for source in everything["sources"]:
        ports = {port["name"]: port.get("availability") for port in source.get("ports", [])}
        there = ports.get(source.get("active_port")) != "not available"
        if source["monitor_source"] or "device.id" not in source["properties"] or not there:
            continue
        name = plain = source.get("description") or source["name"]
        number = 2
        while name in found:  # two of the same kind
            name, number = f"{plain} ({number})", number + 1
        channels = tuple(
            CHANNELS.get(channel, channel.upper())
            for channel in source.get("channel_map", "mono").split(",")
        )
        found[name] = Input(name, source["name"], source["index"], channels, source["mute"])
    return list(found.values())


def _listening(everything: dict[str, Any]) -> Iterator[tuple[dict[str, Any], dict[str, str]]]:
    """Everything that records, and what is known about it."""
    clients = {str(client["index"]): client["properties"] for client in everything["clients"]}
    for stream in everything["source_outputs"]:
        yield stream, {**clients.get(str(stream["client"]), {}), **stream["properties"]}


def is_own(properties: dict[str, str]) -> bool:
    return properties.get("node.name") == OWN_NAME


def others(everything: dict[str, Any]) -> list[str]:
    """The names of other programs that have a microphone open. It may be a call."""
    monitors = {s["index"] for s in everything["sources"] if s["monitor_source"]}
    return [
        properties.get("application.name") or "Another program"
        for stream, properties in _listening(everything)
        if not is_own(properties)
        and stream["source"] not in monitors
        and properties.get("stream.monitor") != "true"  # the level meter of a volume control
    ]


def linked(everything: dict[str, Any]) -> int | None:
    """The index of the source that our own recording gets its sound from. None until it has one."""
    source = next((s["source"] for s, about in _listening(everything) if is_own(about)), None)
    return None if source == NO_SOURCE else source


def delay_ms(
    nodes: list[dict[str, Any]], name: str, direction: str, quantum_ms: float, rate: int
) -> float:
    """What a device says it adds: "Input" for speakers, "Output" for a microphone.

    0 when it says nothing. Bluetooth and some cards say less than is true.
    """
    for node in nodes:
        info = node.get("info") or {}
        if (info.get("props") or {}).get("node.name") != name:
            continue
        for late in (info.get("params") or {}).get("Latency", []):
            if late["direction"] == direction:
                return float(
                    late["minQuantum"] * quantum_ms
                    + 1000 * late["minRate"] / rate
                    + late["minNs"] / 1e6
                )
    return 0.0
