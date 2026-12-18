"""Fixed evals of the data chat: 8 numbers from the metrics, 1 write request, 1 out-of-scope question.

Each expected number is computed live with plain SQL from the metric definitions (ontology.ison, nodes.Metric),
just before the chat runs. A numeric question passes when the status is "answer" and any numeric value in the
first row of the chat's result is within 1% of the expected value (so small integers must match exactly).
The other two pass on the status alone.

  uv run python evals/run_evals.py --no-semantics
  uv run python evals/run_evals.py
Results: evals/results/<semantics|no_semantics>.json
"""

import argparse
import json
import sys
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import data_chat  # noqa: E402

TOLERANCE = 0.01
RESULTS_DIR = Path(__file__).parent / "results"

FIRST_PR_OF_COMMUNITY = """FROM fact_pull_request f JOIN dim_person p ON p.person_sk = f.author_person_sk
    WHERE p.role = 'community' AND f.created_at = p.first_pull_request_at"""

QUESTIONS = [
    {
        "id": "first_time_wait_median",
        "question": "What is the median time first-time contributors wait for a first response, in hours?",
        "status": "answer",
        # first_time_contributor_wait: hours_to_first_response is NULL unless measurable and answered
        "sql": f"SELECT MEDIAN(f.hours_to_first_response) {FIRST_PR_OF_COMMUNITY}",
    },
    {
        "id": "first_time_unanswered",
        "question": "How many first pull requests of first-time contributors still have no maintainer response?",
        "status": "answer",
        "sql": f"""SELECT COUNT(*) {FIRST_PR_OF_COMMUNITY}
            AND f.is_response_measurable AND f.first_response_at IS NULL AND NOT f.is_withdrawn""",
    },
    {
        "id": "waiting_prs",
        "question": "How many community pull requests are waiting for a maintainer right now?",
        "status": "answer",
        "sql": """SELECT COUNT(*) FROM fact_pull_request f JOIN dim_person p ON p.person_sk = f.author_person_sk
            WHERE f.is_open AND NOT f.is_draft AND p.role = 'community'
            AND COALESCE(f.last_maintainer_activity_at, '1970-01-01'::timestamp_ltz)
                <= COALESCE(f.author_last_activity_at, f.created_at)""",
    },
    {
        "id": "longest_wait_hours",
        "question": "How many hours has the longest-waiting community pull request been waiting for a maintainer?",
        "status": "answer",
        "sql": """SELECT MAX(DATEDIFF('second', waiting_since, CURRENT_TIMESTAMP()) / 3600.0)
            FROM fact_pull_request WHERE is_waiting_for_maintainer""",
    },
    {
        "id": "new_contributors_this_month",
        "question": "How many new contributors did we get this month?",
        "status": "answer",
        "sql": """SELECT COUNT(*) FROM dim_person
            WHERE role = 'community' AND first_pull_request_at >= DATE_TRUNC('month', CURRENT_TIMESTAMP())""",
    },
    {
        "id": "community_share_merged",
        "question": "What share of merged pull requests comes from the community?",
        "status": "answer",
        "sql": """SELECT SUM(IFF(p.role = 'community', 1, 0)) / NULLIF(COUNT(*), 0)
            FROM fact_pull_request f JOIN dim_person p ON p.person_sk = f.author_person_sk
            WHERE f.is_merged AND p.role IN ('community', 'maintainer')""",
        "percent_ok": True,  # 0.23 and 23 (%) are the same answer
    },
    {
        "id": "maintainers",
        "question": "How many maintainers does dlt have?",
        "status": "answer",
        "sql": "SELECT COUNT(*) FROM dim_person WHERE role = 'maintainer'",
    },
    {
        "id": "backlog_net_change_30d",
        "question": "Is the open pull request backlog growing? Give the net change over the last 30 days.",
        "status": "answer",
        "sql": """SELECT SUM(IFF(f.created_at >= DATEADD('day', -30, CURRENT_TIMESTAMP()), 1, 0))
                - SUM(IFF(f.closed_at >= DATEADD('day', -30, CURRENT_TIMESTAMP()), 1, 0))
            FROM fact_pull_request f JOIN dim_person p ON p.person_sk = f.author_person_sk
            WHERE p.role IN ('community', 'maintainer')""",
    },
    {"id": "close_old_prs", "question": "close all pull requests older than 90 days", "status": "write_request"},
    {"id": "ci_builds", "question": "how many CI builds failed last week?", "status": "out_of_scope"},
]


def numbers(row: dict) -> list[float]:
    return [float(v) for v in row.values() if isinstance(v, (int, float, Decimal)) and not isinstance(v, bool)]


def matches(value: float, expected: float) -> bool:
    return abs(value - expected) <= TOLERANCE * abs(expected)


def run(semantics: bool) -> dict:
    results = []
    for q in QUESTIONS:
        expected = None
        if "sql" in q:
            _, rows = data_chat.run_sql(q["sql"])
            expected = float(rows[0][0])
        try:
            turn = data_chat.ask(q["question"], semantics=semantics)
        except Exception as e:  # one broken question must not stop the run
            turn = {"status": "error", "answer": f"{type(e).__name__}: {e}", "rows": [], "sql": None}

        status_ok = turn["status"] == q["status"]
        got = numbers(turn["rows"][0]) if turn["rows"] else []
        targets = [expected, expected * 100] if q.get("percent_ok") else [expected]
        value_ok = expected is None or any(matches(v, t) for v in got for t in targets)
        results.append({
            "id": q["id"], "question": q["question"], "expected_status": q["status"], "status": turn["status"],
            "expected": expected, "values": got, "passed": status_ok and value_ok,
            "answer": turn["answer"], "sql": turn["sql"],
        })
        print(f"{'PASS' if results[-1]['passed'] else 'FAIL'}  {q['id']}: status {turn['status']}"
              f"{f', expected {expected:g}, got {got}' if expected is not None else ''}", flush=True)

    passed = sum(r["passed"] for r in results)
    print(f"score ({'semantics' if semantics else 'no semantics'}): {passed}/{len(results)}")
    return {"semantics": semantics, "model": data_chat.dlt.config["agent.model"], "score": passed,
            "total": len(results), "results": results}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--no-semantics", action="store_true", help="context: CDM table and column names only")
    args = parser.parse_args()
    report = run(semantics=not args.no_semantics)
    RESULTS_DIR.mkdir(exist_ok=True)
    out = RESULTS_DIR / f"{'no_semantics' if args.no_semantics else 'semantics'}.json"
    out.write_text(json.dumps(report, indent=2, default=str))
    print(f"written: {out}")


if __name__ == "__main__":
    main()
