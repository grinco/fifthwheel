"""Turns Claude Code's hook events into one state per session. Pure logic."""

import re
from collections.abc import Callable
from dataclasses import dataclass, field

PADS = 8
UNKNOWN_SECONDS = 600.0
CALL_SECONDS = 5.0  # a question answered sooner than this makes no sound
LATE_SECONDS = 1.0  # a tool that reports this soon after Done had finished before it
TOOL_DONE = ("PostToolUse", "PostToolUseFailure", "PostToolBatch")
ASKING_TOOLS = ("AskUserQuestion", "ExitPlanMode")
ASKING_NOTICES = ("permission_prompt", "elicitation_dialog", "elicitation_url_dialog")
WORKING, NEEDS_YOU, DONE, ERROR, UNKNOWN = "Working", "Needs you", "Done", "Error", "Unknown"


@dataclass(frozen=True)
class Place:
    """Where a session runs."""

    pid: int
    started: int
    sty: str = ""  # the GNU screen session, or "" outside one
    number: int = 0  # of the tmux pane, or of the GNU screen window when Claude started
    tmux: str = ""  # the socket of the tmux server, or "" outside one

    @property
    def window(self) -> str:
        """In words for the page, or "" when nothing can be typed there."""
        if self.tmux:
            return f"tmux pane {self.number}"
        return f"GNU screen window {self.number}" if self.sty else ""


@dataclass(frozen=True)
class Report:
    event: str
    session: str
    folder: str = ""
    agent: str = ""  # which subagent, or "" for the session itself
    tool: str = ""
    kind: str = ""  # of notification, session start or end
    place: Place | None = None


def read_report(data: object) -> Report | None:
    """Keeps only what is expected. None when something about it is wrong."""

    def text(key: str, pattern: str) -> str:
        value = data[key] if isinstance(data, dict) else None
        if not isinstance(value, str) or not re.fullmatch(pattern, value):
            raise ValueError(key)
        return value

    try:
        name = r"[\w.:-]{0,100}"
        session, folder = text("session", r"[\w-]{1,100}"), text("folder", r"[^\x00-\x1f\x7f]*")
        assert isinstance(data, dict)
        place = _read_place(data["place"])
        return Report(
            text("event", r"\w{1,50}"), session, folder[:60],
            text("agent", name), text("tool", name), text("kind", name), place,
        )  # fmt: skip
    except (KeyError, TypeError, ValueError):
        return None


def _read_place(data: object) -> Place | None:
    if data is None:
        return None
    if isinstance(data, dict):
        pid, started = data.get("pid"), data.get("started")
        sty, number, tmux = data.get("sty", ""), data.get("number", 0), data.get("tmux", "")
        if (
            isinstance(pid, int) and isinstance(started, int) and isinstance(number, int)
            and isinstance(sty, str) and re.fullmatch(r"(\d+\.[\w.-]{1,100})?", sty)
            and isinstance(tmux, str) and re.fullmatch(r"(/[^\x00-\x1f\x7f]{1,106})?", tmux)
            and 0 < pid < 2**31 and number >= 0 and not (sty and tmux)
        ):  # fmt: skip
            return Place(pid, started, sty, number, tmux)
    raise ValueError("place")


@dataclass
class Question:
    agent: str
    tool: str
    since: float
    called: bool = False  # the sound for it has been, or was left out


@dataclass
class Session:
    id: str
    folder: str
    place: Place | None
    main: str = WORKING  # what the session itself does: Working, Done or Error
    since: float = 0.0
    heard: float = 0.0
    waiting: list[Question] = field(default_factory=list)
    unseen: bool = False  # it asked, ended or failed, and the player has not looked yet

    def state(self, now: float) -> str:
        if self.waiting:
            return NEEDS_YOU
        if self.main == WORKING and now - self.heard >= UNKNOWN_SECONDS:
            return UNKNOWN
        return self.main

    @property
    def tool(self) -> str:
        """The tool that waits for an answer."""
        return min((question.tool for question in self.waiting), default="")

    def become(self, main: str, now: float) -> None:
        if main != self.main:
            self.main, self.since = main, now

    def answered(self, agent: str, tool: str | None = None) -> None:
        """Forgets all this agent asked, or one question for one tool.

        Also those without a tool, because nothing else says which answer they got.
        """
        same = self._same(agent, tool)
        if same:
            self.waiting.remove(same[0])
        self.waiting = [
            q for q in self.waiting if q.tool and (tool is not None or q.agent != agent)
        ]

    def asks(self, agent: str, tool: str, now: float) -> None:
        # Two commands can ask at once. A question reports itself twice.
        if tool not in ASKING_TOOLS or not self._same(agent, tool):
            self.waiting.append(Question(agent, tool, now))

    def _same(self, agent: str, tool: str | None) -> list[Question]:
        return [q for q in self.waiting if (q.agent, q.tool) == (agent, tool)]


class Sessions:
    def __init__(self, alive: Callable[[Place], bool]) -> None:
        self._alive = alive
        self.pads: dict[int, Session] = {}  # numbers above PADS wait for a free pad

    def find(self, session: str) -> Session | None:
        return next((s for s in self.pads.values() if s.id == session), None)

    def hear(self, report: Report, now: float) -> None:
        event, agent = report.event, report.agent
        session = self.find(report.session)
        if event == "SessionEnd":
            # After /clear or /resume the same Claude goes on, and keeps its pad.
            if session and not (report.kind in ("clear", "resume") and session.place):
                self._forget(session)
            return
        if event == "Notification" and report.kind not in (*ASKING_NOTICES, "idle_prompt"):
            return
        if session is None:
            if event == "SubagentStop":  # also sent for Claude Code's own helpers, after Done
                return
            session = self._add(report, now)
        session.heard = now
        session.place = report.place or session.place
        match event:
            case "PermissionRequest" | "Elicitation":
                session.asks(agent, report.tool, now)
            case "PreToolUse" if report.tool in ASKING_TOOLS:
                session.asks(agent, report.tool, now)
            case "Notification" if report.kind in ASKING_NOTICES:
                if not session.waiting:  # usually a reminder of a request already known
                    session.asks(agent, "", now)
            case "SubagentStop":
                session.answered(agent)
            case "ElicitationResult":
                session.answered(agent, "")
            case _ if event in TOOL_DONE:
                session.answered(agent, None if event == "PostToolBatch" else report.tool)
                late = session.main == DONE and now - session.since < LATE_SECONDS
                if not agent and not late:
                    session.become(WORKING, now)
            case _ if not agent:
                self._hear_main(session, report, now)

    def _hear_main(self, session: Session, report: Report, now: float) -> None:
        match report.event:
            case "SessionStart" if report.kind != "compact":
                session.waiting.clear()
                session.become(DONE, now)
            case "UserPromptSubmit":
                session.answered("")
                session.become(WORKING, now)
            case "Stop":  # a background subagent may still ask
                session.answered("")
                session.become(DONE, now)
            case "Interrupt":  # also takes away the question of a subagent
                session.waiting.clear()
                session.become(DONE, now)
            case "StopFailure":
                session.answered("")
                session.become(ERROR, now)
            case "Notification":  # idle_prompt: ended a minute ago, and no subagent is running
                session.waiting.clear()
                if session.main != ERROR:
                    session.become(DONE, now)

    def tick(self, now: float) -> None:
        """Forgets sessions whose Claude ended without saying so."""
        for session in list(self.pads.values()):
            if session.place and not self._alive(session.place):
                self._forget(session)

    def sound_due(self, now: float) -> bool:
        """Call it often. True when the player should be called, once for each question.

        One call is for all that wait by then, so two calls are never closer than CALL_SECONDS.
        """
        new = [q for s in self.pads.values() for q in s.waiting if not q.called]
        if not any(now - question.since >= CALL_SECONDS for question in new):
            return False
        for question in new:
            question.called = True
        return True

    def _add(self, report: Report, now: float) -> Session:
        session = Session(report.session, report.folder, report.place, since=now)
        for pad, old in self.pads.items():
            if old.place and report.place and _same(old.place, report.place):
                self.pads[pad] = session  # one Claude has one session at a time
                return session
        self.pads[next(n for n in range(1, len(self.pads) + 2) if n not in self.pads)] = session
        return session

    def _forget(self, session: Session) -> None:
        pad = next(n for n, s in self.pads.items() if s is session)
        del self.pads[pad]
        extra = [n for n in self.pads if n > PADS]
        if pad <= PADS and extra:
            self.pads[pad] = self.pads.pop(min(extra))


def _same(one: Place, other: Place) -> bool:
    return (one.pid, one.started) == (other.pid, other.started)
