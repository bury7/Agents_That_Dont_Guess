WITH months AS (
  SELECT DATEADD(month, SEQ4(), TO_DATE('2025-07-01')) AS month FROM TABLE(GENERATOR(ROWCOUNT => 18))
), firsts AS (
  SELECT DATE_TRUNC('month', first_pull_request_at)::DATE AS month, role, source_id FROM community_response.dim_person WHERE first_pull_request_at IS NOT NULL
), src AS (
  -- independent: first PR per author straight from github_raw, role looked up per person
  SELECT DATE_TRUNC('month', MIN(i.created_at))::DATE AS month, i.user__id
  FROM github_raw.issues i WHERE i.pull_request__url IS NOT NULL GROUP BY i.user__id
)
SELECT m.month,
  (SELECT COUNT(*) FROM firsts f WHERE f.month = m.month AND f.role = 'community') AS new_community,
  (SELECT COUNT(DISTINCT source_id) FROM firsts f WHERE f.month = m.month AND f.role = 'community') AS distinct_community,
  (SELECT COUNT(*) FROM firsts f WHERE f.month = m.month AND f.role = 'maintainer') AS maintainers_first_pr,
  (SELECT COUNT(*) FROM firsts f WHERE f.month = m.month AND f.role = 'bot') AS bots_first_pr,
  (SELECT COUNT(*) FROM src s JOIN community_response.dim_person p ON p.source_id = s.user__id WHERE s.month = m.month AND p.role = 'community') AS from_source
FROM months m ORDER BY 1;
SELECT COUNT(*) AS persons, COUNT(DISTINCT source_id) AS distinct_source_ids FROM community_response.dim_person WHERE person_sk NOT IN ('-1', '-2');
SELECT COUNT(*) AS waiting_in_cdm FROM community_response.fact_pull_request WHERE is_waiting_for_maintainer;
WITH rows_ AS (
  SELECT user__id AS uid, user__type AS t, author_association AS a FROM github_raw.issues
  UNION ALL SELECT user__id, user__type, author_association FROM github_raw.issue_comments
  UNION ALL SELECT user__id, user__type, author_association FROM github_raw.pull_request_reviews
), rv AS (
  SELECT r.user__id AS uid, COUNT(DISTINCT r._pull_requests_number) AS n
  FROM github_raw.pull_request_reviews r JOIN github_raw.issues i ON i.number = r._pull_requests_number
  WHERE r.user__id <> i.user__id GROUP BY 1
), maint AS (
  SELECT x.uid FROM rows_ x LEFT JOIN rv ON rv.uid = x.uid GROUP BY x.uid
  HAVING MAX(x.t) <> 'Bot' AND (MAX(IFF(x.a IN ('OWNER', 'MEMBER', 'COLLABORATOR'), 1, 0)) = 1 OR MAX(COALESCE(rv.n, 0)) >= 10)
), bots AS (
  SELECT DISTINCT uid FROM rows_ WHERE t = 'Bot'
), act AS (
  SELECT issue_number AS num, user__id AS uid, created_at AS ts FROM github_raw.issue_comments
  UNION ALL SELECT _pull_requests_number, user__id, submitted_at FROM github_raw.pull_request_reviews
), pr AS (
  SELECT i.number, i.created_at, i.user__id,
    (SELECT MAX(a.ts) FROM act a WHERE a.num = i.number AND a.uid = i.user__id) AS author_last,
    (SELECT MAX(a.ts) FROM act a JOIN maint m ON m.uid = a.uid WHERE a.num = i.number AND a.uid <> i.user__id) AS maint_last
  FROM github_raw.issues i
  WHERE i.pull_request__url IS NOT NULL AND i.state = 'open' AND NOT COALESCE(i.draft, FALSE)
    AND i.user__id NOT IN (SELECT uid FROM maint) AND i.user__id NOT IN (SELECT uid FROM bots)
)
SELECT COUNT(*) AS waiting_recount_from_source, COUNT_IF(maint_last IS NULL) AS no_maintainer_activity
FROM pr WHERE maint_last IS NULL OR maint_last <= COALESCE(author_last, created_at)
