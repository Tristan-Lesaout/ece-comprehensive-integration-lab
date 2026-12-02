-- 1. Anomaly rate by device
SELECT device_id, COUNT(*) AS valid_readings,
  SUM(CASE WHEN status IN ('WARN','ERR') THEN 1 ELSE 0 END) AS non_ok_readings,
  ROUND(100.0 * SUM(CASE WHEN status IN ('WARN','ERR') THEN 1 ELSE 0 END) / COUNT(*),2) AS non_ok_pct
FROM telemetry_readings GROUP BY device_id ORDER BY non_ok_pct DESC;

-- 2. Temperature increase > 4C from previous reading of this device
WITH ordered AS (
  SELECT device_id,timestamp_utc,temp_c,
  LAG(temp_c) OVER (PARTITION BY device_id ORDER BY timestamp_utc, reading_id) AS prior_temp
  FROM telemetry_readings
)
SELECT device_id,timestamp_utc,prior_temp,temp_c,ROUND(temp_c-prior_temp,2) AS delta_c
FROM ordered WHERE temp_c-prior_temp > 4.0;

-- 3. Fifteen-minute UTC time buckets by device type
SELECT d.device_type, strftime('%Y-%m-%dT%H:',r.timestamp_utc) ||
  printf('%02d', (CAST(strftime('%M',r.timestamp_utc) AS INTEGER)/15)*15) || ':00Z' AS bucket_utc,
  MIN(r.temp_c) AS min_c, ROUND(AVG(r.temp_c),2) AS avg_c, MAX(r.temp_c) AS max_c
FROM telemetry_readings r JOIN devices d ON d.device_id=r.device_id
GROUP BY d.device_type,bucket_utc ORDER BY bucket_utc,d.device_type;

-- 4. Run history joined with persisted count and cumulative insert count
WITH persisted AS (SELECT COUNT(*) AS total_persisted FROM telemetry_readings),
run_totals AS (
  SELECT run_id, started_at_utc, rows_read, rows_inserted,
    SUM(rows_inserted) OVER (ORDER BY run_id) AS cumulative_inserts
  FROM ingestion_runs
)
SELECT r.run_id,r.started_at_utc,r.rows_read,r.rows_inserted,
  r.cumulative_inserts,p.total_persisted,
  p.total_persisted - (SELECT SUM(rows_inserted) FROM ingestion_runs) AS overall_discrepancy
FROM run_totals r CROSS JOIN persisted p ORDER BY r.run_id;
