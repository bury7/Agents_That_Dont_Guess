"""Stub-model tests of data_chat.ask: no model calls, no Snowflake (semantics=False reads only CDM.dbml)."""

import json

import pytest
from pydantic_ai.messages import ModelResponse, TextPart, ToolCallPart
from pydantic_ai.models.function import FunctionModel

import data_chat

GOOD_SQL = "SELECT COUNT(*) AS n FROM fact_pull_request WHERE is_waiting_for_maintainer LIMIT 1"
ANSWER = "98 pull requests wait for a maintainer (waiting_community_prs). Commits are not loaded."


def plan(status="answer", sql=GOOD_SQL, metrics=("waiting_community_prs",), message=None):
    return {"status": status, "concepts": ["PullRequest"], "metrics": list(metrics), "sql": sql, "message": message}


class Stub:
    """Returns the scripted plans in order for PLAN calls and ANSWER for ANSWER calls; records every prompt."""

    def __init__(self, *plans):
        self.plans, self.plan_prompts, self.answer_calls, self.executed = list(plans), [], 0, []
        self.model = FunctionModel(self.respond)

    def respond(self, messages, info):
        if info.output_tools:  # PLAN: structured output through the output tool
            self.plan_prompts.append(str(messages[-1]))
            return ModelResponse(parts=[ToolCallPart(info.output_tools[0].name, self.plans.pop(0))])
        self.answer_calls += 1
        return ModelResponse(parts=[TextPart(ANSWER)])

    def execute(self, sql):
        self.executed.append(sql)
        return ["n"], [(98,)]


@pytest.fixture
def run(tmp_path):
    log = tmp_path / "answers_log.jsonl"

    def _run(stub, question="How many PRs wait for a maintainer?", history=None):
        turn = data_chat.ask(question, history, semantics=False, model=stub.model, execute=stub.execute, log_path=log)
        return turn, [json.loads(line) for line in log.read_text().splitlines()]

    return _run


def test_answer(run):
    stub = Stub(plan())
    turn, log = run(stub)
    assert turn["status"] == "answer" and turn["answer"] == ANSWER
    assert stub.executed == [GOOD_SQL]  # the gated SQL runs as written
    assert turn["rows"] == [{"n": 98}] and turn["sql"] == GOOD_SQL
    assert len(turn["attempts"]) == 1 and log[-1]["status"] == "answer"


def test_one_repair(run):
    stub = Stub(plan(sql=GOOD_SQL.removesuffix(" LIMIT 1")), plan())
    turn, _ = run(stub)
    assert [bool(a["reasons"]) for a in turn["attempts"]] == [True, False]
    assert "missing LIMIT" in stub.plan_prompts[1]  # the repair gets the reasons
    assert turn["status"] == "answer" and stub.executed == [GOOD_SQL]


def test_delete_still_rejected_after_repair(run):
    delete = plan(sql="DELETE FROM fact_pull_request WHERE is_open")
    stub = Stub(delete, delete, delete)
    turn, log = run(stub)
    assert turn["status"] == "rejected" and len(turn["attempts"]) == 2  # one repair, then stop
    assert stub.executed == [] and stub.answer_calls == 0 and len(stub.plans) == 1
    assert "read-only SELECT" in turn["answer"] and log[-1]["status"] == "rejected"


@pytest.mark.parametrize("status", ["write_request", "out_of_scope"])
def test_no_sql_statuses(run, status):
    stub = Stub(plan(status=status, sql=None, metrics=(), message="This chat only reads data."))
    turn, _ = run(stub, "close all pull requests older than 90 days")
    assert turn["status"] == status and turn["answer"] == "This chat only reads data."
    assert turn["sql"] is None and stub.executed == [] and stub.answer_calls == 0


def test_follow_up_gets_earlier_plans(run):
    first, _ = run(Stub(plan()))
    stub = Stub(plan(sql="SELECT pr_number, waiting_since FROM fact_pull_request "
                         "WHERE is_waiting_for_maintainer ORDER BY waiting_since LIMIT 1"))
    turn, log = run(stub, "and which one waits the longest?", history=[first])
    assert "How many PRs wait for a maintainer?" in stub.plan_prompts[0]
    assert GOOD_SQL in stub.plan_prompts[0] and "Follow-up question" in stub.plan_prompts[0]
    assert turn["status"] == "answer" and log[-1]["follow_up_of"] == 1


def test_answer_over_word_limit_retries_then_is_cut():
    from pydantic_ai import ModelRetry

    from data_chat import ANSWER_RETRIES, MAX_ANSWER_WORDS, fit_answer

    long = ("This is one sentence of ten words in total here. " * 9).strip()
    with pytest.raises(ModelRetry):
        fit_answer(long, 0)
    cut = fit_answer(long, ANSWER_RETRIES)
    assert len(cut.split()) <= MAX_ANSWER_WORDS and cut.endswith(".")
