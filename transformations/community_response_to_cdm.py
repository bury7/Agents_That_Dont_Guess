"""Build the community_response CDM (.dlthub/ontology/community_response/CDM.dbml) from github_raw on Snowflake.

Facts are derived from the source tables, never from the dim_* outputs: the person-role logic is a shared CTE.
Key contract: every surrogate key is text, md5('<entity>:' || natural key); sentinels '-1' UNKNOWN, '-2' NOT_APPLICABLE.
"""

import dlt
from dlt.hub import run

from github_pipeline import load_github as ingest

SRC = "github_raw"
MAINTAINER_MIN_PRS_REVIEWED = 10

# one row per person and row they appear on; bots included
PERSON_ROWS = f"""
person_rows AS (
    SELECT user__id AS uid, user__login AS login, user__type AS user_type,
           author_association AS assoc, updated_at AS seen_at
    FROM {SRC}.issues
    UNION ALL
    SELECT user__id, user__login, user__type, author_association, updated_at FROM {SRC}.issue_comments
    UNION ALL
    SELECT user__id, user__login, user__type, author_association, submitted_at FROM {SRC}.pull_request_reviews
)"""

# maintainer = association OWNER/MEMBER/COLLABORATOR on any row OR >= 10 distinct PRs of others reviewed
# OR merged/closed a PR of another author (needs triage or write access; issue closers do not count); bots apart
PERSON_ROLE = f"""
{PERSON_ROWS},
reviews_of_others AS (
    SELECT r.user__id AS uid, COUNT(DISTINCT r._pull_requests_number) AS prs_reviewed
    FROM {SRC}.pull_request_reviews AS r
    JOIN {SRC}.issues AS i ON i.number = r._pull_requests_number
    WHERE r.user__id <> i.user__id
    GROUP BY r.user__id
),
closers_of_others AS (
    SELECT DISTINCT closed_by__id AS uid
    FROM {SRC}.issues
    WHERE pull_request__url IS NOT NULL AND closed_by__id IS NOT NULL AND closed_by__id <> user__id
),
person_role AS (
    SELECT p.uid,
           CASE
               WHEN MAX(p.user_type) = 'Bot' THEN 'bot'
               WHEN MAX(CASE WHEN p.assoc IN ('OWNER', 'MEMBER', 'COLLABORATOR') THEN 1 ELSE 0 END) = 1
                    OR COALESCE(MAX(r.prs_reviewed), 0) >= {MAINTAINER_MIN_PRS_REVIEWED}
                    OR MAX(CASE WHEN c.uid IS NOT NULL THEN 1 ELSE 0 END) = 1 THEN 'maintainer'
               ELSE 'community'
           END AS role
    FROM person_rows AS p
    LEFT JOIN reviews_of_others AS r ON r.uid = p.uid
    LEFT JOIN closers_of_others AS c ON c.uid = p.uid
    GROUP BY p.uid
)"""

# comments and reviews of issues and pull requests
ACTIVITY_ROWS = f"""
activity AS (
    SELECT 'comment' AS activity_type, c.id AS source_id, c.issue_number AS item_number, c.user__id AS uid,
           c.author_association, CAST(NULL AS VARCHAR) AS review_state, c.created_at AS occurred_at
    FROM {SRC}.issue_comments AS c
    UNION ALL
    SELECT 'review', r.id, r._pull_requests_number, r.user__id, r.author_association, r.state, r.submitted_at
    FROM {SRC}.pull_request_reviews AS r
)"""

# the same rows with the role of the writer; needs PERSON_ROLE before it
ACTIVITY = f"""{ACTIVITY_ROWS},
activity_role AS (
    SELECT a.*, pr.role FROM activity AS a JOIN person_role AS pr ON pr.uid = a.uid
)"""


def item_metrics(is_pr: bool) -> str:
    """CTEs over the items of one kind: first response, latest author and maintainer activity, counts."""
    kind = "IS NOT NULL" if is_pr else "IS NULL"
    return f"""
items AS (
    SELECT i.*, pr.role AS author_role
    FROM {SRC}.issues AS i
    LEFT JOIN person_role AS pr ON pr.uid = i.user__id
    WHERE i.pull_request__url {kind}
),
item_activity AS (
    SELECT it.number, a.uid, a.activity_type, a.source_id, a.occurred_at,
           (a.role = 'maintainer' AND a.uid <> it.user__id) AS is_maintainer_response,
           (a.uid = it.user__id) AS is_by_author
    FROM items AS it
    JOIN activity_role AS a ON a.item_number = it.number
),
agg AS (
    SELECT number,
           MIN(CASE WHEN is_maintainer_response THEN occurred_at END) AS first_response_at,
           MAX(CASE WHEN is_by_author THEN occurred_at END) AS author_last_activity_at,
           MAX(CASE WHEN is_maintainer_response THEN occurred_at END) AS last_maintainer_activity_at,
           SUM(CASE WHEN activity_type = 'comment' THEN 1 ELSE 0 END) AS comment_count,
           SUM(CASE WHEN activity_type = 'review' THEN 1 ELSE 0 END) AS review_count
    FROM item_activity
    GROUP BY number
),
first_responder AS (
    SELECT number, uid
    FROM (
        SELECT number, uid,
               ROW_NUMBER() OVER (PARTITION BY number ORDER BY occurred_at, activity_type, source_id) AS rn
        FROM item_activity
        WHERE is_maintainer_response
    ) AS ranked
    WHERE rn = 1
)"""


def person_sk(uid: str) -> str:
    return f"COALESCE(MD5('person:' || CAST({uid} AS VARCHAR)), '-1')"


SK = {"data_type": "text", "nullable": False}
SK_NULLABLE = {"data_type": "text", "nullable": True}
TS = {"data_type": "timestamp", "nullable": True}
BOOL = {"data_type": "bool", "nullable": True}
BIGINT = {"data_type": "bigint", "nullable": True}
TEXT = {"data_type": "text", "nullable": True}
JSON = {"data_type": "json", "nullable": True}

# a top-level UNION is not a SELECT for SqlModel: every query with sentinels is wrapped in SELECT * FROM (...)
SENTINELS = "SELECT '-1' AS sk, 'UNKNOWN' AS label UNION ALL SELECT '-2', 'NOT_APPLICABLE'"


@dlt.source
def community_response_to_cdm(dataset: dlt.Dataset):
    # dimensions first
    yield dim_person(dataset)
    yield dim_issue(dataset)
    yield dim_pull_request(dataset)
    # facts after
    yield fact_issue(dataset)
    yield fact_pull_request(dataset)
    yield fact_conversation_activity(dataset)


@dlt.hub.transformation(
    write_disposition="replace",
    columns={
        "person_sk": SK,
        "source_id": BIGINT,
        "source_pipeline": TEXT,
        "login": TEXT,
        "user_type": TEXT,
        "role": TEXT,
        "first_pull_request_at": TS,
    },
)
def dim_person(dataset: dlt.Dataset):
    yield dataset(
        f"""
        WITH {PERSON_ROLE},
        latest AS (
            SELECT uid, login, user_type,
                   ROW_NUMBER() OVER (PARTITION BY uid ORDER BY seen_at DESC) AS rn
            FROM person_rows
        ),
        first_pr AS (
            SELECT user__id AS uid, MIN(created_at) AS first_pull_request_at
            FROM {SRC}.issues
            WHERE pull_request__url IS NOT NULL
            GROUP BY user__id
        )
        SELECT * FROM (
        SELECT {person_sk("l.uid")} AS person_sk, l.uid AS source_id, 'github_pipeline' AS source_pipeline,
               l.login, l.user_type, r.role, f.first_pull_request_at
        FROM latest AS l
        JOIN person_role AS r ON r.uid = l.uid
        LEFT JOIN first_pr AS f ON f.uid = l.uid
        WHERE l.rn = 1
        UNION ALL
        SELECT sk, CAST(NULL AS BIGINT), 'github_pipeline', label, CAST(NULL AS VARCHAR), LOWER(label),
               CAST(NULL AS TIMESTAMP)
        FROM ({SENTINELS}) AS s
        ) AS u
        """
    )


def item_dimension(is_pr: bool) -> str:
    entity = "pull_request" if is_pr else "issue"
    kind = "IS NOT NULL" if is_pr else "IS NULL"
    extra = "draft AS is_draft" if is_pr else "state_reason, type__name AS type_name"
    extra_null = "CAST(NULL AS BOOLEAN)" if is_pr else "CAST(NULL AS VARCHAR), CAST(NULL AS VARCHAR)"
    return f"""
        SELECT * FROM (
        SELECT MD5('{entity}:' || CAST(number AS VARCHAR)) AS {entity}_sk, number AS source_id,
               'github_pipeline' AS source_pipeline, id AS github_id, title, state, {extra},
               labels, assignees, locked AS is_locked
        FROM {SRC}.issues
        WHERE pull_request__url {kind}
        UNION ALL
        SELECT sk, CAST(NULL AS BIGINT), 'github_pipeline', CAST(NULL AS BIGINT), label, CAST(NULL AS VARCHAR),
               {extra_null}, NULL, NULL, CAST(NULL AS BOOLEAN)
        FROM ({SENTINELS}) AS s
        ) AS u
        """


ITEM_DIM_COLUMNS = {
    "source_id": BIGINT,
    "source_pipeline": TEXT,
    "github_id": BIGINT,
    "title": TEXT,
    "state": TEXT,
    "labels": JSON,
    "assignees": JSON,
    "is_locked": BOOL,
}


@dlt.hub.transformation(
    write_disposition="replace",
    columns={"issue_sk": SK, **ITEM_DIM_COLUMNS, "state_reason": TEXT, "type_name": TEXT},
)
def dim_issue(dataset: dlt.Dataset):
    yield dataset(item_dimension(is_pr=False))


@dlt.hub.transformation(
    write_disposition="replace",
    columns={"pull_request_sk": SK, **ITEM_DIM_COLUMNS, "is_draft": BOOL},
)
def dim_pull_request(dataset: dlt.Dataset):
    yield dataset(item_dimension(is_pr=True))


# history of comments starts 2025-07-01: first response is measured only for items created from then on
HISTORY_START = "TO_TIMESTAMP_TZ('2025-07-01 00:00:00 +00:00')"

ITEM_FACT_COLUMNS = {
    "author_person_sk": SK,
    "first_responder_person_sk": SK,
    "author_association": TEXT,
    "created_at": TS,
    "first_response_at": TS,
    "closed_at": TS,
    "updated_at": TS,
    "is_open": BOOL,
    "is_response_measurable": BOOL,
    "hours_to_first_response": {"data_type": "double", "nullable": True},
    "comment_count": BIGINT,
}


@dlt.hub.transformation(
    write_disposition="replace",
    columns={"issue_sk": SK, "issue_number": BIGINT, **ITEM_FACT_COLUMNS},
)
def fact_issue(dataset: dlt.Dataset):
    yield dataset(
        f"""
        WITH {PERSON_ROLE}, {ACTIVITY}, {item_metrics(is_pr=False)},
        measured AS (
            SELECT it.*, ag.first_response_at, ag.comment_count, fr.uid AS responder_uid,
                   (it.created_at >= {HISTORY_START}) AS is_response_measurable
            FROM items AS it
            LEFT JOIN agg AS ag ON ag.number = it.number
            LEFT JOIN first_responder AS fr ON fr.number = it.number
        )
        SELECT MD5('issue:' || CAST(it.number AS VARCHAR)) AS issue_sk,
               {person_sk("it.user__id")} AS author_person_sk,
               COALESCE(MD5('person:' || CAST(it.responder_uid AS VARCHAR)), '-2') AS first_responder_person_sk,
               it.number AS issue_number, it.author_association, it.created_at, it.first_response_at,
               it.closed_at, it.updated_at, (it.state = 'open') AS is_open, it.is_response_measurable,
               CASE WHEN it.is_response_measurable AND it.first_response_at IS NOT NULL
                    THEN DATEDIFF('second', it.created_at, it.first_response_at) / 3600.0 END
                   AS hours_to_first_response,
               COALESCE(it.comment_count, 0) AS comment_count
        FROM measured AS it
        """,
        query_dialect="snowflake",
    )


@dlt.hub.transformation(
    write_disposition="replace",
    columns={
        "pull_request_sk": SK,
        "pr_number": BIGINT,
        **ITEM_FACT_COLUMNS,
        "author_last_activity_at": TS,
        "last_maintainer_activity_at": TS,
        "merged_at": TS,
        "is_draft": BOOL,
        "is_merged": BOOL,
        "is_withdrawn": BOOL,
        "is_waiting_for_maintainer": BOOL,
        "waiting_since": TS,
        "review_count": BIGINT,
    },
)
def fact_pull_request(dataset: dlt.Dataset):
    yield dataset(
        f"""
        WITH {PERSON_ROLE}, {ACTIVITY}, {item_metrics(is_pr=True)},
        measured AS (
            SELECT it.*, ag.first_response_at, ag.author_last_activity_at, ag.last_maintainer_activity_at,
                   ag.comment_count, ag.review_count, fr.uid AS responder_uid,
                   COALESCE(it.draft, FALSE) AS is_draft_now,
                   (it.created_at >= {HISTORY_START} AND NOT COALESCE(it.draft, FALSE)) AS is_response_measurable,
                   -- waiting: no maintainer comment or review after the author's latest one (or after created_at)
                   (it.state = 'open' AND NOT COALESCE(it.draft, FALSE) AND it.author_role = 'community'
                    AND (ag.last_maintainer_activity_at IS NULL
                         OR ag.last_maintainer_activity_at <= COALESCE(ag.author_last_activity_at, it.created_at))
                   ) AS is_waiting_for_maintainer
            FROM items AS it
            LEFT JOIN agg AS ag ON ag.number = it.number
            LEFT JOIN first_responder AS fr ON fr.number = it.number
        )
        SELECT MD5('pull_request:' || CAST(it.number AS VARCHAR)) AS pull_request_sk,
               {person_sk("it.user__id")} AS author_person_sk,
               COALESCE(MD5('person:' || CAST(it.responder_uid AS VARCHAR)), '-2') AS first_responder_person_sk,
               it.number AS pr_number, it.author_association, it.created_at, it.first_response_at,
               it.author_last_activity_at, it.last_maintainer_activity_at,
               it.pull_request__merged_at AS merged_at, it.closed_at, it.updated_at,
               (it.state = 'open') AS is_open, it.is_draft_now AS is_draft,
               (it.pull_request__merged_at IS NOT NULL) AS is_merged,
               -- withdrawn: closed without merge by its own author before any maintainer response
               (it.state = 'closed' AND it.pull_request__merged_at IS NULL AND it.closed_by__id = it.user__id
                AND it.first_response_at IS NULL) AS is_withdrawn,
               it.is_response_measurable,
               CASE WHEN it.is_response_measurable AND it.first_response_at IS NOT NULL
                    THEN DATEDIFF('second', it.created_at, it.first_response_at) / 3600.0 END
                   AS hours_to_first_response,
               it.is_waiting_for_maintainer,
               CASE WHEN it.is_waiting_for_maintainer THEN COALESCE(it.author_last_activity_at, it.created_at) END
                   AS waiting_since,
               COALESCE(it.comment_count, 0) AS comment_count,
               COALESCE(it.review_count, 0) AS review_count
        FROM measured AS it
        """,
        query_dialect="snowflake",
    )


@dlt.hub.transformation(
    write_disposition="replace",
    columns={
        "activity_sk": SK,
        "activity_type": TEXT,
        "source_id": BIGINT,
        "person_sk": SK,
        "issue_sk": SK,
        "pull_request_sk": SK,
        "item_number": BIGINT,
        "author_association": TEXT,
        "review_state": TEXT,
        "occurred_at": TS,
        "is_by_item_author": BOOL,
    },
)
def fact_conversation_activity(dataset: dlt.Dataset):
    yield dataset(
        f"""
        WITH {ACTIVITY_ROWS}
        SELECT MD5(a.activity_type || ':' || CAST(a.source_id AS VARCHAR)) AS activity_sk,
               a.activity_type, a.source_id, {person_sk("a.uid")} AS person_sk,
               CASE WHEN i.number IS NULL THEN '-1'
                    WHEN i.pull_request__url IS NULL THEN MD5('issue:' || CAST(i.number AS VARCHAR))
                    ELSE '-2' END AS issue_sk,
               CASE WHEN i.number IS NULL THEN '-1'
                    WHEN i.pull_request__url IS NOT NULL THEN MD5('pull_request:' || CAST(i.number AS VARCHAR))
                    ELSE '-2' END AS pull_request_sk,
               a.item_number, a.author_association, a.review_state, a.occurred_at,
               (a.uid = i.user__id) AS is_by_item_author
        FROM activity AS a
        LEFT JOIN {SRC}.issues AS i ON i.number = a.item_number
        """
    )


@run.pipeline("community_response_cdm", name="build_cdm", trigger=ingest.success)
def run_community_response() -> None:
    # the source pipeline, created again: same name, destination and dataset; no local state needed
    source_pipeline = dlt.pipeline("github_pipeline", destination="snowflake", dataset_name="github_raw")
    cdm_pipeline = dlt.pipeline(
        "community_response_cdm", destination="snowflake", dataset_name="community_response"
    )
    print(cdm_pipeline.run(community_response_to_cdm(source_pipeline.dataset())))  # noqa: T201


if __name__ == "__main__":
    run_community_response()
