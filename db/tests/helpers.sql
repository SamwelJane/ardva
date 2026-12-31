-- Shared test helpers: each check records one row in tst.result.
CREATE SCHEMA tst;
GRANT USAGE ON SCHEMA tst TO PUBLIC;
CREATE TABLE tst.result (n serial PRIMARY KEY, name text NOT NULL, ok boolean NOT NULL, detail text);
GRANT ALL ON tst.result, tst.result_n_seq TO PUBLIC;
CREATE TABLE tst.var (k text PRIMARY KEY, v text);
GRANT ALL ON tst.var TO PUBLIC;

CREATE FUNCTION tst.ok(cond boolean, name text, detail text DEFAULT '') RETURNS void
LANGUAGE plpgsql AS $$
BEGIN
  INSERT INTO tst.result (name, ok, detail) VALUES (name, coalesce(cond, false), CASE WHEN cond THEN '' ELSE detail END);
END $$;

CREATE FUNCTION tst.raises(stmt text, pattern text, name text) RETURNS void
LANGUAGE plpgsql AS $$
BEGIN
  BEGIN
    EXECUTE stmt;
  EXCEPTION WHEN OTHERS THEN
    INSERT INTO tst.result (name, ok, detail) VALUES (name, SQLERRM ~* pattern, SQLERRM);
    RETURN;
  END;
  INSERT INTO tst.result (name, ok, detail) VALUES (name, false, 'no error raised');
END $$;

CREATE FUNCTION tst.v(key text) RETURNS text LANGUAGE sql AS $$ SELECT v FROM tst.var WHERE k = key $$;
GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA tst TO PUBLIC;
