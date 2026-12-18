"""Community response of dlt-hub/dlt: GitHub ingest every 6 hours, the CDM after it, two data apps and a weekly agent."""

from dlt.hub import run

import ask_my_data
import community_report
from github_pipeline import load_github as ingest
from transformations.community_response_to_cdm import run_community_response as build_cdm

# data: read in AGENT.md puts it on the access profile; cron is UTC
waiting_contributors = run.agent(
    "agents/waiting_contributors",
    name="waiting_contributors",
    trigger="schedule:0 9 * * 1",
    execute={"concurrency": 1},
)

__all__ = ["ingest", "build_cdm", "waiting_contributors", "ask_my_data", "community_report"]
