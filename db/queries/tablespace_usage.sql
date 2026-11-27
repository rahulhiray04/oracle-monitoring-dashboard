WITH file_totals AS (
		SELECT tablespace_name, SUM(bytes) AS allocated_bytes
		FROM dba_data_files
		GROUP BY tablespace_name
)
SELECT
		m.tablespace_name,
		ROUND(m.used_space * t.block_size / 1048576, 2) AS used_mb,
		ROUND(NVL(f.allocated_bytes, 0) / 1048576, 2) AS allocated_mb,
		ROUND(m.tablespace_size * t.block_size / 1048576, 2) AS maximum_mb,
		ROUND(m.used_percent, 2) AS used_percent,
		t.status AS tablespace_status,
		t.contents,
		t.bigfile,
		'Oracle DBA_TABLESPACE_USAGE_METRICS capacity (accounts for autoextend where available)' AS calculation_basis
FROM dba_tablespace_usage_metrics m
JOIN dba_tablespaces t
	ON t.tablespace_name = m.tablespace_name
LEFT JOIN file_totals f
	ON f.tablespace_name = m.tablespace_name
WHERE t.contents = 'PERMANENT'
ORDER BY m.used_percent DESC
