SELECT
    inst_id AS instance_id,
    sql_id,
    plan_hash_value,
    executions,
    ROUND(elapsed_time / 1000000, 3) AS elapsed_seconds,
    ROUND(cpu_time / 1000000, 3) AS cpu_seconds,
    buffer_gets,
    disk_reads,
    rows_processed,
    SUBSTR(REGEXP_REPLACE(sql_text, q'~'[^']*'~', '''?'''), 1, 500) AS sql_preview
FROM gv$sqlstats
WHERE sql_id = :sql_id
  AND (:instance_id IS NULL OR inst_id = :instance_id)
ORDER BY inst_id