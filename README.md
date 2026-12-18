# Agents that don't guess: semantic views for your data

This is a repository for the project I did on the dltHub course **Agents that don't guess: semantic views for your data**. The course is built around one project that grows module by module: a pipeline, an ontology, a semantic view with agreed metrics, a report, a data chat and a weekly agent. I took the custom track and built it on the public GitHub history of the [dlt-hub/dlt](https://github.com/dlt-hub/dlt) repository, with Snowflake as the warehouse, Claude Code with the dltHub AI Harness as the coding agent, and Claude Haiku 5.5 as the model.

The question my project answers: **how long do community contributors wait for the dlt maintainers?**

![The data chat answers with the agreed metric and shows its SQL](screenshots/1-data-chat.png)

## Overview of the Course

An agent can read the schema of a warehouse, so it knows the column names. It does not know what they mean. When it does not know something, it guesses, and a confident guess looks exactly like a correct answer. The course teaches how to stop the guessing with context: like a new analyst on day one, an agent needs a glossary, the book of agreed metrics, and a reviewer for every query. In the course they are the ontology, the semantic view and a SQL gate.

The course has six modules. I loaded an API into Snowflake with dlt, incrementally, with one role that writes and one that can only read. I generated an ontology and a canonical data model with the dltHub AI Harness. I agreed on what the business terms mean and published them as metrics in a Snowflake semantic view. I built a report app, then a data chat that plans from the context, checks every query with a deterministic gate and runs it read-only. I measured with a before/after eval how much the context improves the answers. At the end I deployed everything on dltHub, with a weekly read-only background agent.

## More about the modules

- **Why agents guess**

  The first module has no code. It explains the three kinds of knowledge that column names do not give an agent: meaning (what a word means in your business), relationships (what joins to what, so nothing is counted twice) and rules (what is allowed, and what the data cannot answer). My data has all three problems. "Maintainer", "first response" and "waiting" are not columns, a pull request is also an issue in the GitHub API, and the history I loaded starts on 2025-07-01.

- **[Load GitHub into Snowflake](github_pipeline.py)**

  I built a dlt pipeline on the GitHub REST API that loads the issues and pull requests, the issue comments and the pull request reviews of dlt-hub/dlt into the dataset `GITHUB_RAW`. Issues and comments load incrementally on `updated_at`, with a lag of one hour, so a second run loads only what changed and never a row twice. The first load gave 2,169 issues (1,317 of them pull requests), 3,293 comments and 2,452 reviews.

  Before the load I set up Snowflake as the course describes: a warehouse that suspends after 60 seconds, a database, and two roles with their own service users and key pairs. `LOADER` writes. `READER` can only read, and everything that answers questions later uses it.

- **[Generate the ontology and the model](.dlthub/ontology/community_response)**

  The AI Harness annotated the raw tables, mapped them to business concepts in a [taxonomy](.dlthub/ontology/community_response/taxonomy.json), and wrote the [ontology](.dlthub/ontology/community_response/ontology.md): 5 entities (Person, Issue, PullRequest, Comment, Review), 8 relationships, and 5 semantic gaps, the questions that this data cannot answer and why. From the ontology it designed a [canonical data model](.dlthub/ontology/community_response/CDM.dbml) and built it with a [dlt transformation](transformations/community_response_to_cdm.py): `dim_person`, `dim_issue`, `dim_pull_request`, `fact_issue`, `fact_pull_request` and `fact_conversation_activity`. The [SQL checks](tests/sql) found 0 duplicate keys and 0 orphan references.

  This is where the most interesting problem of the project came up. GitHub's `author_association` labels only one person as a member of dlt-hub, because the other members keep their organization membership private. Most of the team shows up as `CONTRIBUTOR`, the same label as people from the community. An agent that trusted that column would count the team as community. So "maintainer" became an agreed rule: `OWNER`, `MEMBER` or `COLLABORATOR`, or someone who reviewed the pull requests of at least 10 other people, or merged or closed someone else's pull request. The rule finds 20 maintainers.

- **[Metrics and a semantic view](.dlthub/ontology/community_response/snowflake_semantic_view.sql)**

  I agreed on 5 metrics and the AI Harness published them as the Snowflake semantic view `COMMUNITY_RESPONSE_SV`. It also turned the gaps of the ontology into instructions for Cortex. Each metric was then answered twice, through the view and in plain SQL on the model, and both gave the same number.

  | Metric | Agreed meaning |
  |---|---|
  | `first_time_contributor_wait` | Median hours from a community member's first pull request to the first comment or review by a maintainer |
  | `waiting_community_prs` | Open, non-draft community pull requests with no maintainer reply after the author's latest comment |
  | `new_contributors_this_month` | People whose first pull request in the data was opened this month |
  | `community_share_of_merged_prs` | Share of merged pull requests written by community members, bots excluded |
  | `open_pr_backlog_net_change_30d` | Pull requests opened minus closed in the last 30 days, bots excluded |

  The median is the agreed wait, not the average: the average is about 15 days, because a few pull requests wait for months.

  ![Snowflake lineage: the raw tables, the model and the semantic view](screenshots/4-snowflake-lineage.png)

- **[A report app](community_report.py)**

  With the data-exploration toolkit I built a marimo dashboard, "Who waits for the dlt maintainers?", on the same metrics. It shows the four headline numbers, the maintainers by GitHub label next to the agreed rule, the first response over time, the community share of merged pull requests, new contributors per month, the backlog, and the pull requests waiting now by how long they wait. The data gaps are listed under the charts instead of being charted. Its numbers became the reference for the data chat.

  ![The report app](screenshots/3-report.png)

- **[The data chat](data_chat.py)**

  The data chat has three steps. The model plans the question from the context: the semantic view, and the entities, relationships and gaps of the ontology. A [gate](gate.py) written in plain Python with no model checks the SQL: one read-only `SELECT`, only tables and columns of the model, known metrics, and a `LIMIT` of at most 200. Then the query runs as `READER` and the model answers from the rows, with the number first, the metric, and the limits of the data. A question that asks to change data is refused, and a question about a gap gets "the data cannot answer this" instead of a guess. The [chat app](ask_my_data.py) shows the answer, the rows and the SQL.

  The [eval](evals) asks 10 fixed questions twice, with the same model and data. Only the context changes.

  | Context | Score |
  |---|---|
  | Table and column names only (`--no-semantics`) | 6/10, and 2 of them passed by luck |
  | The semantic view and the ontology | 10/10 |

  Without the semantic view, the agent filtered first-time contributors on GitHub's `FIRST_TIME_CONTRIBUTOR` label. That label never appears in this data, so it found none at all. It also said that the community wrote 51% of the merged pull requests; the agreed answer is 21%.

  ![Without the semantic view: 0 first-time contributors. With it: 114 hours](screenshots/2-before-after.png)

  <details>
  <summary>The same two answers in the data chat app</summary>

  ![The data chat app: without the semantic view on the left, with it on the right](screenshots/2b-before-after-app.png)

  </details>

  The course also shows a chat that exists, such as Snowflake Intelligence, on the same semantic view. I [loaded the ontology into Snowflake as tables](community_response_ontology.py) and set up a Snowflake Cortex Agent on the view with instructions to read them. The Snowflake trial account does not allow Cortex AI functions, so the agent could not answer.

- **[Deploy and a weekly agent](__deployment__.py)**

  The last module moves everything to dltHub. The load runs every 6 hours, and the model rebuilds after every successful load. The report and the data chat run as apps, and they read with the `READER` user only. A [background agent](agents/waiting_contributors) runs every Monday at 09:00 UTC. It has no tools: a Python hook reads the 60 community pull requests that have waited longest for a maintainer, and the model writes one sentence for each of the top 20: how long it waits, whether it is the author's first contribution, and what it waits for. The run fails if the answer is not exactly those 20 pull requests in order. Snowflake's query history shows that the deployed agent's queries ran with the role `READER`.

  ![The weekly agent run on dltHub, logins blurred](screenshots/5-weekly-agent.png)

## Results

- A first-time contributor waits a median of **114 hours** (about 4.7 days) for a first response from a maintainer.
- **98** community pull requests were waiting for a maintainer on 2026-12-18.
- The community wrote **20.7%** of the merged pull requests.
- With the semantic view, the data chat answered **10 of 10** eval questions correctly. With column names only, it answered 6.

The main lesson for me: before writing any SQL, agree on what the words mean. One word, "maintainer", changed the community share of merged pull requests more than any model or query would.

## How to run it

You need [uv](https://docs.astral.sh/uv/), a Snowflake account with the roles and users from the course, a GitHub token, an Anthropic API key and a dltHub account. The secrets go in `.dlt/dev.secrets.toml`, which git ignores: the GitHub token, the `LOADER` credentials as `destination.snowflake`, the `READER` credentials as `destination.reader`, and `agent.api_key`.

```bash
uv sync
uv run python github_pipeline.py                          # load
uv run python transformations/community_response_to_cdm.py # build the model
uv run python gate.py self-test                           # the gate
uv run --with pytest python -m pytest tests               # the tests
uv run marimo run community_report.py                     # the report
uv run marimo run ask_my_data.py                          # the data chat
uv run python evals/run_evals.py --no-semantics           # the eval, before
uv run python evals/run_evals.py                          # the eval, after
```

## Postscript

The dltHub schedules are paused now that the course is over, so nothing loads or calls the model on its own. No secrets or keys are in this repository: the credentials stay in the git-ignored `*.secrets.toml` files and the dltHub secret variables. The logins in the screenshots are blurred.

## License

This repository is provided for educational and reference purposes under the MIT License.
