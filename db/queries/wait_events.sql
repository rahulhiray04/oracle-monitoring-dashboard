SELECT
    event,
    wait_class,
    SUM(total_waits) AS total_waits,
    ROUND(SUM(time_waited_micro) / 1000000, 2) AS total_wait_seconds,
    CASE WHEN SUM(total_waits) = 0 THEN 0
         ELSE ROUND(SUM(time_waited_micro) / 1000 / SUM(total_waits), 2)
    END AS average_wait_ms
FROM gv$system_event
WHERE wait_class <> 'Idle'
  AND event NOT IN ('Null event', 'SQL*Net message from client')
GROUP BY event, wait_class
ORDER BY SUM(time_waited_micro) DESC