SELECT
		owner,
		object_type,
		COUNT(*) AS invalid_object_count
FROM dba_objects
WHERE status = 'INVALID'
	AND owner NOT IN (
			'SYS', 'SYSTEM', 'OUTLN', 'DBSNMP', 'APPQOSSYS', 'AUDSYS', 'CTXSYS',
			'DVSYS', 'GSMADMIN_INTERNAL', 'MDSYS', 'OJVMSYS', 'OLAPSYS', 'ORDDATA',
			'ORDSYS', 'WMSYS', 'XDB', 'LBACSYS', 'SYSBACKUP', 'SYSDG', 'SYSKM', 'SYSRAC'
	)
GROUP BY owner, object_type
ORDER BY invalid_object_count DESC, owner, object_type
