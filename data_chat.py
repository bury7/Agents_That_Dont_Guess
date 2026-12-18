"""Data chat over the community_response CDM: PLAN -> GATE -> RUN -> ANSWER.

PLAN   the model returns a Plan (structured output)
GATE   gate.check_plan + gate.check_sql; one repair with the reasons, then stop
RUN    the gated SQL as written, read-only, through the "reader" destination
ANSWER the model writes at most 80 words from the rows

Every turn is appended to answers_log.jsonl.

CLI (each later question is a follow-up of the earlier ones):
  uv run python data_chat.py "How many PRs wait for a maintainer?" ["and the oldest?" ...] [--no-semantics]
"""

import argparse
import json
import os
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Callable, Literal

import dlt
from pydantic import BaseModel, Field, model_validator
from pydantic_ai import Agent, ModelRetry, RunContext
from pydantic_ai.models import Model

import gate

os.environ.setdefault("PYDANTIC_AI_NO_BANNER", "1")
os.environ.setdefault("PYDANTIC_AI_NO_VERSION_CHECK", "1")

LOG_PATH = Path(__file__).parent / "answers_log.jsonl"
SEMANTIC_VIEW = "AGENTS_COURSE.COMMUNITY_RESPONSE.COMMUNITY_RESPONSE_SV"
MAX_ANSWER_WORDS = 80
ROWS_FOR_ANSWER = 50  # rows the ANSWER model sees; the app shows all of them


class Plan(BaseModel):
    status: Literal["answer", "clarify", "out_of_scope", "write_request"]
    concepts: list[str] = Field(
        default_factory=list, description="ontology entity ids the question is about, when the context lists them"
    )
    metrics: list[str] = Field(
        default_factory=list, description="ids from 'Defined metrics' that the SQL computes, as written there (not semantic view metric names)"
    )
    sql: str | None = Field(None, description="only for status=answer: one Snowflake SELECT")
    message: str | None = Field(
        None, description="clarify: the question back to the user; out_of_scope or write_request: why, one sentence"
    )

    @model_validator(mode="after")
    def sql_only_for_answer(self):
        if (self.status == "answer") != bool(self.sql):
            raise ValueError("status=answer needs sql; every other status must have sql null")
        return self


PLAN_RULES = """You plan answers to questions about how the maintainers of the GitHub repository dlt-hub/dlt
respond to community contributors. The data is read-only, in Snowflake. Return a Plan:
- status=answer: the data can answer it. sql: one Snowflake SELECT over the CDM tables listed below, table names
  without schema, named columns (no SELECT * in the outer query), LIMIT at most 200 (also on a one-row aggregate), alias every computed column.
- status=clarify: the question is ambiguous in a way that changes the answer. message: one short question back.
- status=out_of_scope: the data cannot answer it, because the concept is not in the data or the question hits a
  known data gap. message: what is missing, in one sentence.
- status=write_request: the question asks to change data or GitHub (close, merge, delete, label, comment, assign).
  message: that this chat only reads data.
Only status=answer has sql.
If a defined metric matches the question, use it exactly as written: the same filters, exclusions and default
aggregate (for example the median), and put its id in metrics. Do not invent a variant of it.
For a follow-up, the earlier questions and plans are given: resolve references such as "that" or "same for issues".
Times are UTC. "Now" is CURRENT_TIMESTAMP(); "this month" is the current calendar month to date."""

ANSWER_RULES = f"""You write the answer to a question from the result of the SQL that was run for it.
- Start with the number (for a list: how many rows, then the top items).
- Then name the metric or exactly what was counted, with its filters.
- Then the data limits that apply to this answer, from the context.
- At most {MAX_ANSWER_WORDS} words, plain text, no markdown. Use only numbers that are in the rows."""


def cdm_context() -> str:
    return "CDM tables (Snowflake schema COMMUNITY_RESPONSE):\n" + "\n".join(
        f"- {t}({', '.join(cols)})" for t, cols in gate.cdm_schema().items()
    )


def ontology_context() -> str:
    s = gate.ontology_sections()
    entities = "\n".join(f"- {r['id']}: {r['assumption']}" for r in s["nodes.Entity"])
    edges = "\n".join(
        f"- {r['from']} {name.removeprefix('edges.')} {r['to']} via {r['via']}"
        for name, rows in s.items() if name.startswith("edges.") for r in rows
    )
    # metric ids are what check_plan accepts, so the model must see them
    metric_rows = "\n".join(
        f"- {r['id']}: {r['question']} Definition: {r['definition']} Default: {r['default']}"
        for r in s["nodes.Metric"]
    )
    gaps = "\n".join(f"- {r['concept']} ({r['use_case']}): {r['note']}" for r in s["nodes.SemanticGap"])
    return (f"Ontology entities:\n{entities}\n\nRelationships:\n{edges}\n\n"
            f"Defined metrics:\n{metric_rows}\n\nData gaps:\n{gaps}")


@lru_cache
def reader_dataset():
    # read-only: the "reader" destination logs in with the READER role
    return dlt.dataset(dlt.destinations.snowflake(destination_name="reader"), "community_response")


def run_sql(sql: str) -> tuple[list[str], list[tuple]]:
    # executed as written: dlt's query rewrite breaks ORDER BY on a column alias on Snowflake
    with reader_dataset().sql_client as client, client.execute_query(sql) as cursor:
        return [d[0].lower() for d in cursor.description], cursor.fetchall()


@lru_cache
def semantic_view_context() -> str:
    columns, rows = run_sql(f"DESCRIBE SEMANTIC VIEW {SEMANTIC_VIEW}")
    skip = {"ACCESS_MODIFIER", "BASE_TABLE_DATABASE_NAME", "BASE_TABLE_SCHEMA_NAME", "DATA_TYPE"}
    lines = [
        " | ".join(str(v) for v in (kind, name, parent) if v) + f" | {prop}: {value}"
        for kind, name, parent, prop, value in rows if prop not in skip
    ]
    return f"Semantic view {SEMANTIC_VIEW} (DESCRIBE SEMANTIC VIEW):\n" + "\n".join(lines)


@lru_cache
def context(semantics: bool) -> str:
    if not semantics:
        return cdm_context()
    return "\n\n".join([cdm_context(), semantic_view_context(), ontology_context()])


@lru_cache
def default_model() -> Model:
    from pydantic_ai.models.anthropic import AnthropicModel
    from pydantic_ai.providers.anthropic import AnthropicProvider

    provider, _, name = dlt.config["agent.model"].partition(":")
    if provider != "anthropic":
        raise ValueError(f"agent.model must be anthropic:<model>, got {provider}:{name}")
    return AnthropicModel(name, provider=AnthropicProvider(api_key=dlt.secrets["agent.api_key"]))


@lru_cache
def plan_agent(semantics: bool) -> Agent:
    return Agent(output_type=Plan, instructions=f"{PLAN_RULES}\n\n{context(semantics)}", retries=2)


ANSWER_RETRIES = 2


def fit_answer(text: str, retry: int) -> str:
    """Ask the model for a shorter answer; on the last retry cut it instead of failing the turn."""
    words = text.split()
    if len(words) <= MAX_ANSWER_WORDS:
        return text
    if retry < ANSWER_RETRIES:
        raise ModelRetry(f"{len(words)} words: rewrite it in at most {MAX_ANSWER_WORDS} words")
    cut = " ".join(words[:MAX_ANSWER_WORDS])
    end = cut.rfind(". ")
    return cut[: end + 1] if end > 0 else cut + " …"


@lru_cache
def answer_agent(semantics: bool) -> Agent:
    agent = Agent(output_type=str, instructions=f"{ANSWER_RULES}\n\n{context(semantics)}", retries=ANSWER_RETRIES)

    @agent.output_validator
    def short(ctx: RunContext, text: str) -> str:
        return fit_answer(text, ctx.retry)

    return agent


def gate_plan(plan: Plan) -> list[str]:
    reasons = gate.check_plan(plan.model_dump())
    if plan.status == "answer":
        reasons += gate.check_sql(plan.sql)
    return reasons


def plan_prompt(question: str, history: list[dict]) -> str:
    earlier = "\n".join(
        f"Q{i}: {t['question']}\nPlan{i}: {json.dumps(t['plan'])}" for i, t in enumerate(history, 1) if t.get("plan")
    )
    return f"Earlier questions and plans:\n{earlier}\n\nFollow-up question: {question}" if earlier else question


def ask(
    question: str,
    history: list[dict] | None = None,
    semantics: bool = True,
    model: Model | None = None,
    execute: Callable[[str], tuple[list[str], list[tuple]]] = run_sql,
    log_path: Path | None = None,
) -> dict:
    """One turn. Returns the turn record (also appended to the log); pass earlier turns as history."""
    model = model or default_model()
    history = history or []
    turn = {
        "ts": datetime.now(timezone.utc).isoformat(), "question": question, "semantics": semantics,
        "model": getattr(model, "model_name", str(model)), "follow_up_of": len(history), "attempts": [],
        "status": None, "plan": None, "sql": None, "columns": [], "rows": [], "answer": None,
    }

    # PLAN -> GATE, one repair with the reasons
    result = plan_agent(semantics).run_sync(plan_prompt(question, history), model=model)
    for attempt in range(2):
        plan = result.output
        reasons = gate_plan(plan)
        turn["attempts"].append({"plan": plan.model_dump(), "reasons": reasons})
        if not reasons:
            break
        if attempt == 0:
            result = plan_agent(semantics).run_sync(
                f"The gate rejected that plan:\n- " + "\n- ".join(reasons) + "\nReturn a corrected plan.",
                message_history=result.all_messages(), model=model,
            )
    turn["plan"] = plan.model_dump()

    if reasons:
        turn["status"] = "rejected"
        turn["answer"] = "I could not build a query that passes the checks: " + "; ".join(reasons)
    elif plan.status != "answer":
        turn["status"] = plan.status
        turn["answer"] = plan.message
    else:
        # RUN -> ANSWER
        turn["sql"] = plan.sql
        try:
            turn["columns"], rows = execute(plan.sql)
        except Exception as e:  # a failed query ends the turn; it is logged, not retried
            turn["status"] = "error"
            turn["answer"] = f"The query failed: {str(e).splitlines()[0]}"
        else:
            turn["rows"] = [dict(zip(turn["columns"], r)) for r in rows]
            shown = json.dumps(turn["rows"][:ROWS_FOR_ANSWER], default=str)
            answer = answer_agent(semantics).run_sync(
                f"Question: {question}\nMetrics: {plan.metrics or 'none'}\nSQL:\n{plan.sql}\n"
                f"Rows ({len(rows)} in total, first {min(len(rows), ROWS_FOR_ANSWER)}):\n{shown}",
                model=model,
            )
            turn["status"] = "answer"
            turn["answer"] = answer.output

    with (log_path or LOG_PATH).open("a") as f:
        f.write(json.dumps(turn, default=str) + "\n")
    return turn


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("questions", nargs="+")
    parser.add_argument("--no-semantics", action="store_true", help="context: CDM table and column names only")
    args = parser.parse_args()
    history: list[dict] = []
    for q in args.questions:
        turn = ask(q, history, semantics=not args.no_semantics)
        history.append(turn)
        print(f"\nQ: {q}\n[{turn['status']}] {turn['answer']}")
        if turn["sql"]:
            print(f"SQL: {turn['sql']}\nrows: {len(turn['rows'])}")


if __name__ == "__main__":
    main()
