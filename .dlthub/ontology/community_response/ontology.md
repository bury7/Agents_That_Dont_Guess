# community_response: ontology

Source: pipeline `github_pipeline`, dataset `github_raw` (Snowflake `AGENTS_COURSE.GITHUB_RAW`), repository dlt-hub/dlt, issues and comments updated from 2025-07-01 on.

Use cases:
1. How long community contributors wait for a first response from the maintainers.
2. Which community pull requests are waiting for a maintainer now.
3. How many new contributors arrive.
4. What share of merged work comes from the community.

## Person

A GitHub account that opens, comments on or reviews issues and pull requests. There is no users table: a Person is
stitched from the `user__*` columns of all three tables by `user__id`. Everyone is included.

| name | type | source | notes |
|---|---|---|---|
| id | bigint | `user__id` of issues, issue_comments, pull_request_reviews | natural key |
| login | text | `user__login` of the three tables | agrees across tables; latest row wins if it ever differs |
| type | text | `user__type` of the three tables | `User` or `Bot` |
| role | text | derived | `maintainer`, `community` or `bot`, see the rule below |
| first_pull_request_at | timestamp | derived from issues | earliest `created_at` of the person's pull requests in the data |

**Maintainer rule**: not a bot, and `author_association` in (OWNER, MEMBER, COLLABORATOR) on any row, OR reviewed at
least 10 distinct pull requests of other authors in the data, OR merged or closed a pull request of another author
(`closed_by__id` of the pull request is the person, its `user__id` someone else; closing another author's pull request
needs triage or write access, same as merging; issue closers do not count). Community: every other person that is
not a bot.
Bots: `user__type = 'Bot'`. On 2026-12-18 the rule gives 15 maintainers: rudolfix, zilto, sh-rp, burnash, Travior
(association and reviews), anuunchin, VioletM, AstrakhantsevaAA, ShreyasGS, lis365b, djudjuu, tetelio (reviews only),
willi-mueller, dat-a-man, donotpush (association only). The closer rule adds ivasio, schrodervictor, alkaline-0,
jorritsandbrink and elviskahoro: 20 maintainers.

**New contributor**: a community person, dated by `first_pull_request_at`.

| relationship | to | via |
|---|---|---|
| authored by (inverse) | Issue, PullRequest, Comment, Review | `user__id` of each table |

## Issue

A row of `issues` with `pull_request__url IS NULL`.

| name | type | source | notes |
|---|---|---|---|
| number | bigint | issues | natural key |
| id | bigint | issues | GitHub id |
| title | text | issues | |
| state | text | issues | open, closed |
| state_reason | text | issues | |
| type_name | text | issues.type__name | GitHub issue type |
| labels | json | issues | |
| assignees | json | issues | |
| comment_count | bigint | issues.comments | |
| locked | bool | issues | |
| author_association | text | issues | role of the author at load time |
| author_id | bigint | issues.user__id | FK Person |
| created_at, updated_at, closed_at | timestamp | issues | `updated_at` is the incremental cursor |

| relationship | to | via |
|---|---|---|
| AUTHORED_BY | Person | issues.user__id |
| COMMENTS_ON (inverse) | Comment | issue_comments.issue_number = issues.number |

## PullRequest

A row of `issues` with `pull_request__url IS NOT NULL`. Same number space as Issue.

| name | type | source | notes |
|---|---|---|---|
| number | bigint | issues | natural key |
| id | bigint | issues | GitHub id of the issue row |
| title | text | issues | |
| state | text | issues | open, closed |
| draft | bool | issues | |
| merged_at | timestamp | issues.pull_request__merged_at | merged = not null |
| closer_id | bigint | issues.closed_by__id | FK Person; used by the maintainer rule and `is_withdrawn` |
| is_withdrawn | bool | derived | closed without merge by its author before any maintainer response |
| labels | json | issues | |
| assignees | json | issues | |
| comment_count | bigint | issues.comments | |
| locked | bool | issues | |
| author_association | text | issues | role of the author at load time |
| author_id | bigint | issues.user__id | FK Person |
| created_at, updated_at, closed_at | timestamp | issues | |

| relationship | to | via |
|---|---|---|
| AUTHORED_BY | Person | issues.user__id |
| COMMENTS_ON (inverse) | Comment | issue_comments.issue_number = issues.number |
| REVIEWS (inverse) | Review | pull_request_reviews._pull_requests_number = issues.number |

## Comment

A comment on the conversation of an issue or a pull request (`issue_comments`).

| name | type | source | notes |
|---|---|---|---|
| id | bigint | issue_comments | natural key |
| issue_number | bigint | issue_comments | FK Issue or PullRequest, parsed from `issue_url` |
| author_association | text | issue_comments | role of the author at load time |
| author_id | bigint | issue_comments.user__id | FK Person |
| minimized_reason | text | issue_comments.minimized__reason | set when the comment was hidden |
| created_at, updated_at | timestamp | issue_comments | `updated_at` is the incremental cursor |

| relationship | to | via |
|---|---|---|
| AUTHORED_BY | Person | issue_comments.user__id |
| COMMENTS_ON | Issue or PullRequest | issue_comments.issue_number = issues.number |

## Review

A review of a pull request (`pull_request_reviews`), all reviews of each pull request loaded in a run.

| name | type | source | notes |
|---|---|---|---|
| id | bigint | pull_request_reviews | natural key |
| pull_request_number | bigint | pull_request_reviews._pull_requests_number | FK PullRequest |
| state | text | pull_request_reviews | COMMENTED, APPROVED, CHANGES_REQUESTED, DISMISSED |
| submitted_at | timestamp | pull_request_reviews | |
| commit_id | text | pull_request_reviews | |
| is_copilot_code_review | bool | pull_request_reviews | |
| author_association | text | pull_request_reviews | role of the author at load time |
| author_id | bigint | pull_request_reviews.user__id | FK Person |

| relationship | to | via |
|---|---|---|
| AUTHORED_BY | Person | pull_request_reviews.user__id |
| REVIEWS | PullRequest | pull_request_reviews._pull_requests_number = issues.number |

## Metrics

Decided on 2026-12-18 for the semantic view.

| metric | question | definition | default |
|---|---|---|---|
| first_time_contributor_wait | How long do first-time contributors wait for a first response? | Hours from created_at to first_response_at on the first pull request of each community person (the PR that dates them as a new contributor); only measurable PRs (created on or after 2025-07-01, not a draft now) that got a response; report the count still without a response next to it, without withdrawn PRs | median; average also defined |
| waiting_community_prs | Which community pull requests are waiting for a maintainer? | Open, not a draft, community author, no maintainer comment or review after COALESCE(author_last_activity_at, created_at); hours waiting = now - waiting_since, computed at query time | list ordered by waiting_since |
| new_contributors_this_month | How many new contributors did we get this month? | Community persons whose first pull request in the data was created in the current calendar month, month to date, UTC | month to date |
| community_share_of_merged_prs | What share of merged pull requests comes from the community? | Merged pull requests by community authors / merged pull requests by non-bot authors (community + maintainers); can be split by the month of merged_at | all data, bots excluded from both parts |
| open_pr_backlog_net_change_30d | Is the open pull request backlog growing? | Non-bot pull requests opened in the last 30 days minus non-bot pull requests closed in the last 30 days; above 0 = growing; drafts included because the draft status of the past is not loaded | last 30 days, non-bot |

## Semantic gaps

1. **New contributors** (use case 3): history starts 2025-07-01, so new contributors per month is reliable only from
   2025-10 on; earlier months overcount.
2. **First response** (use case 1): comments are loaded from `updated_at` 2025-07-01 on. 221 issues and pull requests
   created before 2025-07-01 can miss their earlier comments: measure first response only for items created on or
   after 2025-07-01.
3. **Waiting for a maintainer and first response** (use cases 2 and 1): when a draft pull request became ready for
   review is not loaded, so the wait counts from `created_at`, and a pull request opened as a draft also looks like it
   waited longer for its first response. Pull requests that are drafts now (`draft = true`) are excluded from both the
   first-response and the waiting metrics. It needs the timeline endpoint (`/issues/{number}/timeline`), a new endpoint.
4. **Waiting for a maintainer** (use case 2): commits are not loaded, so an author who pushes fixes without commenting
   looks like they are not waiting. It needs the commits or the timeline events of a pull request, a new endpoint.
5. **First response** (use case 1): a merge or a close by a maintainer without a comment or review is not counted as a
   response, so the first response looks later or missing. `merged_by` is not loaded (`/pulls/{number}`); closers are
   used only to classify maintainers and withdrawn pull requests. On 2026-12-18 (rule with 15 maintainers), of 71
   measurable first pull requests of community persons without a response, 21 were withdrawn by their authors and 7
   were merged or closed by someone else.

## Assumptions and exclusions

- First response = the earliest comment or review by a maintainer on an issue or pull request, not by its author.
- Withdrawn pull request = closed without merge by its own author before any maintainer response: not counted as
  unanswered.
- `author_association` is the role at load time, not at the time of the event; `FIRST_TIME_CONTRIBUTOR` does not appear
  in this data.
- The pipeline merges and never deletes rows: the maintainer set can only grow as data grows.
- Merged work is counted in merged pull requests.
- Waiting for a maintainer: an open pull request, not a draft, by a community author, with no maintainer comment or
  review (any state) after the author's latest comment or review, or after `created_at` when the author has none.
  Comments by other people do not reset the wait.
- Not carried into the ontology: URLs, `node_id`, `gravatar_id`, `user_view_type`, `site_admin`, `closed_by__*`,
  `assignee__*` (the `assignees` JSON holds the assignees), `performed_via_github_app__*`, `issue_dependencies_summary__*`,
  `sub_issues_summary__*`, `status__*`, `type__*` except `type__name`, `_links__*`, and the dlt columns.
- Excluded tables: `issues__performed_via_github_app__events`, `issue_comments__performed_via_github_app__events`
  (excluded by the user), `_dlt_loads`, `_dlt_version`, `_dlt_pipeline_state`.
