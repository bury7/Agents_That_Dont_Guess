-- community_response: semantic view over the CDM tables of AGENTS_COURSE.COMMUNITY_RESPONSE
-- Source of truth for COMMUNITY_RESPONSE_SV. Built from taxonomy.json, ontology.ison/.md and CDM.dbml.
-- Deploy as role LOADER (owner of the schema). No AI_VERIFIED_QUERIES, by the user's choice.
-- DIM_PERSON appears twice: people (authors and writers) and first_responders, so that FACT_ISSUE and
-- FACT_PULL_REQUEST have one path to each and no metric needs USING.
-- Snowflake limit: a query cannot select FACTS with DIMENSIONS ("Querying FACTS with DIMENSIONS in a semantic view is
-- not supported"). hours_waiting is therefore a dimension (for the list of waiting pull requests) and waiting_hours
-- the fact behind the waiting metrics; both use the same expression.
CREATE OR REPLACE SEMANTIC VIEW AGENTS_COURSE.COMMUNITY_RESPONSE.COMMUNITY_RESPONSE_SV
  TABLES (
    people AS AGENTS_COURSE.COMMUNITY_RESPONSE.DIM_PERSON PRIMARY KEY (person_sk)
      WITH SYNONYMS ('user', 'author', 'contributor', 'maintainer', 'commenter', 'reviewer', 'bot', 'account')
      COMMENT = 'A GitHub account that opens, comments on or reviews issues and pull requests of dlt-hub/dlt: a maintainer, a community contributor or a bot.',
    first_responders AS AGENTS_COURSE.COMMUNITY_RESPONSE.DIM_PERSON PRIMARY KEY (person_sk)
      WITH SYNONYMS ('responder', 'first responder', 'answering maintainer')
      COMMENT = 'The maintainer who gave the first response on an issue or pull request. NOT_APPLICABLE when nobody responded yet.',
    issues AS AGENTS_COURSE.COMMUNITY_RESPONSE.DIM_ISSUE PRIMARY KEY (issue_sk)
      WITH SYNONYMS ('issue', 'ticket', 'bug report', 'feature request')
      COMMENT = 'An issue of dlt-hub/dlt, not a pull request.',
    pull_requests AS AGENTS_COURSE.COMMUNITY_RESPONSE.DIM_PULL_REQUEST PRIMARY KEY (pull_request_sk)
      WITH SYNONYMS ('pull request', 'PR', 'contribution', 'merged work')
      COMMENT = 'A pull request of dlt-hub/dlt.',
    issue_tracking AS AGENTS_COURSE.COMMUNITY_RESPONSE.FACT_ISSUE PRIMARY KEY (issue_sk)
      WITH SYNONYMS ('issue lifecycle', 'issue response')
      COMMENT = 'One row per issue: when it was opened, first answered by a maintainer and closed.',
    pull_request_tracking AS AGENTS_COURSE.COMMUNITY_RESPONSE.FACT_PULL_REQUEST PRIMARY KEY (pull_request_sk)
      WITH SYNONYMS ('pull request lifecycle', 'PR backlog', 'merged pull requests')
      COMMENT = 'One row per pull request: when it was opened, first answered by a maintainer, merged and closed, and whether it waits for a maintainer now.',
    conversations AS AGENTS_COURSE.COMMUNITY_RESPONSE.FACT_CONVERSATION_ACTIVITY PRIMARY KEY (activity_sk)
      WITH SYNONYMS ('comment', 'review', 'reply', 'response', 'conversation activity')
      COMMENT = 'One row per comment or review on an issue or pull request.'
  )
  RELATIONSHIPS (
    pull_request_tracking_to_pull_requests AS pull_request_tracking (pull_request_sk) REFERENCES pull_requests,
    pull_request_tracking_to_people AS pull_request_tracking (author_person_sk) REFERENCES people,
    pull_request_tracking_to_first_responders AS pull_request_tracking (first_responder_person_sk) REFERENCES first_responders,
    issue_tracking_to_issues AS issue_tracking (issue_sk) REFERENCES issues,
    issue_tracking_to_people AS issue_tracking (author_person_sk) REFERENCES people,
    issue_tracking_to_first_responders AS issue_tracking (first_responder_person_sk) REFERENCES first_responders,
    conversations_to_people AS conversations (person_sk) REFERENCES people,
    conversations_to_issues AS conversations (issue_sk) REFERENCES issues,
    conversations_to_pull_requests AS conversations (pull_request_sk) REFERENCES pull_requests
  )
  FACTS (
    people.new_contributor_flag AS CASE WHEN people.role = 'community' AND people.first_pull_request_at IS NOT NULL THEN 1 ELSE 0 END
      COMMENT = '1 for a new contributor: a community person with a first pull request in the data.',
    people.new_contributor_month_to_date_flag AS CASE WHEN people.role = 'community'
        AND people.first_pull_request_at >= DATE_TRUNC('month', CURRENT_TIMESTAMP()) THEN 1 ELSE 0 END
      COMMENT = '1 for a community person whose first pull request was created this calendar month, month to date, UTC.',
    issue_tracking.issue_hours_to_first_response AS issue_tracking.hours_to_first_response
      COMMENT = 'Hours from creation to the first maintainer comment. NULL unless measurable and answered. Not additive.',
    issue_tracking.issue_comment_count AS issue_tracking.comment_count,
    issue_tracking.open_issue_flag AS CASE WHEN issue_tracking.is_open THEN 1 ELSE 0 END,
    pull_request_tracking.pr_hours_to_first_response AS pull_request_tracking.hours_to_first_response
      COMMENT = 'Hours from creation to the first maintainer comment or review. NULL unless measurable (created on or after 2025-07-01, not a draft now) and answered. Not additive.',
    pull_request_tracking.pr_comment_count AS pull_request_tracking.comment_count,
    pull_request_tracking.pr_review_count AS pull_request_tracking.review_count,
    pull_request_tracking.waiting_hours AS CASE WHEN pull_request_tracking.is_waiting_for_maintainer
        THEN DATEDIFF('second', pull_request_tracking.waiting_since, CURRENT_TIMESTAMP()) / 3600.0 END
      COMMENT = 'Hours since waiting_since, computed at query time, for the waiting metrics. NULL when not waiting.',
    pull_request_tracking.waiting_flag AS CASE WHEN pull_request_tracking.is_waiting_for_maintainer THEN 1 ELSE 0 END,
    pull_request_tracking.first_time_wait_hours AS CASE WHEN pull_request_tracking.created_at = people.first_pull_request_at
        AND people.role = 'community' THEN pull_request_tracking.hours_to_first_response END
      COMMENT = 'Hours to first response on the first pull request of a community person. NULL unless measurable and answered.',
    pull_request_tracking.first_time_unanswered_flag AS CASE WHEN pull_request_tracking.created_at = people.first_pull_request_at
        AND people.role = 'community' AND pull_request_tracking.is_response_measurable
        AND pull_request_tracking.first_response_at IS NULL AND NOT pull_request_tracking.is_withdrawn THEN 1 ELSE 0 END
      COMMENT = '1 for a measurable first pull request of a community person without a maintainer response yet; withdrawn pull requests do not count.',
    pull_request_tracking.first_time_withdrawn_flag AS CASE WHEN pull_request_tracking.created_at = people.first_pull_request_at
        AND people.role = 'community' AND pull_request_tracking.is_response_measurable
        AND pull_request_tracking.is_withdrawn THEN 1 ELSE 0 END
      COMMENT = '1 for a measurable first pull request of a community person that its author closed before any maintainer response.',
    pull_request_tracking.withdrawn_flag AS CASE WHEN pull_request_tracking.is_withdrawn THEN 1 ELSE 0 END,
    pull_request_tracking.merged_flag AS CASE WHEN pull_request_tracking.is_merged THEN 1 ELSE 0 END,
    pull_request_tracking.non_bot_merged_flag AS CASE WHEN pull_request_tracking.is_merged AND people.role IN ('community', 'maintainer') THEN 1 ELSE 0 END,
    pull_request_tracking.community_merged_flag AS CASE WHEN pull_request_tracking.is_merged AND people.role = 'community' THEN 1 ELSE 0 END,
    pull_request_tracking.open_non_bot_flag AS CASE WHEN pull_request_tracking.is_open AND people.role IN ('community', 'maintainer') THEN 1 ELSE 0 END,
    pull_request_tracking.opened_last_30_days_flag AS CASE WHEN people.role IN ('community', 'maintainer')
        AND pull_request_tracking.created_at >= DATEADD('day', -30, CURRENT_TIMESTAMP()) THEN 1 ELSE 0 END,
    pull_request_tracking.closed_last_30_days_flag AS CASE WHEN people.role IN ('community', 'maintainer')
        AND pull_request_tracking.closed_at >= DATEADD('day', -30, CURRENT_TIMESTAMP()) THEN 1 ELSE 0 END,
    conversations.comment_flag AS CASE WHEN conversations.activity_type = 'comment' THEN 1 ELSE 0 END,
    conversations.review_flag AS CASE WHEN conversations.activity_type = 'review' THEN 1 ELSE 0 END
  )
  DIMENSIONS (
    people.login AS people.login WITH SYNONYMS ('username', 'GitHub handle') COMMENT = 'GitHub login.',
    people.user_type AS people.user_type COMMENT = 'User or Bot.',
    people.role AS people.role WITH SYNONYMS ('contributor type', 'maintainer or community')
      COMMENT = 'maintainer, community or bot. unknown and not_applicable are placeholder rows.',
    people.first_pull_request_at AS people.first_pull_request_at
      WITH SYNONYMS ('first contribution date', 'joined')
      COMMENT = 'Creation time of the first pull request of the person in the data; dates a new contributor.',
    people.first_pull_request_month AS DATE_TRUNC('month', people.first_pull_request_at)
      COMMENT = 'Month of the first pull request; the month a community person became a new contributor.',
    first_responders.responder_login AS first_responders.login COMMENT = 'Login of the first maintainer who responded.',
    first_responders.responder_role AS first_responders.role,
    issues.issue_title AS issues.title,
    issues.issue_state AS issues.state COMMENT = 'open or closed.',
    issues.state_reason AS issues.state_reason,
    issues.issue_type AS issues.type_name COMMENT = 'GitHub issue type.',
    issues.issue_labels AS issues.labels,
    issues.issue_assignees AS issues.assignees,
    issues.issue_is_locked AS issues.is_locked,
    issues.issue_github_id AS issues.github_id,
    pull_requests.pr_title AS pull_requests.title,
    pull_requests.pr_state AS pull_requests.state COMMENT = 'open or closed.',
    pull_requests.pr_labels AS pull_requests.labels,
    pull_requests.pr_assignees AS pull_requests.assignees,
    pull_requests.pr_is_locked AS pull_requests.is_locked,
    pull_requests.pr_github_id AS pull_requests.github_id,
    issue_tracking.issue_number AS issue_tracking.issue_number WITH SYNONYMS ('issue #'),
    issue_tracking.issue_author_association AS issue_tracking.author_association COMMENT = 'GitHub role of the author at load time.',
    issue_tracking.issue_created_at AS issue_tracking.created_at,
    issue_tracking.issue_created_month AS DATE_TRUNC('month', issue_tracking.created_at),
    issue_tracking.issue_first_response_at AS issue_tracking.first_response_at,
    issue_tracking.issue_closed_at AS issue_tracking.closed_at,
    issue_tracking.issue_updated_at AS issue_tracking.updated_at,
    issue_tracking.issue_is_open AS issue_tracking.is_open,
    issue_tracking.issue_is_response_measurable AS issue_tracking.is_response_measurable
      COMMENT = 'Created on or after 2025-07-01; only these issues count for first response.',
    pull_request_tracking.pr_number AS pull_request_tracking.pr_number WITH SYNONYMS ('PR #', 'pull request number'),
    pull_request_tracking.pr_author_association AS pull_request_tracking.author_association COMMENT = 'GitHub role of the author at load time.',
    pull_request_tracking.pr_created_at AS pull_request_tracking.created_at WITH SYNONYMS ('opened at'),
    pull_request_tracking.pr_created_month AS DATE_TRUNC('month', pull_request_tracking.created_at),
    pull_request_tracking.pr_first_response_at AS pull_request_tracking.first_response_at,
    pull_request_tracking.author_last_activity_at AS pull_request_tracking.author_last_activity_at,
    pull_request_tracking.last_maintainer_activity_at AS pull_request_tracking.last_maintainer_activity_at,
    pull_request_tracking.merged_at AS pull_request_tracking.merged_at,
    pull_request_tracking.merged_month AS DATE_TRUNC('month', pull_request_tracking.merged_at),
    pull_request_tracking.pr_closed_at AS pull_request_tracking.closed_at,
    pull_request_tracking.pr_updated_at AS pull_request_tracking.updated_at,
    pull_request_tracking.pr_is_open AS pull_request_tracking.is_open,
    pull_request_tracking.is_draft AS pull_request_tracking.is_draft COMMENT = 'Draft now.',
    pull_request_tracking.is_merged AS pull_request_tracking.is_merged,
    pull_request_tracking.is_withdrawn AS pull_request_tracking.is_withdrawn
      WITH SYNONYMS ('withdrawn', 'closed by author', 'abandoned by author')
      COMMENT = 'Closed without merge by its own author before any maintainer response.',
    pull_request_tracking.pr_is_response_measurable AS pull_request_tracking.is_response_measurable
      COMMENT = 'Created on or after 2025-07-01 and not a draft now; only these pull requests count for first response.',
    pull_request_tracking.is_waiting_for_maintainer AS pull_request_tracking.is_waiting_for_maintainer
      WITH SYNONYMS ('waiting', 'needs maintainer', 'awaiting review')
      COMMENT = 'Open, not a draft, community author, no maintainer comment or review after the author''s latest comment or review (or after creation).',
    pull_request_tracking.waiting_since AS pull_request_tracking.waiting_since
      COMMENT = 'When the current wait started; NULL when not waiting.',
    pull_request_tracking.hours_waiting AS CASE WHEN pull_request_tracking.is_waiting_for_maintainer
        THEN DATEDIFF('second', pull_request_tracking.waiting_since, CURRENT_TIMESTAMP()) / 3600.0 END
      WITH SYNONYMS ('wait time', 'time waiting')
      COMMENT = 'Hours since waiting_since, computed at query time. NULL when the pull request is not waiting.',
    pull_request_tracking.is_first_pull_request AS pull_request_tracking.created_at = people.first_pull_request_at
      WITH SYNONYMS ('first-time contribution', 'first PR')
      COMMENT = 'The first pull request of its author in the data.',
    conversations.activity_type AS conversations.activity_type COMMENT = 'comment or review.',
    conversations.item_number AS conversations.item_number COMMENT = 'Number of the issue or pull request.',
    conversations.activity_author_association AS conversations.author_association,
    conversations.review_state AS conversations.review_state COMMENT = 'COMMENTED, APPROVED, CHANGES_REQUESTED or DISMISSED; NULL for comments.',
    conversations.occurred_at AS conversations.occurred_at,
    conversations.occurred_month AS DATE_TRUNC('month', conversations.occurred_at),
    conversations.is_by_item_author AS conversations.is_by_item_author
  )
  METRICS (
    people.person_count AS COUNT(people.person_sk),
    people.new_contributors AS SUM(people.new_contributor_flag)
      WITH SYNONYMS ('new contributors', 'first-time contributors', 'newcomers')
      COMMENT = 'Community persons dated by their first pull request; split by first_pull_request_month. Reliable per month from 2025-10 on.',
    people.new_contributors_month_to_date AS SUM(people.new_contributor_month_to_date_flag)
      WITH SYNONYMS ('new contributors this month')
      COMMENT = 'New contributors this calendar month, month to date, UTC. The default reading of this month.',
    issue_tracking.issue_count AS COUNT(issue_tracking.issue_sk),
    issue_tracking.open_issue_count AS SUM(issue_tracking.open_issue_flag),
    issue_tracking.issue_median_hours_to_first_response AS MEDIAN(issue_tracking.issue_hours_to_first_response)
      COMMENT = 'Median hours to the first maintainer response on measurable issues. The default.',
    issue_tracking.issue_avg_hours_to_first_response AS AVG(issue_tracking.issue_hours_to_first_response),
    pull_request_tracking.pr_count AS COUNT(pull_request_tracking.pull_request_sk),
    pull_request_tracking.pr_median_hours_to_first_response AS MEDIAN(pull_request_tracking.pr_hours_to_first_response)
      COMMENT = 'Median hours to the first maintainer response on measurable pull requests. The default.',
    pull_request_tracking.pr_avg_hours_to_first_response AS AVG(pull_request_tracking.pr_hours_to_first_response),
    pull_request_tracking.median_first_time_wait_hours AS MEDIAN(pull_request_tracking.first_time_wait_hours)
      WITH SYNONYMS ('first-time contributor wait', 'first response time for new contributors')
      COMMENT = 'Median hours first-time contributors wait for a first response on their first pull request. The default reading.',
    pull_request_tracking.avg_first_time_wait_hours AS AVG(pull_request_tracking.first_time_wait_hours)
      COMMENT = 'Average instead of median; not the default.',
    pull_request_tracking.first_time_prs_answered AS COUNT(pull_request_tracking.first_time_wait_hours),
    pull_request_tracking.first_time_prs_unanswered AS SUM(pull_request_tracking.first_time_unanswered_flag)
      COMMENT = 'Measurable first pull requests of community persons that still have no maintainer response, without withdrawn ones.',
    pull_request_tracking.first_time_prs_withdrawn AS SUM(pull_request_tracking.first_time_withdrawn_flag)
      COMMENT = 'Measurable first pull requests of community persons that their authors closed before any maintainer response.',
    pull_request_tracking.withdrawn_prs AS SUM(pull_request_tracking.withdrawn_flag),
    pull_request_tracking.waiting_pr_count AS SUM(pull_request_tracking.waiting_flag)
      WITH SYNONYMS ('PRs waiting for a maintainer')
      COMMENT = 'Community pull requests waiting for a maintainer now.',
    pull_request_tracking.median_hours_waiting AS MEDIAN(pull_request_tracking.waiting_hours),
    pull_request_tracking.max_hours_waiting AS MAX(pull_request_tracking.waiting_hours),
    pull_request_tracking.merged_prs AS SUM(pull_request_tracking.merged_flag),
    pull_request_tracking.non_bot_merged_prs AS SUM(pull_request_tracking.non_bot_merged_flag),
    pull_request_tracking.community_merged_prs AS SUM(pull_request_tracking.community_merged_flag),
    pull_request_tracking.open_pr_count AS SUM(pull_request_tracking.open_non_bot_flag)
      WITH SYNONYMS ('open PR backlog', 'backlog size')
      COMMENT = 'Open non-bot pull requests now, drafts included.',
    pull_request_tracking.prs_opened_last_30_days AS SUM(pull_request_tracking.opened_last_30_days_flag),
    pull_request_tracking.prs_closed_last_30_days AS SUM(pull_request_tracking.closed_last_30_days_flag),
    conversations.activity_count AS COUNT(conversations.activity_sk),
    conversations.comments AS SUM(conversations.comment_flag),
    conversations.reviews AS SUM(conversations.review_flag),
    community_merged_share AS pull_request_tracking.community_merged_prs / NULLIF(pull_request_tracking.non_bot_merged_prs, 0)
      WITH SYNONYMS ('community share of merged PRs', 'share of merged work from the community')
      COMMENT = 'Merged pull requests by community authors / merged pull requests by non-bot authors. Bots are left out of both.',
    backlog_net_change_30_days AS pull_request_tracking.prs_opened_last_30_days - pull_request_tracking.prs_closed_last_30_days
      WITH SYNONYMS ('backlog growth', 'is the backlog growing')
      COMMENT = 'Non-bot pull requests opened minus closed in the last 30 days; above 0 means the open backlog is growing.'
  )
  COMMENT = 'How the dlt-hub/dlt maintainers respond to community contributors: first response, waiting pull requests, new contributors, merged share and the open backlog. Data: issues and comments updated since 2025-07-01, all reviews of the loaded pull requests.'
  AI_SQL_GENERATION 'Times are UTC. "This month" means the current calendar month to date.
Roles (people.role): maintainer = author_association OWNER, MEMBER or COLLABORATOR on any row, or reviewed at least 10 distinct pull requests of other authors in the data, or merged or closed a pull request of another author; bot = user_type Bot; community = every other person. author_association is the role at load time, not at the time of the event. Rows with role unknown or not_applicable are placeholders: leave them out of counts of people. first_responders.responder_login NOT_APPLICABLE means no maintainer responded yet.
First response = the earliest comment or review by a maintainer who is not the author. Use only measurable items (pr_is_response_measurable, issue_is_response_measurable): created on or after 2025-07-01 and, for pull requests, not a draft now; the hours columns are already NULL otherwise. Report the median by default and say how many items have no response yet. A pull request opened as a draft looks like it waited longer, because the time it became ready for review is not loaded.
First-time contributors = community persons on their first pull request in the data (is_first_pull_request); use median_first_time_wait_hours and first_time_prs_unanswered, and name first_time_prs_withdrawn separately.
Withdrawn pull request (is_withdrawn) = closed without merge by its own author before any maintainer response: it is not unanswered.
A merge or a close by a maintainer without a comment or review is not counted as a first response: for merged or closed pull requests without a response, say that the first response may be missing rather than absent.
New contributors = community persons dated by first_pull_request_at. History starts 2025-07-01: new contributors per month are reliable only from 2025-10 on; say so when a month before 2025-10 is asked for, because earlier months overcount.
Waiting for a maintainer = is_waiting_for_maintainer; compute hours from waiting_since at query time (hours_waiting). Commits are not loaded: an author who pushes fixes without commenting looks like they are not waiting.
Community share of merged pull requests = community_merged_share: bots are left out of the numerator and the denominator. Split by merged_month when a period is asked for.
Open pull request backlog: open_pr_count is the current size (non-bot, drafts included); "growing" = backlog_net_change_30_days above 0. Draft status in the past is not loaded.
Issues created before 2025-07-01 can miss their earlier comments: do not use them for first response.';

GRANT SELECT ON SEMANTIC VIEW AGENTS_COURSE.COMMUNITY_RESPONSE.COMMUNITY_RESPONSE_SV TO ROLE READER;
GRANT REFERENCES ON SEMANTIC VIEW AGENTS_COURSE.COMMUNITY_RESPONSE.COMMUNITY_RESPONSE_SV TO ROLE READER;
