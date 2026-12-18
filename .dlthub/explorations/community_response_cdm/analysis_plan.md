# Analysis Plan: community_response_cdm

Dashboard title: **Who waits for the dlt maintainers?** Sections run from the long history to the waiting now.

## Connection
pipeline: community_response_cdm
module:
destination: reader (named Snowflake destination, read-only role READER; the app reads with `dlt.dataset(dlt.destinations.snowflake(destination_name="reader"), "community_response")`)
dataset: community_response

## Dashboard
path: community_report.py

## Profile Summary
| table | rows | key columns | notes |
|-------|------|-------------|-------|
| dim_person | 657 | person_sk, login, role, first_pull_request_at | 20 maintainers, 628 community, 7 bots, 2 placeholder rows; login is PII-like: not shown in section 6 |
| fact_pull_request | 1317 | author_person_sk, created_at, merged_at, closed_at, hours_to_first_response, is_waiting_for_maintainer, waiting_since, is_withdrawn | temporal: created_at, merged_at, closed_at |
| fact_issue | 852 | author_person_sk, author_association, created_at | used for author_association labels only |
| fact_conversation_activity | 5745 | person_sk, author_association, occurred_at | used for author_association labels only |

Metrics are the ones of `.dlthub/ontology/community_response/ontology.ison` (`nodes.Metric`), as written. Months are UTC.
dlt breaks `ORDER BY` on a column alias on Snowflake: every query sorts in an outer `SELECT * FROM (...) ORDER BY`.

## Questions
0. [x] Headline numbers → Chart 0
1. [x] Who is a maintainer: the GitHub label against our maintainer rule → Chart 1
2. [x] How long do first-time and returning community contributors wait for a first response, per month? → Chart 2
3. [x] What share of merged pull requests comes from the community, per month? → Chart 3
4. [x] How many new contributors per month? → Chart 4
5. [x] Is the open pull request backlog growing? → Chart 5
6. [x] How long do the community pull requests that wait now wait? → Chart 6

## Data Gaps
Listed in the dashboard, not charted (from `ontology.ison`, `nodes.SemanticGap`):
1. History starts 2025-07-01: new contributors per month are reliable only from 2025-10 on; earlier months overcount.
2. Comments are loaded from updated_at 2025-07-01 on: issues and pull requests created before 2025-07-01 can miss earlier comments; first response is measured only for items created on or after 2025-07-01.
3. The time a draft pull request became ready for review is not loaded: the wait counts from created_at, and a pull request opened as a draft looks like it waited longer. Drafts now are excluded from first-response and waiting metrics.
4. Commits are not loaded: an author who pushes fixes without commenting looks like they are not waiting.
5. A merge or a close by a maintainer without a comment or review is not counted as a response: merged_by is not loaded.

## Chart 0: Headline tiles
added: 2026-12-18
question: The four headline numbers
type: tiles (mo.stat)
source: fact_pull_request, dim_person
metrics: first_time_contributor_wait (median, with answered / still unanswered / withdrawn), waiting_community_prs, new_contributors_this_month (month to date), community_share_of_merged_prs (community / non-bot merged)

```sql
SELECT
  (SELECT MEDIAN(f.hours_to_first_response) FROM fact_pull_request f JOIN dim_person p ON p.person_sk = f.author_person_sk
     WHERE p.role = 'community' AND f.created_at = p.first_pull_request_at) AS first_time_median_hours,
  (SELECT COUNT(f.hours_to_first_response) FROM fact_pull_request f JOIN dim_person p ON p.person_sk = f.author_person_sk
     WHERE p.role = 'community' AND f.created_at = p.first_pull_request_at) AS first_time_answered,
  (SELECT COUNT(*) FROM fact_pull_request f JOIN dim_person p ON p.person_sk = f.author_person_sk
     WHERE p.role = 'community' AND f.created_at = p.first_pull_request_at AND f.is_response_measurable
       AND f.first_response_at IS NULL AND NOT f.is_withdrawn) AS first_time_unanswered,
  (SELECT COUNT(*) FROM fact_pull_request f JOIN dim_person p ON p.person_sk = f.author_person_sk
     WHERE p.role = 'community' AND f.created_at = p.first_pull_request_at AND f.is_response_measurable
       AND f.is_withdrawn) AS first_time_withdrawn,
  (SELECT COUNT(*) FROM fact_pull_request WHERE is_waiting_for_maintainer) AS waiting_now,
  (SELECT COUNT(*) FROM dim_person WHERE role = 'community'
     AND first_pull_request_at >= DATE_TRUNC('month', CURRENT_TIMESTAMP())) AS new_contributors_mtd,
  (SELECT SUM(CASE WHEN p.role = 'community' THEN 1 ELSE 0 END)
          / NULLIF(SUM(CASE WHEN p.role IN ('community', 'maintainer') THEN 1 ELSE 0 END), 0)
     FROM fact_pull_request f JOIN dim_person p ON p.person_sk = f.author_person_sk WHERE f.is_merged) AS community_merged_share
```

## Chart 1: Who is a maintainer?
added: 2026-12-18
question: People per author_association label next to people per role under our maintainer rule
type: grouped bar, next to a bar of people per role
x: label (OWNER, MEMBER, COLLABORATOR, CONTRIBUTOR, NONE), each person once with their highest label on any row, so the label side adds up to the role side
y: count(people), colour: role (maintainer, community)
source: fact_pull_request, fact_issue, fact_conversation_activity, dim_person (bots and placeholders out)
"12 of the 20 maintainers only ever carry the CONTRIBUTOR label; nobody carries OWNER."

```sql
SELECT * FROM (
  SELECT label, role, COUNT(*) AS people,
         CASE label WHEN 'OWNER' THEN 1 WHEN 'MEMBER' THEN 2 WHEN 'COLLABORATOR' THEN 3 WHEN 'CONTRIBUTOR' THEN 4 ELSE 5 END AS n
  FROM (
    SELECT p.person_sk, p.role,
           CASE MIN(CASE a.author_association WHEN 'OWNER' THEN 1 WHEN 'MEMBER' THEN 2 WHEN 'COLLABORATOR' THEN 3
                                              WHEN 'CONTRIBUTOR' THEN 4 ELSE 5 END)
                WHEN 1 THEN 'OWNER' WHEN 2 THEN 'MEMBER' WHEN 3 THEN 'COLLABORATOR' WHEN 4 THEN 'CONTRIBUTOR' ELSE 'NONE' END AS label
    FROM (
      SELECT author_person_sk AS person_sk, author_association FROM fact_pull_request
      UNION ALL SELECT author_person_sk, author_association FROM fact_issue
      UNION ALL SELECT person_sk, author_association FROM fact_conversation_activity
    ) AS a
    JOIN dim_person AS p ON p.person_sk = a.person_sk
    WHERE p.role IN ('maintainer', 'community')
    GROUP BY p.person_sk, p.role
  ) AS per_person
  GROUP BY label, role
) ORDER BY n, role
```

```sql
SELECT * FROM (
  SELECT role, COUNT(*) AS people FROM dim_person WHERE role IN ('maintainer', 'community') GROUP BY role
) ORDER BY role DESC
```

```altair
labels = alt.Chart(df).mark_bar().encode(
    x=alt.X("label:N", sort=["OWNER", "MEMBER", "COLLABORATOR", "CONTRIBUTOR", "NONE"], title="GitHub author_association"),
    xOffset="role:N",
    y=alt.Y("people:Q", title="People"),
    color=alt.Color("role:N", title="Role under our rule"),
    tooltip=["label:N", "role:N", "people:Q"],
).properties(title="People per GitHub label, split by our role")
roles = alt.Chart(df_roles).mark_bar().encode(
    x=alt.X("role:N", title="Role under our rule"), y=alt.Y("people:Q", title="People"),
    color="role:N", tooltip=["role:N", "people:Q"],
).properties(title="People per role")
labels | roles
```

## Chart 2: First response over time
added: 2026-12-18
question: Median hours to the first maintainer response per month, first-time against returning community contributors
type: line
x: month of created_at (monthly), y: median(hours_to_first_response), colour: first-time / returning
source: fact_pull_request, dim_person
"Pull requests of community authors, measurable and answered; first-time = the author's first pull request in the data. Small months are noisy: answered_prs in the tooltip."

```sql
SELECT * FROM (
  SELECT DATE_TRUNC('month', f.created_at) AS month,
         CASE WHEN f.created_at = p.first_pull_request_at THEN 'first-time' ELSE 'returning' END AS contributor,
         MEDIAN(f.hours_to_first_response) AS median_hours,
         COUNT(f.hours_to_first_response) AS answered_prs
  FROM fact_pull_request f JOIN dim_person p ON p.person_sk = f.author_person_sk
  WHERE p.role = 'community' AND f.hours_to_first_response IS NOT NULL
  GROUP BY 1, 2
) ORDER BY month, contributor
```

```altair
alt.Chart(df).mark_line(point=True).encode(
    x=alt.X("month:T", title="Month opened"),
    y=alt.Y("median_hours:Q", title="Median hours to first response", scale=alt.Scale(type="log")),
    color=alt.Color("contributor:N", title="Contributor"),
    tooltip=["month:T", "contributor:N", alt.Tooltip("median_hours:Q", format=".1f"), "answered_prs:Q"],
).properties(title="Median hours to first response, first-time vs returning community contributors")
```

## Chart 3: Community share of merged pull requests
added: 2026-12-18
question: Share of merged pull requests by community authors per month
type: line
x: month of merged_at (monthly), y: community_merged / non_bot_merged
source: fact_pull_request, dim_person

```sql
SELECT * FROM (
  SELECT DATE_TRUNC('month', f.merged_at) AS month,
         SUM(CASE WHEN p.role = 'community' THEN 1 ELSE 0 END) AS community_merged,
         SUM(CASE WHEN p.role IN ('community', 'maintainer') THEN 1 ELSE 0 END) AS non_bot_merged,
         SUM(CASE WHEN p.role = 'community' THEN 1 ELSE 0 END)
           / NULLIF(SUM(CASE WHEN p.role IN ('community', 'maintainer') THEN 1 ELSE 0 END), 0) AS community_share
  FROM fact_pull_request f JOIN dim_person p ON p.person_sk = f.author_person_sk
  WHERE f.is_merged AND f.merged_at >= '2025-07-01'
  GROUP BY 1
) ORDER BY month
```

```altair
alt.Chart(df).mark_line(point=True).encode(
    x=alt.X("month:T", title="Month merged"),
    y=alt.Y("community_share:Q", title="Community share", axis=alt.Axis(format="%")),
    tooltip=["month:T", alt.Tooltip("community_share:Q", format=".1%"), "community_merged:Q", "non_bot_merged:Q"],
).properties(title="Community share of merged pull requests (bots excluded)")
```

## Chart 4: New contributors per month
added: 2026-12-18
question: New contributors per month, months before 2025-10 marked unreliable
type: bar
x: month of first_pull_request_at (monthly), y: count(community persons), colour: reliable / unreliable
source: dim_person

```sql
SELECT * FROM (
  SELECT DATE_TRUNC('month', first_pull_request_at) AS month, COUNT(*) AS new_contributors,
         CASE WHEN DATE_TRUNC('month', first_pull_request_at) < '2025-10-01' THEN 'unreliable (overcounts)' ELSE 'reliable' END AS reliability
  FROM dim_person
  WHERE role = 'community' AND first_pull_request_at >= '2025-07-01'
  GROUP BY 1
) ORDER BY month
```

```altair
alt.Chart(df).mark_bar().encode(
    x=alt.X("yearmonth(month):O", title="Month of first pull request"),
    y=alt.Y("new_contributors:Q", title="New contributors"),
    color=alt.Color("reliability:N", scale=alt.Scale(domain=["reliable", "unreliable (overcounts)"], range=["#4c78a8", "#c7c7c7"]), title=""),
    tooltip=["month:T", "new_contributors:Q", "reliability:N"],
).properties(title="New contributors per month")
```

## Chart 5: Backlog flow
added: 2026-12-18
question: Non-bot pull requests opened and closed per month, and the net flow
type: grouped bar (opened, closed) with a line (net flow)
x: month (monthly), y: count; net_flow = opened - closed (above 0 = backlog grows)
source: fact_pull_request, dim_person

```sql
SELECT * FROM (
  SELECT COALESCE(o.month, c.month) AS month, COALESCE(o.opened, 0) AS opened, COALESCE(c.closed, 0) AS closed,
         COALESCE(o.opened, 0) - COALESCE(c.closed, 0) AS net_flow
  FROM (
    SELECT DATE_TRUNC('month', f.created_at) AS month, COUNT(*) AS opened
    FROM fact_pull_request f JOIN dim_person p ON p.person_sk = f.author_person_sk
    WHERE p.role IN ('community', 'maintainer') AND f.created_at >= '2025-07-01' GROUP BY 1
  ) AS o
  FULL OUTER JOIN (
    SELECT DATE_TRUNC('month', f.closed_at) AS month, COUNT(*) AS closed
    FROM fact_pull_request f JOIN dim_person p ON p.person_sk = f.author_person_sk
    WHERE p.role IN ('community', 'maintainer') AND f.closed_at >= '2025-07-01' GROUP BY 1
  ) AS c ON c.month = o.month
) ORDER BY month
```

```altair
base = alt.Chart(df).encode(x=alt.X("yearmonth(month):O", title="Month"))
bars = base.transform_fold(["opened", "closed"], as_=["flow", "prs"]).mark_bar().encode(
    xOffset="flow:N", y=alt.Y("prs:Q", title="Pull requests"), color=alt.Color("flow:N", title=""),
    tooltip=["month:T", "flow:N", "prs:Q"],
)
net = base.mark_line(point=True, color="black").encode(
    y=alt.Y("net_flow:Q", title="Net flow (opened - closed)"), tooltip=["month:T", "net_flow:Q"],
)
alt.layer(bars, net).resolve_scale(y="independent").properties(title="Non-bot pull requests opened and closed per month")
```

## Chart 6: Waiting now
added: 2026-12-18
question: Community pull requests waiting for a maintainer now, by how long they wait
type: bar
x: bucket of hours since waiting_since (computed at query time), y: count; no logins
source: fact_pull_request

```sql
SELECT * FROM (
  SELECT CASE WHEN h < 168 THEN 'under 1 week' WHEN h < 672 THEN '1-4 weeks'
              WHEN h < 2160 THEN '1-3 months' ELSE 'over 3 months' END AS waiting_for,
         CASE WHEN h < 168 THEN 1 WHEN h < 672 THEN 2 WHEN h < 2160 THEN 3 ELSE 4 END AS n,
         COUNT(*) AS waiting_prs
  FROM (
    SELECT DATEDIFF('second', waiting_since, CURRENT_TIMESTAMP()) / 3600.0 AS h
    FROM fact_pull_request WHERE is_waiting_for_maintainer
  ) AS w
  GROUP BY 1, 2
) ORDER BY n
```

```altair
alt.Chart(df).mark_bar().encode(
    x=alt.X("waiting_for:N", sort=["under 1 week", "1-4 weeks", "1-3 months", "over 3 months"], title="Waiting for"),
    y=alt.Y("waiting_prs:Q", title="Pull requests"),
    tooltip=["waiting_for:N", "waiting_prs:Q"],
).properties(title="Community pull requests waiting for a maintainer now")
```
