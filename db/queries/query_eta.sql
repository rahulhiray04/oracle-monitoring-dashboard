SELECT
    l.inst_id AS instance_id,
    l.sid,
    l.serial# AS serial_number,
    l.opname,
    l.sofar,
    l.totalwork,
    l.units,
    l.elapsed_seconds,
    l.time_remaining,
    l.start_time,
    l.last_update_time,
    l.sql_id,
    CASE WHEN l.totalwork > 0 THEN ROUND(100 * l.sofar / l.totalwork, 2) END AS progress_percent,
    ROUND((SYSDATE - CAST(l.last_update_time AS DATE)) * 86400, 1) AS data_age_seconds
FROM gv$session_longops l
JOIN gv$session s
  ON s.inst_id = l.inst_id
 AND s.sid = l.sid
 AND s.serial# = l.serial#
WHERE l.sid = :sid
  AND l.serial# = :serial_number
  AND l.inst_id = :instance_id
  AND l.totalwork > 0
  AND l.sofar < l.totalwork
  AND l.last_update_time >= SYSDATE - (5 / 1440)
ORDER BY l.last_update_time DESC
FETCH FIRST 10 ROWS ONLY