SELECT
    log_date,
    owner,
    job_name,
    status,
    error# AS error_number,
    run_duration
FROM dba_scheduler_job_run_details
WHERE status = 'FAILED'
  AND log_date >= SYSTIMESTAMP - NUMTODSINTERVAL(:hours, 'HOUR')
ORDER BY log_date DESC