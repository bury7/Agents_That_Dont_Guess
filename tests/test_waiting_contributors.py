"""Offline tests of the waiting_contributors agent job: null model, no provider key, no Snowflake."""

import asyncio
from contextlib import contextmanager

import dlt
import pytest
from pydantic_ai.models.test import TestModel

from dlt._workspace.deployment.agent.loops.pydantic_ai import PydanticAILoop
from dlt._workspace.deployment.agent.manifest import load_agent_module, load_agent_spec
from dlt.common.configuration.plugins import hookimpl, manager
from dlt.hub import run

AGENT = "agents/waiting_contributors"
ROWS = [
    {"pr_number": 100 + i, "title": f"PR {i}", "author": f"user{i}", "days_waiting": 90.0 - i,
     "is_first_contribution": i % 2 == 0, "waits_for": "first_response" if i % 3 else "reply_to_author",
     "opened": "2026-09-01", "waiting_since": "2026-09-20"}
    for i in range(25)
]


class NullModelLoop(PydanticAILoop):
    LOOP_TYPE = "null-pydantic-ai"
    output = None

    def _build_model(self):
        return TestModel(call_tools=[], custom_output_args=NullModelLoop.output)

    def _build_toolsets(self):
        return []


class NullModelLoopPlugin:
    @hookimpl(specname="plug_agent_loop")
    def plug_agent_loop(self, loop_type):
        return NullModelLoop if loop_type == NullModelLoop.LOOP_TYPE else None


@pytest.fixture(scope="session")
def null_model_loop():
    manager().register(NullModelLoopPlugin(), name="null-model-loop")


class FakeDataset:
    """Stands in for the reader dataset: its sql_client returns ROWS, Snowflake-style upper-case columns."""

    @property
    @contextmanager
    def sql_client(self):
        yield self

    @contextmanager
    def execute_query(self, sql):
        cursor = type("Cursor", (), {})()
        cursor.description = [(c.upper(),) for c in ROWS[0]]
        cursor.fetchall = lambda: [tuple(r.values()) for r in ROWS]
        yield cursor


@pytest.fixture
def hooks(monkeypatch):
    # agent.py is imported fresh by every run: patch dlt.dataset, which it calls at run time
    monkeypatch.setattr(dlt, "dataset", lambda *a, **k: FakeDataset())
    return load_agent_module(AGENT)


def answer(numbers):
    return {"status": "succeeded", "summary": "## Longest waits\n- x\n\n## Scope\n- y",
            "pull_requests": [{"pr_number": n, "sentence": "Waits."} for n in numbers]}


def test_spec_loads() -> None:
    load_agent_spec(AGENT)


def test_hook_renders_window_and_checks_order(hooks) -> None:
    inputs = hooks.validate_input({})
    assert inputs["window_size"] == 25
    assert inputs["waiting_prs"].count("\n") == 26  # header, separator, 25 rows
    top = [r["pr_number"] for r in ROWS[:20]]
    checked = hooks.validate_output(answer(top))
    assert checked["status"] == "succeeded"
    assert checked["summary"].count("\n- #") == 20 and checked["summary"].startswith("## Longest waits\n- #100 PR 0 by user0: Waits.")
    assert hooks.validate_output(answer(top[::-1]))["status"] == "failed"
    assert hooks.validate_output(answer(top[:19]))["status"] == "failed"


def test_agent_runs_offline(null_model_loop, hooks) -> None:
    NullModelLoop.output = answer([r["pr_number"] for r in ROWS[:20]])
    job = run.agent(AGENT, name="waiting_contributors", loop=NullModelLoop.LOOP_TYPE)
    run_context = {"run_id": "r-test", "trigger": "schedule:0 9 * * 1", "refresh": False, "profile": "access"}

    report = asyncio.run(job(run_context=run_context))

    assert report["status"] == "succeeded"
    trace = job.last_job_result["trace"]
    assert trace["unresolved_placeholders"] == []
    assert trace["loop_type"] == NullModelLoop.LOOP_TYPE
    assert trace["local_tools"] == {}
