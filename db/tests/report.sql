-- Prints the results of a test file.
SELECT CASE WHEN ok THEN 'PASS ' ELSE 'FAIL ' END || name || CASE WHEN ok THEN '' ELSE ' :: ' || coalesce(detail, '') END
  FROM tst.result ORDER BY n;
SELECT 'RESULT ' || count(*) FILTER (WHERE ok) || ' passed, ' || count(*) FILTER (WHERE NOT ok) || ' failed' FROM tst.result;
