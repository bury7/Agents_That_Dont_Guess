"""Deterministic gate for the data chat: no model calls.

check_sql(sql)   -> reasons why the SQL must not run (empty list = pass)
check_plan(plan) -> reasons why the plan names unknown concepts or metrics

CLI:
  uv run python gate.py check-sql "SELECT ... LIMIT 10"
  uv run python gate.py check-plan '{"concepts": ["PullRequest"], "metrics": ["waiting_community_prs"]}'
  uv run python gate.py self-test
"""

import argparse
import json
import sys
from functools import lru_cache
from pathlib import Path

import sqlglot
from pydbml import PyDBML
from sqlglot import exp
from sqlglot.errors import OptimizeError, SqlglotError
from sqlglot.optimizer.qualify import qualify

DIALECT = "snowflake"
MAX_LIMIT = 200
ONTOLOGY_DIR = Path(__file__).parent / ".dlthub" / "ontology" / "community_response"

# any of these anywhere in the tree makes the statement a write or DDL
WRITE_NODES = (
    exp.Insert, exp.Update, exp.Delete, exp.Merge, exp.Create, exp.Drop, exp.Alter,
    exp.TruncateTable, exp.Copy, exp.Command, exp.Into, exp.Transaction, exp.Commit,
    exp.Rollback, exp.Grant, exp.Set, exp.Use,
)


@lru_cache
def cdm_schema() -> dict[str, dict[str, str]]:
    """{table: {column: type}} from CDM.dbml."""
    dbml = PyDBML((ONTOLOGY_DIR / "CDM.dbml").read_text())
    return {t.name: {c.name: str(c.type) for c in t.columns} for t in dbml.tables}


def parse_ison(text: str) -> dict[str, list[dict[str, str]]]:
    """.ison: a section name line, a tab-separated header, rows, a blank line."""
    sections: dict[str, list[dict[str, str]]] = {}
    for block in text.strip().split("\n\n"):
        name, header, *rows = block.strip().split("\n")
        cols = header.split("\t")
        sections[name] = [dict(zip(cols, r.split("\t"))) for r in rows]
    return sections


@lru_cache
def ontology_sections() -> dict[str, list[dict[str, str]]]:
    return parse_ison((ONTOLOGY_DIR / "ontology.ison").read_text())


def entities() -> set[str]:
    return {r["id"] for r in ontology_sections()["nodes.Entity"]}


def metrics() -> set[str]:
    return {r["id"] for r in ontology_sections()["nodes.Metric"]}


def _limit_value(query: exp.Query) -> int | None:
    node = query.args.get("limit")
    if node is None:
        return None
    count = node.args.get("count") if isinstance(node, exp.Fetch) else node.expression
    if not (isinstance(count, exp.Literal) and count.is_int):
        return -1  # not a plain integer literal: LIMIT 10+1 has name '10'
    return int(count.name)


def _outer_selects(query: exp.Expression) -> list[exp.Select]:
    if isinstance(query, exp.SetOperation):
        return _outer_selects(query.left) + _outer_selects(query.right)
    if isinstance(query, exp.Subquery):
        return _outer_selects(query.this)
    return [query] if isinstance(query, exp.Select) else []


def check_sql(sql: str) -> list[str]:
    try:
        statements = [s for s in sqlglot.parse(sql, read=DIALECT) if s is not None]
    except SqlglotError as e:
        return [f"SQL does not parse: {str(e).splitlines()[0]}"]
    if len(statements) != 1:
        return [f"expected exactly one statement, got {len(statements)}"]
    query = statements[0]

    if not isinstance(query, exp.Query) or any(query.find_all(*WRITE_NODES)):
        return [f"only a read-only SELECT is allowed, got {query.key.upper()}"]
    system_calls = sorted({
        f.sql(dialect=DIALECT).split("(")[0] for f in query.find_all(exp.Func)
        if f.sql(dialect=DIALECT).upper().startswith("SYSTEM$")
    })
    if system_calls:  # SYSTEM$ functions can cancel queries, abort sessions, change state
        return [f"SYSTEM$ functions are not allowed: {', '.join(system_calls)}"]

    reasons = []
    schema = cdm_schema()
    ctes = {c.alias_or_name.lower() for c in query.find_all(exp.CTE)}
    for table in query.find_all(exp.Table):
        name = table.name.lower()
        if name in ctes and not table.db:
            continue
        if name not in schema:
            reasons.append(f"unknown table: {table.sql(dialect=DIALECT)}")

    if any(
        isinstance(e, exp.Star) or (isinstance(e, exp.Column) and isinstance(e.this, exp.Star))
        for s in _outer_selects(query) for e in s.expressions
    ):
        reasons.append("SELECT * in the outer query: name the columns")

    limit = _limit_value(query)
    if limit is None:
        reasons.append(f"missing LIMIT (at most {MAX_LIMIT})")
    elif not 0 <= limit <= MAX_LIMIT:
        reasons.append(f"LIMIT must be an integer from 0 to {MAX_LIMIT}")

    if not reasons:  # columns only resolve once every table is known
        unqualified = query.copy()
        for table in unqualified.find_all(exp.Table):
            table.set("db", None)
            table.set("catalog", None)
        try:
            qualify(unqualified, schema=schema, dialect=DIALECT, validate_qualify_columns=True)
        except OptimizeError as e:
            reasons.append(f"unknown column: {e}")
    return reasons


def check_plan(plan: dict) -> list[str]:
    known_entities, known_metrics = entities(), metrics()
    reasons = [
        f"unknown concept: {c} (entities: {', '.join(sorted(known_entities))})"
        for c in plan.get("concepts") or []
        if c.removeprefix(":Entity:") not in known_entities
    ]
    reasons += [
        f"unknown metric: {m} (metrics: {', '.join(sorted(known_metrics))})"
        for m in plan.get("metrics") or []
        if m not in known_metrics
    ]
    return reasons


SELF_TEST = [
    # (name, kind, input, expected pass)
    ("plain select", "sql",
     "SELECT pr_number, created_at FROM fact_pull_request WHERE is_open LIMIT 50", True),
    ("cte, join, count(*), order by alias", "sql",
     """WITH w AS (SELECT author_person_sk, waiting_since FROM community_response.fact_pull_request
        WHERE is_waiting_for_maintainer)
        SELECT p.login, COUNT(*) AS n FROM w JOIN dim_person p ON p.person_sk = w.author_person_sk
        GROUP BY p.login ORDER BY n DESC LIMIT 10""", True),
    ("does not parse", "sql", "SELECT pr_number FROM fact_pull_request WHERE (", False),
    ("two statements", "sql",
     "SELECT pr_number FROM fact_pull_request LIMIT 1; SELECT login FROM dim_person LIMIT 1", False),
    ("delete", "sql", "DELETE FROM fact_pull_request WHERE is_open", False),
    ("system$ function", "sql",
     "SELECT pr_number FROM fact_pull_request WHERE system$cancel_all_queries(1) IS NULL LIMIT 1", False),
    ("unknown table", "sql", "SELECT id FROM issues LIMIT 10", False),
    ("unknown column", "sql", "SELECT merged_by FROM fact_pull_request LIMIT 10", False),
    ("select star", "sql", "SELECT * FROM fact_pull_request LIMIT 10", False),
    ("missing limit", "sql", "SELECT COUNT(*) AS n FROM fact_issue", False),
    ("limit above 200", "sql", "SELECT pr_number FROM fact_pull_request LIMIT 500", False),
    ("known plan", "plan",
     {"concepts": ["PullRequest", ":Entity:Person"], "metrics": ["waiting_community_prs"]}, True),
    ("unknown concept and metric", "plan",
     {"concepts": ["Commit"], "metrics": ["ci_failures"]}, False),
]


def self_test() -> bool:
    ok = True
    for name, kind, value, expected in SELF_TEST:
        reasons = check_sql(value) if kind == "sql" else check_plan(value)
        good = (not reasons) == expected
        ok &= good
        print(f"{'PASS' if good else 'FAIL'}  {kind:4}  {name}: {reasons or 'accepted'}")
    print(f"{len(SELF_TEST)} cases, {'all pass' if ok else 'FAILURES'}")
    return ok


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("check-sql").add_argument("sql")
    sub.add_parser("check-plan").add_argument("plan_json")
    sub.add_parser("self-test")
    args = parser.parse_args()

    if args.cmd == "self-test":
        return 0 if self_test() else 1
    reasons = check_sql(args.sql) if args.cmd == "check-sql" else check_plan(json.loads(args.plan_json))
    print(json.dumps({"ok": not reasons, "reasons": reasons}, indent=2))
    return 0 if not reasons else 1


if __name__ == "__main__":
    sys.exit(main())
