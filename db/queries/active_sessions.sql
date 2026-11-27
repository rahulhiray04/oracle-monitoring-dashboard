SELECT
		s.inst_id AS instance_id,
		s.sid,
		s.serial# AS serial_number,
		s.username,
		s.status,
		s.machine,
		s.program,
		s.module,
		s.sql_id,
		s.event,
		s.wait_class,
		s.logon_time,
		s.last_call_et AS last_call_elapsed_seconds
FROM gv$session s
WHERE s.type = 'USER'
	AND s.username IS NOT NULL
	AND s.status = 'ACTIVE'
	AND NVL(s.program, '-') <> 'OracleMonitoringDashboard'
ORDER BY s.last_call_et DESC
