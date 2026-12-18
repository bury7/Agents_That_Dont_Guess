"""Hooks of the waiting_contributors agent job: read the waiting pull requests before the loop, check
the answer after it. The model gets the rows in its prompt and has no tools."""

from typing import Any, Dict, List, Optional

import dlt

WINDOW = 60  # pull requests the agent reads
TOP = 20  # pull requests it returns
_window: List[Dict[str, Any]] = []  # this run's rows, set by validate_input, read by validate_output

# the waiting metric of the CDM (fact_pull_request.is_waiting_for_maintainer, CDM.dbml), longest wait first
QUERY = f"""
SELECT pr.pr_number,
       dp.title,
       p.login AS author,
       ROUND(DATEDIFF('second', pr.waiting_since, CURRENT_TIMESTAMP()) / 86400.0, 1) AS days_waiting,
       (pr.created_at = p.first_pull_request_at) AS is_first_contribution,
       CASE WHEN pr.first_response_at IS NULL THEN 'first_response' ELSE 'reply_to_author' END AS waits_for,
       TO_VARCHAR(pr.created_at, 'YYYY-MM-DD') AS opened,
       TO_VARCHAR(pr.waiting_since, 'YYYY-MM-DD') AS waiting_since
FROM fact_pull_request AS pr
JOIN dim_person AS p ON p.person_sk = pr.author_person_sk
LEFT JOIN dim_pull_request AS dp ON dp.pull_request_sk = pr.pull_request_sk
WHERE pr.is_waiting_for_maintainer
ORDER BY pr.waiting_since, pr.pr_number
LIMIT {WINDOW}
"""


def read_window() -> List[Dict[str, Any]]:
    # read-only: the "reader" destination logs in with the READER role (profile access)
    dataset = dlt.dataset(dlt.destinations.snowflake(destination_name="reader"), "community_response")
    # executed as written: dlt's query rewrite breaks ORDER BY on Snowflake (see data_chat.run_sql)
    with dataset.sql_client as client, client.execute_query(QUERY) as cursor:
        columns = [d[0].lower() for d in cursor.description]
        return [dict(zip(columns, row)) for row in cursor.fetchall()]


def render(rows: List[Dict[str, Any]]) -> str:
    header = "| pr_number | title | author | days_waiting | is_first_contribution | waits_for | opened | waiting_since |"
    lines = [header, "|" + "---|" * 8]
    for r in rows:
        title = str(r["title"] or "").replace("|", "/")
        lines.append(
            f"| {r['pr_number']} | {title} | {r['author']} | {r['days_waiting']} | "
            f"{str(r['is_first_contribution']).lower()} | {r['waits_for']} | {r['opened']} | {r['waiting_since']} |"
        )
    return "\n".join(lines)


def validate_input(inputs: Dict[str, Any]) -> Dict[str, Any]:
    from dlt.hub.run import JobAbortedException

    rows = read_window()
    if not rows:
        # ends the run before the model is called
        raise JobAbortedException(
            "no pull request waits for a maintainer",
            {"summary": "## Longest waits\n- No community pull request waits for a maintainer.", "pull_requests": []},
        )
    _window[:] = rows
    return {**inputs, "waiting_prs": render(rows), "window_size": len(rows)}


def validate_output(output: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    if output.get("status") != "succeeded":
        return None
    # the window is sorted longest wait first: the answer must be its first TOP rows, in order
    top = _window[:TOP]
    expected = [r["pr_number"] for r in top]
    prs = output.get("pull_requests") or []
    got = [p.get("pr_number") for p in prs]
    if got != expected:
        return {**output, "status": "failed",
                "summary": f"## Check\n- Expected pull requests {expected}, got {got}."}
    # the summary is built from the checked list, so it never disagrees with it
    bullets = [f"- #{r['pr_number']} {r['title']} by {r['author']}: {p['sentence']}" for r, p in zip(top, prs)]
    summary = "## Longest waits\n" + "\n".join(bullets) + (
        f"\n\n## Scope\n- Read {len(_window)} waiting pull requests, longest wait first."
    )
    return {**output, "summary": summary}
