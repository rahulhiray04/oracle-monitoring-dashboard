SELECT
		s.inst_id AS instance_id,
		s.sid,
		s.serial# AS serial_number,
		s.username,
		s.sql_id,
		s.last_call_et AS elapsed_seconds,
		s.event,
		s.wait_class,
		s.machine,
		s.program,
		SUBSTR(REGEXP_REPLACE(q.sql_text, q'~'[^']*'~', '''?'''), 1, 500) AS sql_preview
FROM gv$session s
LEFT JOIN gv$sql q
	ON q.inst_id = s.inst_id
 AND q.sql_id = s.sql_id
 AND q.child_number = s.sql_child_number
WHERE s.type = 'USER'
	AND s.username IS NOT NULL
	AND s.status = 'ACTIVE'
	AND s.last_call_et >= :threshold_seconds
	AND NVL(s.program, '-') <> 'OracleMonitoringDashboard'
ORDER BY s.last_call_et DESC
