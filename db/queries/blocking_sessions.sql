SELECT
		s.inst_id AS blocked_instance,
		s.sid AS blocked_sid,
		s.serial# AS blocked_serial_number,
		s.username AS blocked_username,
		COALESCE(s.final_blocking_instance, s.blocking_instance) AS blocking_instance,
		COALESCE(s.final_blocking_session, s.blocking_session) AS blocking_sid,
		s.event AS wait_event,
		s.seconds_in_wait,
		s.sql_id
FROM gv$session s
WHERE s.type = 'USER'
	AND s.username IS NOT NULL
	AND NVL(s.program, '-') <> 'OracleMonitoringDashboard'
	AND s.blocking_session_status = 'VALID'
ORDER BY s.seconds_in_wait DESC
