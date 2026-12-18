SELECT CURRENT_ROLE()
;;
SELECT 'Q1 view' AS src, ROUND(median_first_time_wait_hours, 4) AS median_h, ROUND(avg_first_time_wait_hours, 4) AS avg_h, first_time_prs_answered AS answered, first_time_prs_unanswered AS unanswered
FROM SEMANTIC_VIEW(AGENTS_COURSE.COMMUNITY_RESPONSE.COMMUNITY_RESPONSE_SV
  METRICS pull_request_tracking.median_first_time_wait_hours, pull_request_tracking.avg_first_time_wait_hours,
          pull_request_tracking.first_time_prs_answered, pull_request_tracking.first_time_prs_unanswered)
UNION ALL
SELECT 'Q1 sql', ROUND(MEDIAN(f.hours_to_first_response), 4), ROUND(AVG(f.hours_to_first_response), 4), COUNT(f.hours_to_first_response),
       COUNT_IF(f.is_response_measurable AND f.first_response_at IS NULL)
FROM AGENTS_COURSE.COMMUNITY_RESPONSE.FACT_PULL_REQUEST f
JOIN AGENTS_COURSE.COMMUNITY_RESPONSE.DIM_PERSON p ON p.person_sk = f.author_person_sk
WHERE p.role = 'community' AND f.created_at = p.first_pull_request_at
;;
SELECT 'Q2 view list' AS src, COUNT(*) AS prs, SUM(pr_number) AS sum_pr_numbers, MIN(waiting_since) AS oldest_waiting_since, COUNT(DISTINCT login) AS authors, ROUND(MAX(hours_waiting), 1) AS max_hours
FROM SEMANTIC_VIEW(AGENTS_COURSE.COMMUNITY_RESPONSE.COMMUNITY_RESPONSE_SV
  DIMENSIONS pull_request_tracking.pr_number, pull_requests.pr_title, people.login, pull_request_tracking.waiting_since, pull_request_tracking.hours_waiting
  
  WHERE pull_request_tracking.is_waiting_for_maintainer)
UNION ALL
SELECT 'Q2 sql', COUNT(*), SUM(f.pr_number), MIN(f.waiting_since), COUNT(DISTINCT p.login),
       ROUND(MAX(DATEDIFF('second', f.waiting_since, CURRENT_TIMESTAMP()) / 3600.0), 1)
FROM AGENTS_COURSE.COMMUNITY_RESPONSE.FACT_PULL_REQUEST f
JOIN AGENTS_COURSE.COMMUNITY_RESPONSE.DIM_PERSON p ON p.person_sk = f.author_person_sk
WHERE f.is_waiting_for_maintainer
;;
SELECT 'Q2 view metrics' AS src, waiting_pr_count, ROUND(median_hours_waiting, 1) AS median_hours_waiting
FROM SEMANTIC_VIEW(AGENTS_COURSE.COMMUNITY_RESPONSE.COMMUNITY_RESPONSE_SV
  METRICS pull_request_tracking.waiting_pr_count, pull_request_tracking.median_hours_waiting)
UNION ALL
SELECT 'Q2 sql', COUNT(*), ROUND(MEDIAN(DATEDIFF('second', waiting_since, CURRENT_TIMESTAMP()) / 3600.0), 1)
FROM AGENTS_COURSE.COMMUNITY_RESPONSE.FACT_PULL_REQUEST WHERE is_waiting_for_maintainer
;;
SELECT 'Q3 view' AS src, new_contributors_month_to_date
FROM SEMANTIC_VIEW(AGENTS_COURSE.COMMUNITY_RESPONSE.COMMUNITY_RESPONSE_SV METRICS people.new_contributors_month_to_date)
UNION ALL
SELECT 'Q3 sql', COUNT(*) FROM AGENTS_COURSE.COMMUNITY_RESPONSE.DIM_PERSON
WHERE role = 'community' AND first_pull_request_at >= DATE_TRUNC('month', CURRENT_TIMESTAMP())
;;
SELECT 'Q3 series view' AS src, COUNT(*) AS months, SUM(new_contributors) AS total, LISTAGG(new_contributors, ',') WITHIN GROUP (ORDER BY first_pull_request_month) AS series
FROM SEMANTIC_VIEW(AGENTS_COURSE.COMMUNITY_RESPONSE.COMMUNITY_RESPONSE_SV
  DIMENSIONS people.first_pull_request_month METRICS people.new_contributors
  WHERE people.first_pull_request_month >= '2025-07-01')
UNION ALL
SELECT 'Q3 series sql', COUNT(*), SUM(n), LISTAGG(n, ',') WITHIN GROUP (ORDER BY m) FROM (
  SELECT DATE_TRUNC('month', first_pull_request_at) AS m, COUNT(*) AS n FROM AGENTS_COURSE.COMMUNITY_RESPONSE.DIM_PERSON
  WHERE role = 'community' AND first_pull_request_at >= '2025-07-01' GROUP BY 1)
;;
SELECT 'Q4 view' AS src, ROUND(community_merged_share, 4) AS share, community_merged_prs, non_bot_merged_prs, merged_prs
FROM SEMANTIC_VIEW(AGENTS_COURSE.COMMUNITY_RESPONSE.COMMUNITY_RESPONSE_SV
  METRICS community_merged_share, pull_request_tracking.community_merged_prs, pull_request_tracking.non_bot_merged_prs, pull_request_tracking.merged_prs)
UNION ALL
SELECT 'Q4 sql', ROUND(COUNT_IF(p.role = 'community') / NULLIF(COUNT_IF(p.role IN ('community', 'maintainer')), 0), 4),
       COUNT_IF(p.role = 'community'), COUNT_IF(p.role IN ('community', 'maintainer')), COUNT(*)
FROM AGENTS_COURSE.COMMUNITY_RESPONSE.FACT_PULL_REQUEST f
JOIN AGENTS_COURSE.COMMUNITY_RESPONSE.DIM_PERSON p ON p.person_sk = f.author_person_sk
WHERE f.is_merged
;;
SELECT 'Q5 view' AS src, backlog_net_change_30_days AS net_change, prs_opened_last_30_days AS opened, prs_closed_last_30_days AS closed, open_pr_count AS open_now
FROM SEMANTIC_VIEW(AGENTS_COURSE.COMMUNITY_RESPONSE.COMMUNITY_RESPONSE_SV
  METRICS backlog_net_change_30_days, pull_request_tracking.prs_opened_last_30_days, pull_request_tracking.prs_closed_last_30_days, pull_request_tracking.open_pr_count)
UNION ALL
SELECT 'Q5 sql',
  COUNT_IF(f.created_at >= DATEADD('day', -30, CURRENT_TIMESTAMP())) - COUNT_IF(f.closed_at >= DATEADD('day', -30, CURRENT_TIMESTAMP())),
  COUNT_IF(f.created_at >= DATEADD('day', -30, CURRENT_TIMESTAMP())), COUNT_IF(f.closed_at >= DATEADD('day', -30, CURRENT_TIMESTAMP())), COUNT_IF(f.is_open)
FROM AGENTS_COURSE.COMMUNITY_RESPONSE.FACT_PULL_REQUEST f
JOIN AGENTS_COURSE.COMMUNITY_RESPONSE.DIM_PERSON p ON p.person_sk = f.author_person_sk
WHERE p.role IN ('community', 'maintainer')
