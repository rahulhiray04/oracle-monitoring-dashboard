WITH temp_totals AS (
	SELECT
		h.tablespace_name,
		SUM(h.bytes_used) AS used_bytes,
		SUM(h.bytes_free) AS free_bytes
	FROM v$temp_space_header h
	GROUP BY h.tablespace_name
)
SELECT
	t.tablespace_name AS temporary_tablespace,
	ROUND(NVL(x.used_bytes, 0) / 1048576, 2) AS used_mb,
	ROUND(NVL(x.free_bytes, 0) / 1048576, 2) AS free_mb,
	ROUND((NVL(x.used_bytes, 0) + NVL(x.free_bytes, 0)) / 1048576, 2) AS total_mb,
	CASE
		WHEN NVL(x.used_bytes, 0) + NVL(x.free_bytes, 0) = 0 THEN 0
		ELSE ROUND(100 * x.used_bytes / (x.used_bytes + x.free_bytes), 2)
	END AS used_percent
FROM dba_tablespaces t
LEFT JOIN temp_totals x
  ON x.tablespace_name = t.tablespace_name
WHERE t.contents = 'TEMPORARY'
ORDER BY t.tablespace_name
