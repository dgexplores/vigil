CREATE TABLE customers(id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY, token uuid UNIQUE NOT NULL);
CREATE TABLE cases(id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY, account char(10) NOT NULL,
 request uuid NOT NULL, result jsonb NOT NULL, UNIQUE(account,request));
-- The application has no schema or trigger administration privileges.
\getenv lab_secret LAB_SECRET
CREATE ROLE lab_writer LOGIN PASSWORD :'lab_secret';
GRANT SELECT, INSERT ON transactions, vigil_account_locks, customers, cases TO lab_writer;
GRANT UPDATE(token) ON customers TO lab_writer;
GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO lab_writer;
CREATE TABLE reviews(account char(10) NOT NULL, request uuid NOT NULL,
 outcome text NOT NULL CHECK (outcome IN ('confirmed','disputed')), recorded_at timestamptz DEFAULT now(),
 PRIMARY KEY(account,request), FOREIGN KEY(account, request) REFERENCES cases(account, request));
GRANT SELECT, INSERT ON reviews TO lab_writer;
GRANT DELETE ON vigil_account_locks TO lab_writer;
