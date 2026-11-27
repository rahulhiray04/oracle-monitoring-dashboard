WITH resource_totals AS (
    SELECT
        resource_name,
        SUM(current_utilization) AS current_utilization,
        SUM(CASE WHEN REGEXP_LIKE(limit_value, '^[0-9]+$') THEN TO_NUMBER(limit_value) END) AS numeric_limit
    FROM gv$resource_limit
    WHERE resource_name IN ('sessions', 'processes')
    GROUP BY resource_name
)
SELECT
    (SELECT COUNT(*) FROM gv$session WHERE type = 'USER' AND username IS NOT NULL AND status = 'ACTIVE' AND NVL(program, '-') <> 'OracleMonitoringDashboard') AS active_sessions,
    (SELECT COUNT(*) FROM gv$session WHERE type = 'USER' AND username IS NOT NULL AND status = 'INACTIVE' AND NVL(program, '-') <> 'OracleMonitoringDashboard') AS inactive_sessions,
    (SELECT COUNT(*) FROM gv$session WHERE type = 'USER' AND username IS NOT NULL AND blocking_session_status = 'VALID' AND NVL(program, '-') <> 'OracleMonitoringDashboard') AS blocked_sessions,
    (SELECT COUNT(*) FROM dba_objects WHERE status = 'INVALID') AS invalid_objects,
    (SELECT COUNT(*) FROM dba_scheduler_job_run_details
      WHERE status = 'FAILED'
        AND log_date >= SYSTIMESTAMP - NUMTODSINTERVAL(:scheduler_failure_hours, 'HOUR')) AS failed_scheduler_jobs,
    (SELECT current_utilization FROM resource_totals WHERE resource_name = 'sessions') AS current_sessions,
    (SELECT numeric_limit FROM resource_totals WHERE resource_name = 'sessions') AS sessions_limit,
    (SELECT ROUND(100 * current_utilization / NULLIF(numeric_limit, 0), 2)
       FROM resource_totals WHERE resource_name = 'sessions') AS sessions_utilization_percent,
    (SELECT current_utilization FROM resource_totals WHERE resource_name = 'processes') AS current_processes,
    (SELECT numeric_limit FROM resource_totals WHERE resource_name = 'processes') AS processes_limit,
    (SELECT ROUND(100 * current_utilization / NULLIF(numeric_limit, 0), 2)
         FROM resource_totals WHERE resource_name = 'processes') AS processes_utilization_percent,
     (SELECT ROUND(AVG(value), 2)
         FROM gv$sysmetric
        WHERE metric_name = 'Host CPU Utilization (%)'
          AND end_time > SYSDATE - 1 / 1440) AS oracle_host_cpu_percent
FROM dual