SELECT * FROM (
  SELECT 'dim_person' AS tbl, 'person_sk' AS key_, COUNT(*) AS rows_, COUNT(DISTINCT person_sk) AS distinct_, COUNT(*) - COUNT(person_sk) AS nulls FROM community_response.dim_person
  UNION ALL SELECT 'dim_person', 'source_id (no sentinels)', COUNT(*), COUNT(DISTINCT source_id), COUNT(*) - COUNT(source_id) FROM community_response.dim_person WHERE person_sk NOT IN ('-1', '-2')
  UNION ALL SELECT 'dim_issue', 'issue_sk', COUNT(*), COUNT(DISTINCT issue_sk), COUNT(*) - COUNT(issue_sk) FROM community_response.dim_issue
  UNION ALL SELECT 'dim_issue', 'source_id (no sentinels)', COUNT(*), COUNT(DISTINCT source_id), COUNT(*) - COUNT(source_id) FROM community_response.dim_issue WHERE issue_sk NOT IN ('-1', '-2')
  UNION ALL SELECT 'dim_pull_request', 'pull_request_sk', COUNT(*), COUNT(DISTINCT pull_request_sk), COUNT(*) - COUNT(pull_request_sk) FROM community_response.dim_pull_request
  UNION ALL SELECT 'dim_pull_request', 'source_id (no sentinels)', COUNT(*), COUNT(DISTINCT source_id), COUNT(*) - COUNT(source_id) FROM community_response.dim_pull_request WHERE pull_request_sk NOT IN ('-1', '-2')
  UNION ALL SELECT 'fact_issue', 'issue_sk (grain)', COUNT(*), COUNT(DISTINCT issue_sk), COUNT(*) - COUNT(issue_sk) FROM community_response.fact_issue
  UNION ALL SELECT 'fact_issue', 'issue_number', COUNT(*), COUNT(DISTINCT issue_number), COUNT(*) - COUNT(issue_number) FROM community_response.fact_issue
  UNION ALL SELECT 'fact_pull_request', 'pull_request_sk (grain)', COUNT(*), COUNT(DISTINCT pull_request_sk), COUNT(*) - COUNT(pull_request_sk) FROM community_response.fact_pull_request
  UNION ALL SELECT 'fact_pull_request', 'pr_number', COUNT(*), COUNT(DISTINCT pr_number), COUNT(*) - COUNT(pr_number) FROM community_response.fact_pull_request
  UNION ALL SELECT 'fact_conversation_activity', 'activity_sk (grain)', COUNT(*), COUNT(DISTINCT activity_sk), COUNT(*) - COUNT(activity_sk) FROM community_response.fact_conversation_activity
  UNION ALL SELECT 'fact_conversation_activity', 'activity_type + source_id', COUNT(*), COUNT(DISTINCT activity_type || ':' || source_id), COUNT(*) - COUNT(source_id) FROM community_response.fact_conversation_activity
) ORDER BY 1, 2;
SELECT * FROM (
  SELECT 'fact_issue' AS tbl, 'issue_sk -> dim_issue' AS fk, COUNT(*) AS rows_, COUNT_IF(d.issue_sk IS NULL) AS orphans, COUNT_IF(f.issue_sk IS NULL) AS null_fk, COUNT_IF(f.issue_sk = '-1') AS unknown_, COUNT_IF(f.issue_sk = '-2') AS not_applicable
    FROM community_response.fact_issue f LEFT JOIN community_response.dim_issue d ON d.issue_sk = f.issue_sk
  UNION ALL SELECT 'fact_issue', 'author_person_sk -> dim_person', COUNT(*), COUNT_IF(d.person_sk IS NULL), COUNT_IF(f.author_person_sk IS NULL), COUNT_IF(f.author_person_sk = '-1'), COUNT_IF(f.author_person_sk = '-2')
    FROM community_response.fact_issue f LEFT JOIN community_response.dim_person d ON d.person_sk = f.author_person_sk
  UNION ALL SELECT 'fact_issue', 'first_responder_person_sk -> dim_person', COUNT(*), COUNT_IF(d.person_sk IS NULL), COUNT_IF(f.first_responder_person_sk IS NULL), COUNT_IF(f.first_responder_person_sk = '-1'), COUNT_IF(f.first_responder_person_sk = '-2')
    FROM community_response.fact_issue f LEFT JOIN community_response.dim_person d ON d.person_sk = f.first_responder_person_sk
  UNION ALL SELECT 'fact_pull_request', 'pull_request_sk -> dim_pull_request', COUNT(*), COUNT_IF(d.pull_request_sk IS NULL), COUNT_IF(f.pull_request_sk IS NULL), COUNT_IF(f.pull_request_sk = '-1'), COUNT_IF(f.pull_request_sk = '-2')
    FROM community_response.fact_pull_request f LEFT JOIN community_response.dim_pull_request d ON d.pull_request_sk = f.pull_request_sk
  UNION ALL SELECT 'fact_pull_request', 'author_person_sk -> dim_person', COUNT(*), COUNT_IF(d.person_sk IS NULL), COUNT_IF(f.author_person_sk IS NULL), COUNT_IF(f.author_person_sk = '-1'), COUNT_IF(f.author_person_sk = '-2')
    FROM community_response.fact_pull_request f LEFT JOIN community_response.dim_person d ON d.person_sk = f.author_person_sk
  UNION ALL SELECT 'fact_pull_request', 'first_responder_person_sk -> dim_person', COUNT(*), COUNT_IF(d.person_sk IS NULL), COUNT_IF(f.first_responder_person_sk IS NULL), COUNT_IF(f.first_responder_person_sk = '-1'), COUNT_IF(f.first_responder_person_sk = '-2')
    FROM community_response.fact_pull_request f LEFT JOIN community_response.dim_person d ON d.person_sk = f.first_responder_person_sk
  UNION ALL SELECT 'fact_conversation_activity', 'person_sk -> dim_person', COUNT(*), COUNT_IF(d.person_sk IS NULL), COUNT_IF(f.person_sk IS NULL), COUNT_IF(f.person_sk = '-1'), COUNT_IF(f.person_sk = '-2')
    FROM community_response.fact_conversation_activity f LEFT JOIN community_response.dim_person d ON d.person_sk = f.person_sk
  UNION ALL SELECT 'fact_conversation_activity', 'issue_sk -> dim_issue', COUNT(*), COUNT_IF(d.issue_sk IS NULL), COUNT_IF(f.issue_sk IS NULL), COUNT_IF(f.issue_sk = '-1'), COUNT_IF(f.issue_sk = '-2')
    FROM community_response.fact_conversation_activity f LEFT JOIN community_response.dim_issue d ON d.issue_sk = f.issue_sk
  UNION ALL SELECT 'fact_conversation_activity', 'pull_request_sk -> dim_pull_request', COUNT(*), COUNT_IF(d.pull_request_sk IS NULL), COUNT_IF(f.pull_request_sk IS NULL), COUNT_IF(f.pull_request_sk = '-1'), COUNT_IF(f.pull_request_sk = '-2')
    FROM community_response.fact_conversation_activity f LEFT JOIN community_response.dim_pull_request d ON d.pull_request_sk = f.pull_request_sk
) ORDER BY 1, 2;
SELECT COUNT(*) AS activity_rows_without_issue_or_pr FROM community_response.fact_conversation_activity WHERE issue_sk = '-2' AND pull_request_sk = '-2' OR issue_sk = '-1' OR pull_request_sk = '-1'
