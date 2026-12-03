SELECT
    s.inst_id AS instance_id,
    s.sid,
    s.serial# AS serial_number,
    s.username,
    s.type AS session_type,
    s.status,
    s.machine,
    s.program,
    s.module,
    s.sql_id,
    s.event,
    s.wait_class,
    s.seconds_in_wait,
    s.last_call_et AS elapsed_seconds,
    s.logon_time,
    CASE WHEN s.taddr IS NULL THEN 'NO' ELSE 'YES' END AS transaction_active,
    t.used_ublk AS undo_blocks,
    t.used_urec AS undo_records,
    NVL((SELECT COUNT(*) FROM gv$session blocked
          WHERE blocked.final_blocking_instance = s.inst_id
            AND blocked.final_blocking_session = s.sid), 0) AS blocking_sessions
FROM gv$session s
LEFT JOIN gv$transaction t
  ON t.inst_id = s.inst_id
 AND t.addr = s.taddr
WHERE s.sid = :sid
  AND (:serial_number IS NULL OR s.serial# = :serial_number)
  AND (:instance_id IS NULL OR s.inst_id = :instance_id)
  AND s.username IS NOT NULL
  AND s.type = 'USER'
ORDER BY s.inst_id