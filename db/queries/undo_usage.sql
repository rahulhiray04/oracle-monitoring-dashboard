WITH undo_used AS (
    SELECT tablespace_name, SUM(bytes) AS used_bytes
    FROM dba_undo_extents
    WHERE status IN ('ACTIVE', 'UNEXPIRED')
    GROUP BY tablespace_name
), undo_allocated AS (
    SELECT tablespace_name, SUM(bytes) AS allocated_bytes
    FROM dba_data_files
    GROUP BY tablespace_name
)
SELECT
    t.tablespace_name AS undo_tablespace,
    ROUND(NVL(u.used_bytes, 0) / 1048576, 2) AS used_mb,
    ROUND(NVL(a.allocated_bytes, 0) / 1048576, 2) AS allocated_mb,
    CASE WHEN NVL(a.allocated_bytes, 0) = 0 THEN 0
         ELSE ROUND(100 * NVL(u.used_bytes, 0) / a.allocated_bytes, 2)
    END AS used_percent,
    'ACTIVE and UNEXPIRED undo extents / allocated data-file bytes' AS calculation_basis
FROM dba_tablespaces t
LEFT JOIN undo_used u ON u.tablespace_name = t.tablespace_name
LEFT JOIN undo_allocated a ON a.tablespace_name = t.tablespace_name
WHERE t.contents = 'UNDO'
ORDER BY used_percent DESC