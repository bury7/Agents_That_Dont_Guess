# Agents that don't guess. Who waits for the dlt maintainers?

![dlt 1.33](https://img.shields.io/badge/dlt-1.33-blue)
![Snowflake](https://img.shields.io/badge/warehouse-Snowflake-29B5E8?logo=snowflake&logoColor=white)
![dltHub](https://img.shields.io/badge/deployed%20on-dltHub-6c4cf5)
![Claude Haiku 5.5](https://img.shields.io/badge/model-Claude%20Haiku%205.5-d97757)
![eval 6/10 to 10/10](https://img.shields.io/badge/eval-6%2F10%20%E2%86%92%2010%2F10-2e7d32)

This repository is my project for the free [dltHub](https://dlthub.com) course **Agents that don't guess: semantic views for your data**. I took the custom track: public GitHub data of the [dlt-hub/dlt](https://github.com/dlt-hub/dlt) repository, Snowflake as the warehouse, Claude Code with the dltHub AI Harness as the coding agent, and Claude Haiku 5.5 as the model of the data chat.

![The data chat answers with the agreed metric and shows its SQL](screenshots/1-data-chat.png)

## About the course

An agent knows the column names of a warehouse, but not what they mean. When it does not know something, it guesses, and a confident guess looks exactly like a correct answer. The course is about context: like a new analyst on day one, an agent needs a glossary and the agreed metrics. You build them from your own data as an ontology and a semantic view, then build a data chat and a background agent on that context.

The course modules:

0. Why agents guess, and how to stop them
1. Load data into Snowflake with dlt, incrementally
2. Generate the ontology and a canonical data model with the dltHub AI Harness
3. Agree on the metrics and publish them as a semantic view
4. Look at your data: a report app (optional)
5. The data chat: plan, gate, answer, and a before/after eval
6. Deploy everything on dltHub, with a weekly read-only agent

The course ends with a holiday challenge (until January 10, 2027): finish all the lessons on any source, coding agent or warehouse, post the results on LinkedIn, and tag dltHub. The post shows, for example, one question in the data chat with its answer and SQL, the before/after eval scores, and the weekly report of the background agent. All three are in [Results](#results).

## Goal

My question: **how long do community contributors wait for the dlt maintainers?**

It is a good test for an agent, because the answer depends on words that the column names do not explain. Who is a maintainer? What counts as a first response? When is a pull request still waiting?

## Solution

```
 api.github.com ──▶ github_pipeline (dlt, incremental) ──LOADER──▶ GITHUB_RAW
                                                                       │
                              community_response_to_cdm (dlt transformation)
                                                                       ▼
                        COMMUNITY_RESPONSE: dimensions, facts, ontology tables
                                                                       │
                              COMMUNITY_RESPONSE_SV (semantic view, 5 metrics)
                                                                       │  READER (read-only)
          ┌─────────────────────────┬──────────────────────────────────┼──────────────────────────┐
          ▼                         ▼                                  ▼                          ▼
  community_report.py        ask_my_data.py                    waiting_contributors      Snowflake Cortex Agent
  (report app)               plan ─▶ gate.py ─▶ run ─▶ answer  (weekly agent, dltHub)    (same semantic view)
```

### The context

- **Ontology** ([ontology.md](.dlthub/ontology/community_response/ontology.md)): 5 entities (Person, Issue, PullRequest, Comment, Review), their relationships, and 5 semantic gaps: what this data cannot answer, and why.
- **Data model** ([CDM.dbml](.dlthub/ontology/community_response/CDM.dbml)): `dim_person`, `dim_issue`, `dim_pull_request`, `fact_issue`, `fact_pull_request` and `fact_conversation_activity`, with md5 keys and UNKNOWN rows instead of missing references.
- **Semantic view** ([snowflake_semantic_view.sql](.dlthub/ontology/community_response/snowflake_semantic_view.sql)) with 5 agreed metrics:

| Metric | Agreed meaning |
|---|---|
| `first_time_contributor_wait` | Median hours from a community member's first pull request to the first comment or review by a maintainer |
| `waiting_community_prs` | Open, non-draft community pull requests with no maintainer reply after the author's latest comment |
| `new_contributors_this_month` | People whose first pull request in the data was opened this month |
| `community_share_of_merged_prs` | Share of merged pull requests written by community members, bots excluded |
| `open_pr_backlog_net_change_30d` | Pull requests opened minus closed in the last 30 days, bots excluded |

**Maintainer** is an agreed rule, not a GitHub label: `OWNER`, `MEMBER` or `COLLABORATOR`, or someone who reviewed the pull requests of at least 10 other people, or merged or closed someone else's pull request. GitHub's `author_association` shows most of the dlt team as `CONTRIBUTOR`, because they keep their organization membership private. The rule finds 20 maintainers.

### How the course is covered

| Module | Where it is done |
|---|---|
| 1. Load | [github_pipeline.py](github_pipeline.py): issues and pull requests, comments and reviews, incremental on `updated_at`, written as `LOADER`; tests in [test_github_pipeline.py](tests/test_github_pipeline.py) |
| 2. Ontology and model | [.dlthub/ontology/community_response/](.dlthub/ontology/community_response), [community_response_to_cdm.py](transformations/community_response_to_cdm.py); checks in [tests/sql/](tests/sql): 0 duplicate keys, 0 orphans |
| 3. Metrics and semantic view | [snowflake_semantic_view.sql](.dlthub/ontology/community_response/snowflake_semantic_view.sql); every metric gives the same number through the view and in plain SQL ([semantic_view_vs_sql.sql](tests/sql/semantic_view_vs_sql.sql)) |
| 4. Report app | [community_report.py](community_report.py) (marimo); plan in [analysis_plan.md](.dlthub/explorations/community_response_cdm/analysis_plan.md) |
| 5. Data chat | [gate.py](gate.py) (13 self-test cases), [data_chat.py](data_chat.py), [ask_my_data.py](ask_my_data.py), the eval in [evals/](evals); tests in [test_data_chat.py](tests/test_data_chat.py) |
| 5. A chat that exists | [community_response_ontology.py](community_response_ontology.py) loads the ontology into Snowflake as tables, for a Snowflake Cortex Agent on the same semantic view |
| 6. Deploy and a weekly agent | [\_\_deployment\_\_.py](__deployment__.py), [agents/waiting_contributors/](agents/waiting_contributors); tests in [test_waiting_contributors.py](tests/test_waiting_contributors.py) |

## Results

### Before/after eval

10 fixed questions, the same model (Claude Haiku 5.5) and the same data. Only the context changes ([evals/results/](evals/results)).

| Context | Score |
|---|---|
| Table and column names only (`--no-semantics`) | 6/10 (2 of them passed by luck) |
| The semantic view and the ontology | 10/10 |

Without the semantic view, the agent filtered on GitHub's `FIRST_TIME_CONTRIBUTOR` label. That label never appears in this data, so it found no first-time contributors at all. It also said that the community wrote 51% of the merged pull requests; the agreed answer is 21%.

![Without the semantic view: 0 first-time contributors. With it: 114 hours](screenshots/2-before-after.png)

### The numbers

Data from 2025-07-01 to 2026-12-18:

- A first-time contributor waits a median of **114 hours** (about 4.7 days) for a first response. The average is about 15 days, because a few pull requests wait for months.
- **98** community pull requests are waiting for a maintainer. The longest has waited 287 days.
- The community wrote **20.7%** of the merged pull requests.

### The weekly agent

Every Monday at 09:00 UTC, a read-only agent on dltHub lists the 20 community pull requests that have waited longest for a maintainer. It has no tools: a Python hook reads its rows with the `READER` role before the model starts, and the agent run fails if the answer is not exactly those 20 pull requests in order.

![The weekly agent run on dltHub, logins blurred](screenshots/5-weekly-agent.png)

### The report app and the lineage in Snowflake

| Report app | Snowflake lineage: raw tables, the model, the semantic view |
|---|---|
| ![Report app](screenshots/3-report.png) | ![Snowflake lineage](screenshots/4-snowflake-lineage.png) |

### What this data cannot answer

The ontology records 5 gaps, and the data chat refuses questions about them instead of guessing. For example: the data has no CI builds, the time when a draft became ready for review is not loaded, and a merge without a comment is not counted as a response. See [ontology.md](.dlthub/ontology/community_response/ontology.md#semantic-gaps).

The Snowflake Cortex Agent is set up on the same semantic view, but a Snowflake trial account cannot run Cortex AI functions, so I could not compare its answers.

## Run it

You need [uv](https://docs.astral.sh/uv/), a Snowflake account, a GitHub token, an Anthropic API key and a dltHub account.

1. Create the warehouse `COURSE_WH`, the database `AGENTS_COURSE`, the roles `LOADER` and `READER`, and their service users with key-pair authentication, as the course describes.
2. Put the secrets in `.dlt/dev.secrets.toml` (git ignores every `*.secrets.toml` file):

   ```toml
   [sources.github]
   access_token = "github_pat_..."

   [destination.snowflake.credentials]   # LOADER_USER
   host = "ORGNAME-ACCOUNTNAME"
   database = "AGENTS_COURSE"
   warehouse = "COURSE_WH"
   role = "LOADER"
   username = "LOADER_USER"
   private_key_path = "/path/to/loader_key.p8"

   [destination.reader]
   destination_type = "snowflake"

   [destination.reader.credentials]      # READER_USER: the same fields, role READER

   [agent]
   api_key = "sk-ant-..."
   ```

3. Load, build and test:

   ```bash
   uv sync
   uv run python github_pipeline.py
   uv run python transformations/community_response_to_cdm.py
   uv run python gate.py self-test
   uv run --with pytest python -m pytest tests
   ```

4. Open the apps and run the eval:

   ```bash
   uv run marimo run community_report.py
   uv run marimo run ask_my_data.py
   uv run python evals/run_evals.py --no-semantics
   uv run python evals/run_evals.py
   ```

5. Deploy: put the `LOADER` secrets in `.dlt/prod.secrets.toml` and only the reader in `.dlt/access.secrets.toml`, then run `uv run dlthub deploy`. Set the model key yourself: `uv run dlthub variable set AGENT__API_KEY --secret --profile access`.

## Repository layout

```
├── github_pipeline.py              the dlt pipeline (GitHub REST API to Snowflake)
├── transformations/                the model build (raw tables to the CDM)
├── community_response_ontology.py  the ontology as Snowflake tables
├── .dlthub/ontology/community_response/
│   ├── taxonomy.json
│   ├── ontology.ison, ontology.md  concepts, relationships, gaps, metrics
│   ├── CDM.dbml                    tables and keys
│   └── snowflake_semantic_view.sql the semantic view
├── community_report.py             the report app
├── gate.py                         the SQL gate
├── data_chat.py                    the data chat
├── ask_my_data.py                  the chat app
├── evals/                          the before/after eval and its results
├── agents/waiting_contributors/    the weekly agent
├── __deployment__.py               the deploy manifest
├── tests/                          pytest tests and SQL checks
└── screenshots/
```

## License

[MIT](LICENSE)
