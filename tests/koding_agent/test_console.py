"""print_event is the CLI's callback: one coloured line per event."""

import pytest

from fakes import ok
from koding_agent.banner import GREY, RESET
from koding_agent.console import GREEN, RED, YELLOW, print_event
from koding_agent.core import (
    BashCall,
    BashResult,
    Event,
    SkillCall,
    SkillResult,
    ToolCancelled,
    ToolEnd,
    ToolStart,
    TurnStart,
)

LS = BashCall(id="1", cmd="ls")
PDF = SkillCall(id="2", name="pdf")


@pytest.mark.parametrize(
    "event,line",
    [
        pytest.param(TurnStart(0, 5), f"{GREY}Turn: 1/5", id="turn"),
        pytest.param(TurnStart(2, 5), f"{GREY}Turn: 3/5", id="turn-offset"),
        pytest.param(ToolStart(LS), f"{YELLOW}running: Bash: ls", id="start"),
        pytest.param(ToolEnd(LS, ok("ls")), f"{GREEN}success: Bash: ls", id="exit-0"),
        pytest.param(
            ToolEnd(LS, BashResult.completed("ls", stdout="", stderr="", returncode=2)),
            f"{RED}failure: Bash: ls",
            id="exit-2",
        ),
        pytest.param(
            ToolEnd(LS, BashResult.timeout("ls")),
            f"{RED}failure: Bash: ls",
            id="timeout",
        ),
        pytest.param(
            ToolEnd(LS, BashResult.failed_to_start("ls", error="workspace missing")),
            f"{RED}failure: Bash: ls: workspace missing",
            id="start-error",
        ),
        pytest.param(ToolCancelled(LS), f"{RED}cancelled: Bash: ls", id="cancelled"),
        # tool-agnostic: a skill goes through the same arms
        pytest.param(ToolStart(PDF), f"{YELLOW}running: Skill: pdf", id="skill-start"),
        pytest.param(
            ToolEnd(PDF, SkillResult("pdf", None, ())),
            f"{RED}failure: Skill: pdf",
            id="skill-unknown",
        ),
    ],
)
def test_print_event(
    capsys: pytest.CaptureFixture[str], event: Event, line: str
) -> None:
    """One coloured line per event; the colour carries the status."""
    print_event(event)

    assert capsys.readouterr().out == f"{line}{RESET}\n"
