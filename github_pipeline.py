"""Load issues, pull requests, comments and reviews of dlt-hub/dlt into Snowflake (dataset github_raw)."""

import time
from typing import Any, Dict, Optional

import dlt
from dlt.hub import run
from dlt.hub.run import trigger
from dlt.sources.rest_api import RESTAPIConfig, rest_api_resources

DROP_KEYS = {"body", "reactions"}
RATE_LIMIT_FLOOR = 100  # sleep until the reset once fewer requests than this are left
rate_limit: Dict[str, Optional[str]] = {"remaining": None, "reset": None}


def watch_rate_limit(response: Any, *args: Any, **kwargs: Any) -> Any:
    """Track GitHub's 5000 requests/hour budget and wait for the reset before it runs out."""
    remaining = response.headers.get("x-ratelimit-remaining")
    reset = response.headers.get("x-ratelimit-reset")
    if remaining is not None:
        rate_limit.update(remaining=remaining, reset=reset)
        if int(remaining) < RATE_LIMIT_FLOOR and reset:
            wait = max(int(reset) - time.time(), 0) + 5
            print(f"GitHub rate limit: {remaining} left, sleeping {wait:.0f}s")  # noqa: T201
            time.sleep(wait)
    return response


def drop_avatar_urls(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: drop_avatar_urls(v) for k, v in value.items() if k != "avatar_url"}
    if isinstance(value, list):
        return [drop_avatar_urls(v) for v in value]
    return value


def clean(item: Dict[str, Any]) -> Dict[str, Any]:
    """Drop body texts, reactions and every avatar_url."""
    return drop_avatar_urls({k: v for k, v in item.items() if k not in DROP_KEYS})


def add_issue_number(comment: Dict[str, Any]) -> Dict[str, Any]:
    # issue_url ends with /issues/<number>
    comment["issue_number"] = int(comment["issue_url"].rsplit("/", 1)[1])
    return comment


# columns that must exist even when every loaded value is null
AUTHOR_COLUMNS = {
    "author_association": {"data_type": "text"},
    "user__login": {"data_type": "text"},
    "user__type": {"data_type": "text"},
}


@dlt.source(name="github")
def github_source(
    access_token: str = dlt.secrets.value,
    repo: str = "dlt-hub/dlt",
    start_date: str = "2025-07-01T00:00:00Z",
) -> Any:
    """Issues and pull requests, issue comments and pull request reviews of one GitHub repo.

    Args:
        access_token: GitHub token, from `sources.github.access_token`.
        repo: owner/name of the repository.
        start_date: initial value of the `since` cursor on `updated_at` (ISO 8601).
    """
    client: Dict[str, Any] = {
        "base_url": f"https://api.github.com/repos/{repo}/",
        "auth": {"type": "bearer", "token": access_token},
        "headers": {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"},
        "paginator": "header_link",
    }
    defaults: Dict[str, Any] = {
        "primary_key": "id",
        "write_disposition": "merge",
        "endpoint": {"params": {"per_page": 100}, "response_actions": [watch_rate_limit]},
    }
    since = {
        "type": "incremental",
        "cursor_path": "updated_at",
        "initial_value": start_date,
        # re-fetch the last hour every run: catches late updated_at writes, merge on id dedups
        "lag": 3600,
    }

    base: RESTAPIConfig = {
        "client": client,
        "resource_defaults": defaults,
        "resources": [
            {
                # /issues returns pull requests too: they carry a `pull_request` object
                "name": "issues",
                "endpoint": {
                    "path": "issues",
                    "params": {"state": "all", "sort": "updated", "direction": "asc", "since": since},
                },
                "columns": {
                    **AUTHOR_COLUMNS,
                    "number": {"data_type": "bigint"},
                    "state": {"data_type": "text"},
                    "created_at": {"data_type": "timestamp"},
                    "updated_at": {"data_type": "timestamp"},
                    "closed_at": {"data_type": "timestamp"},
                    "draft": {"data_type": "bool"},
                    "pull_request__merged_at": {"data_type": "timestamp"},
                    # JSON columns, not child tables: one flat table per endpoint
                    "labels": {"data_type": "json"},
                    "assignees": {"data_type": "json"},
                },
                "processing_steps": [{"map": clean}],
            },
            {
                "name": "issue_comments",
                "endpoint": {
                    "path": "issues/comments",
                    "params": {"sort": "updated", "direction": "asc", "since": since},
                },
                "columns": {
                    **AUTHOR_COLUMNS,
                    "issue_number": {"data_type": "bigint"},
                    "created_at": {"data_type": "timestamp"},
                    "updated_at": {"data_type": "timestamp"},
                },
                "processing_steps": [{"map": clean}, {"map": add_issue_number}],
            },
        ],
    }
    issues, issue_comments = rest_api_resources(base)

    @dlt.transformer(data_from=issues, selected=False)
    def pull_requests(items: Any) -> Any:
        """Only the pull requests among the issues of this run."""
        yield [i for i in items if i.get("pull_request")]

    reviews: RESTAPIConfig = {
        "client": client,
        "resource_defaults": defaults,
        "resources": [
            pull_requests,
            {
                "name": "pull_request_reviews",
                "endpoint": {"path": "pulls/{resources.pull_requests.number}/reviews"},
                "include_from_parent": ["number"],  # column _pull_requests_number
                "columns": {
                    **AUTHOR_COLUMNS,
                    "submitted_at": {"data_type": "timestamp"},
                    "state": {"data_type": "text"},
                    "_pull_requests_number": {"data_type": "bigint"},
                },
                "processing_steps": [{"map": clean}],
            },
        ],
    }
    # returns [pull_requests, pull_request_reviews]; pull_requests stays deselected (no table)
    return [issues, issue_comments, *rest_api_resources(reviews)]


@run.pipeline("github_pipeline", name="ingest", trigger=trigger.schedule("0 */6 * * *"))
def load_github() -> None:
    pipeline = dlt.pipeline(
        pipeline_name="github_pipeline",
        destination="snowflake",
        dataset_name="github_raw",
    )
    load_info = pipeline.run(github_source())
    print(load_info)  # noqa: T201
    print(f"GitHub rate limit left: {rate_limit['remaining']}, resets at {rate_limit['reset']}")  # noqa: T201


if __name__ == "__main__":
    load_github()
