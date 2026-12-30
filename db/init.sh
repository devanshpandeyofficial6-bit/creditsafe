#!/bin/bash
set -e
psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" \
 -v app_pw="$APP_DB_PASSWORD" -v wrk_pw="$WORKER_DB_PASSWORD" -v ta="$DEMO_TOKEN_A" -v tb="$DEMO_TOKEN_B" <<'SQL'
CREATE ROLE api LOGIN PASSWORD :'app_pw';
CREATE ROLE worker LOGIN PASSWORD :'wrk_pw';
CREATE TABLE users(id serial PRIMARY KEY, token_hash text UNIQUE NOT NULL);
CREATE TABLE jobs(id uuid PRIMARY KEY DEFAULT gen_random_uuid(), user_id int NOT NULL REFERENCES users,
 idem_key text NOT NULL, prompt text NOT NULL, status text NOT NULL DEFAULT 'queued'
 CHECK (status IN ('queued','running','succeeded','failed')), attempts int NOT NULL DEFAULT 0,
 created_at timestamptz DEFAULT now(), updated_at timestamptz DEFAULT now(), UNIQUE(user_id, idem_key));
CREATE TABLE ledger(id bigserial PRIMARY KEY, user_id int NOT NULL REFERENCES users, job_id uuid REFERENCES jobs,
 kind text NOT NULL CHECK (kind IN ('grant','reserve','settle','release')), amount int NOT NULL, UNIQUE(job_id, kind));
CREATE UNIQUE INDEX one_outcome ON ledger(job_id) WHERE kind IN ('settle','release');
INSERT INTO users(token_hash) VALUES (encode(sha256(convert_to(:'ta','UTF8')),'hex')), (encode(sha256(convert_to(:'tb','UTF8')),'hex'));
INSERT INTO ledger(user_id,kind,amount) SELECT id,'grant',100 FROM users;
GRANT SELECT ON users TO api;
GRANT SELECT, INSERT ON jobs, ledger TO api;
GRANT SELECT, UPDATE ON jobs TO worker;
GRANT SELECT, INSERT ON ledger TO worker;
GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO api, worker;
ALTER TABLE jobs ENABLE ROW LEVEL SECURITY;
ALTER TABLE ledger ENABLE ROW LEVEL SECURITY;
CREATE POLICY own ON jobs TO api USING (user_id = nullif(current_setting('app.uid',true),'')::int);
CREATE POLICY own_read ON ledger FOR SELECT TO api USING (user_id = nullif(current_setting('app.uid',true),'')::int);
CREATE POLICY reserve_only ON ledger FOR INSERT TO api
 WITH CHECK (user_id = nullif(current_setting('app.uid',true),'')::int AND kind='reserve' AND amount=-1);
CREATE POLICY w ON jobs TO worker USING (true);
CREATE POLICY w ON ledger TO worker USING (true);
SQL
