SELECT *
FROM (
    SELECT
        sql_id,
        executions,
        ROUND(elapsed_time / 1000000, 2) AS elapsed_seconds,
        ROUND(cpu_time / 1000000, 2) AS cpu_seconds,
        buffer_gets,
        disk_reads,
        rows_processed,
        SUBSTR(REGEXP_REPLACE(sql_text, q'~'[^']*'~', '''?'''), 1, 500) AS sql_preview
    FROM gv$sqlstats
    WHERE sql_id IS NOT NULL
    ORDER BY elapsed_time DESC
)
WHERE ROWNUM <= :top_n