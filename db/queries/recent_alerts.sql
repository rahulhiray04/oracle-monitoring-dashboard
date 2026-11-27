SELECT *
FROM (
    SELECT
        originating_timestamp,
        message_type,
        message_level,
        component_id,
        SUBSTR(message_text, 1, 500) AS message_preview
    FROM v$diag_alert_ext
    WHERE originating_timestamp >= SYSTIMESTAMP - NUMTODSINTERVAL(:hours, 'HOUR')
      AND message_level <= 8
      AND message_type IN (2, 3, 4)
    ORDER BY originating_timestamp DESC
)
WHERE ROWNUM <= :limit