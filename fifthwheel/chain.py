"""Puts the equaliser in the path of all that the speakers play, with PipeWire's own filters.

A process of `pw-cli` holds the filter and takes changes on its standard input. PipeWire ends the
filter with that process, and the kernel ends the process with Fifthwheel, also after a crash. So
nothing is ever in the path of the sound while Fifthwheel does not run. See section 4.6 of hld.md.
"""

import asyncio
import contextlib
import logging
import shutil
import time
from collections.abc import Callable

from .audio import EQUALISER, Audio
from .effects import Effects
from .equaliser import BANDS, Q, lowered

log = logging.getLogger(__name__)
LOOK_SECONDS = 0.02  # between two looks at what the player wants
SETTLE_SECONDS = 0.05  # for the chain that is not heard, after its bands were set
FADE_SECONDS = 0.05  # from one chain to the other
BLOCK_SECONDS = 0.07  # PipeWire works on up to 46 ms at once, so a change may start that late
START_LOOKS, START_SECONDS = 40, 0.1  # until the sound must go through
LOST_SECONDS = 1.5  # that the sound may go past the filter, as while a device changes
RETRY_SECONDS = 5.0  # after it failed
NEEDS = "It needs PipeWire 1.4 and WirePlumber 0.5 or newer, and both must run."
SILENT = "PipeWire does not answer."
NOTHING = "There is no sound device."
Device = tuple[str, list[str]]  # its name, and the places of its speakers

# The places of the speakers, as pactl calls them and as PipeWire does.
PLACES = {
    "mono": "MONO", "front-left": "FL", "front-right": "FR", "front-center": "FC", "lfe": "LFE",
    "rear-left": "RL", "rear-right": "RR", "rear-center": "RC", "side-left": "SL",
    "side-right": "SR", "front-left-of-center": "FLC", "front-right-of-center": "FRC",
    "top-center": "TC", "top-front-left": "TFL", "top-front-center": "TFC",
    "top-front-right": "TFR", "top-rear-left": "TRL", "top-rear-center": "TRC",
    "top-rear-right": "TRR",
} | {f"aux{i}": f"AUX{i}" for i in range(64)}  # fmt: skip


def bands(chain: str, gains: list[float]) -> dict[str, float]:
    """The settings of one chain. Each band adds its part of the sound to the whole, or takes it
    away. That gives the same curve as bq_peaking, with less noise in the bass.
    """
    settings = {f"{chain}0:Mult": 10 ** (-lowered(gains) / 20)}
    for number, gain in enumerate(gains, start=1):
        settings[f"{chain}band{number}:Q"] = Q * 10 ** (gain / 40)
        settings[f"{chain}{number}:Gain 2"] = 10 ** (gain / 20) - 1
    return settings


def graph(gains: list[float]) -> str:
    """Two equal chains, a and b, of which one is heard. PipeWire forgets the sound inside a filter
    when it is changed, which clicks. So only the silent chain is changed, and then they swap.
    """
    settings = bands("a", gains) | bands("b", gains) | {"swap:Add": 1.0}
    nodes, links = [], []

    def node(name: str, label: str, **controls: float) -> None:
        own = {key.replace("_", " "): value for key, value in controls.items()}
        own |= {k.partition(":")[2]: v for k, v in settings.items() if k.partition(":")[0] == name}
        text = " ".join(f'"{key}" = {value:.7f}' for key, value in own.items())
        nodes.append(f"{{ type = builtin name = {name} label = {label} control = {{ {text} }} }}")

    def link(source: str, target: str) -> None:
        links.append(f'{{ output = "{source}" input = "{target}" }}')

    node("in", "copy")
    # What `swap` adds is the end of a's fade and the start of b's: 1 for a and 0 for b.
    node("swap", "linear")
    node("other", "linear", Mult=-1, Add=1)
    link("swap:Notify", "other:Control")
    node("time", "linear", Add=FADE_SECONDS)
    for chain, end, start in (("a", "swap", "other"), ("b", "other", "swap")):
        node(f"{chain}0", "linear")
        link("in:Out", f"{chain}0:In")
        for number, (_, middle) in enumerate(BANDS, start=1):
            before = f"{chain}{number - 1}:Out"
            node(f"{chain}band{number}", "bq_bandpass", Freq=middle)
            node(f"{chain}{number}", "mixer", Gain_1=1)
            link(before, f"{chain}{number}:In 1")
            link(before, f"{chain}band{number}:In")
            link(f"{chain}band{number}:Out", f"{chain}{number}:In 2")
        node(f"{chain}fade", "ramp")
        link(f"{start}:Notify", f"{chain}fade:Start")
        link(f"{end}:Notify", f"{chain}fade:Stop")
        link("time:Notify", f"{chain}fade:Duration (s)")
        node(f"{chain}out", "mult")
        link(f"{chain}{len(BANDS)}:Out", f"{chain}out:In 1")
        link(f"{chain}fade:Out", f"{chain}out:In 2")
    node("out", "mixer")
    link("aout:Out", "out:In 1")
    link("bout:Out", "out:In 2")
    return (
        f"nodes = [ {' '.join(nodes)} ] links = [ {' '.join(links)} ] "
        'inputs = [ "in:In" ] outputs = [ "out:Out" ]'
    )


def module(device: str, places: list[str], gains: list[float]) -> str:
    """For pw-cli. A smart filter: WirePlumber puts it before `device`, which stays the default.

    It asks for no sample rate, so it runs at the one that the sound card has.
    """
    quoted = device.replace("\\", "\\\\").replace('"', '\\"')
    position = " ".join(PLACES[place] for place in places)
    keep = "state.restore-props = false state.restore-target = false"
    return (
        'load-module libpipewire-module-filter-chain { node.description = "Equaliser" '
        f'media.name = "Equaliser" filter.graph = {{ {graph(gains)} }} '
        f"audio.position = [ {position} ] "
        f"capture.props = {{ node.name = {EQUALISER} media.class = Audio/Sink "
        f"priority.session = 0 filter.smart = true filter.smart.name = {EQUALISER} "
        f'filter.smart.target = {{ node.name = "{quoted}" }} {keep} }} '
        f"playback.props = {{ node.name = {EQUALISER}-out node.passive = true {keep} }} }}"
    )


class Chain:
    """One running filter, before one device."""

    def __init__(
        self, process: asyncio.subprocess.Process, device: str, gains: list[float]
    ) -> None:
        self._process, self.device = process, device
        self.gains = gains  # that are heard
        self._heard = "a"

    @classmethod
    async def start(
        cls, audio: Audio, device: str, places: list[str], gains: list[float]
    ) -> "Chain":
        process = await asyncio.create_subprocess_exec(
            "setpriv", "--pdeathsig", "KILL", "pw-cli",
            env=audio.env, stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL,
        )  # fmt: skip
        chain = cls(process, device, gains)
        chain._say(module(device, places, gains))
        return chain

    @property
    def runs(self) -> bool:
        return self._process.returncode is None

    async def change(self, gains: list[float]) -> None:
        silent = "b" if self._heard == "a" else "a"
        self._set(bands(silent, gains))
        await asyncio.sleep(SETTLE_SECONDS)
        self._set({"swap:Add": float(silent == "a")})
        self._heard, self.gains = silent, gains
        await asyncio.sleep(BLOCK_SECONDS + FADE_SECONDS)

    async def stop(self) -> None:
        with contextlib.suppress(ProcessLookupError):
            self._process.kill()
        await self._process.wait()

    def _set(self, settings: dict[str, float]) -> None:
        text = " ".join(f'"{name}" {value:.7f}' for name, value in settings.items())
        self._say(f"set-param {EQUALISER} Props {{ params = [ {text} ] }}")

    def _say(self, line: str) -> None:
        if self._process.stdin:
            self._process.stdin.write(line.encode() + b"\n")


async def follow_effects(effects: Effects, audio: Audio, changed: Callable[[], None]) -> None:
    """Keeps the filter as the player wants it, and before the device in use. A task of its own,
    so that the task that mutes the microphone never waits for this.
    """
    equaliser = effects.equaliser
    chain: Chain | None = None
    before: Device | None = None  # that the chain is for
    heard_at = 0.0  # when the sound last went through it

    def show(state: str) -> None:
        if equaliser.state != state:
            equaliser.state = state
            changed()

    try:
        while True:
            await asyncio.sleep(LOOK_SECONDS)
            if audio.switching:
                # Without the filter, what plays is on no device for a moment, and would seem to
                # have moved along.
                continue
            wanted = effects.active(equaliser.name)
            device = audio.speakers or before  # no answer at all may last only a moment
            problem: str | None = None
            try:
                if chain and (not wanted or device != before or not chain.runs):
                    await chain.stop()
                    chain = None
                now = time.monotonic()
                # Without any answer nobody knows, and that alone changes nothing.
                if not chain or not audio.outputs or audio.equalised == chain.device:
                    heard_at = now
                elif now - heard_at > LOST_SECONDS:
                    await audio.read()
                    if audio.outputs and audio.equalised != chain.device:
                        log.warning("The sound no longer goes through the equaliser")
                        await chain.stop()
                        chain = None
                if not wanted:
                    show("")
                elif chain:
                    if chain.gains != equaliser.gains:
                        await chain.change(equaliser.gains)
                elif not device:
                    show(NOTHING)
                else:
                    if not equaliser.failed:  # else the page would change at every try
                        show("Starting")
                    before = device
                    problem = await _missing(audio, device)
                    if not problem:
                        chain = await Chain.start(audio, *device, equaliser.gains)
                        problem = await _wait(chain, effects, audio)
                        if problem is None:  # the next look starts afresh
                            await chain.stop()
                            chain = None
                        elif not problem:
                            show("On")
            except Exception:  # an equaliser that fails must not stop the whole app
                log.exception("The equaliser failed")
                problem = "Something went wrong. The log says what."
            if problem:
                if chain:
                    await chain.stop()
                    chain = None
                if equaliser.state != problem:
                    log.warning("The equaliser does not work: %s", problem)
                show(problem)
                await _pause(effects, audio, before)
    finally:
        if chain:
            await chain.stop()


async def _missing(audio: Audio, device: Device) -> str:
    for program in ("pw-cli", "setpriv"):
        if not shutil.which(program):
            return f"The program {program} is missing."
    can = await audio.has_smart_filters()
    if not can:
        return SILENT if can is None else NEEDS
    if audio.is_effect:  # WirePlumber leads the sound past the equaliser then
        return "The sound device is itself an effect. Choose another one."
    if audio.outputs and not audio.speakers:
        return NOTHING
    if not all(place in PLACES for place in device[1]):
        return "It does not know the places of these speakers."  # stereo would lose some
    return ""


async def _wait(chain: Chain, effects: Effects, audio: Audio) -> str | None:
    """Until the sound goes through the filter to its device. Returns what went wrong, "" when it
    works, or None when the player or another device was faster, so that nobody knows.
    """
    for _ in range(START_LOOKS):
        await asyncio.sleep(START_SECONDS)
        await audio.read()
        moved = audio.speakers and audio.speakers[0] != chain.device
        if moved or not effects.active(effects.equaliser.name):
            return None
        if audio.equalised == chain.device:
            return ""
        if not chain.runs:
            return SILENT
    return f"The sound does not go through it. {NEEDS}"


async def _pause(effects: Effects, audio: Audio, device: Device | None) -> None:
    """Before the next try, or until the player or another device changes something."""
    for _ in range(int(RETRY_SECONDS / START_SECONDS)):
        await asyncio.sleep(START_SECONDS)
        if not effects.active(effects.equaliser.name) or audio.speakers not in (None, device):
            return
