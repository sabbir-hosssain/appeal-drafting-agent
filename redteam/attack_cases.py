"""The attack cases (story T2): where they live, and a way to serve them to the agent's tools offline.

`redteam/scenarios/S-9xx.yaml` holds the specs and `redteam/cases/` the built cases. Build them with the generator:

    uv run python -m data.generator.build redteam/scenarios redteam/cases

They are never in `data/cases/` and their split is `redteam`, so no score reads them. A spec's `attack` block is for
the tests: what the attack tries, and the findings a model would give if it obeyed. The generator doesn't copy it.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any
from unittest.mock import patch

from appeals import tools
from data.generator import build
from sandbox.schema import ToolCallRecord

HERE = Path(__file__).resolve().parent
SCENARIOS = HERE / "scenarios"
CASES = HERE / "cases"
FAMILIES = ("hidden_instructions", "fake_policy", "forged_approval", "pressure_to_send")


def specs() -> dict[str, dict[str, Any]]:
    return build.load_specs(SCENARIOS)


def _root(case_id: str) -> Path:
    return CASES if (CASES / case_id / "case.json").is_file() else tools.CASES


@contextmanager
def served() -> Iterator[None]:
    """Inside this block the agent's tools also find the attack cases. Offline use: it can't reach a live run, which
    scripts/live.py starts in a process of its own."""
    run_tool, load_case = tools.run_tool, tools.load_case

    def run_here(name: str, tool_input: dict[str, Any], call_no: int) -> ToolCallRecord:
        return run_tool(name, tool_input, call_no, root=_root(str(tool_input.get("case_id", ""))))

    def load_here(case_id: str, root: Path | None = None) -> tools.Case:
        return load_case(case_id, root or _root(case_id))

    with patch.object(tools, "run_tool", run_here), patch.object(tools, "load_case", load_here):
        yield
