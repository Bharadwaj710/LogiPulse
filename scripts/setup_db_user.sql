-- ============================================================================
-- LOGIPULSE DATA PLATFORM — DEDICATED USER SETUP SCRIPT
-- Run once as the postgres superuser to provision a least-privilege application user.
-- Usage: psql -U postgres -h localhost -f scripts/setup_db_user.sql
-- ============================================================================

-- Step 1: Create the target database (idempotent - skip if already exists)
SELECT 'CREATE DATABASE logipulse_db'
WHERE NOT EXISTS (SELECT 1 FROM pg_database WHERE datname = 'logipulse_db')
\gexec

-- Step 2: Create the application role with password
-- Replace 'CHANGE_THIS_PASSWORD' with the same password you put in your .env file.
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'logipulse_user') THEN
        CREATE ROLE logipulse_user WITH
            LOGIN
            NOSUPERUSER
            NOCREATEDB
            NOCREATEROLE
            NOREPLICATION
            CONNECTION LIMIT 10
            PASSWORD 'CHANGE_THIS_PASSWORD';
        RAISE NOTICE 'Role logipulse_user created.';
    ELSE
        RAISE NOTICE 'Role logipulse_user already exists. Skipping creation.';
    END IF;
END
$$;

-- Step 3: Grant connection privilege on the target database
GRANT CONNECT ON DATABASE logipulse_db TO logipulse_user;

-- ============================================================================
-- Run the following block AFTER connecting to logipulse_db:
-- psql -U postgres -h localhost -d logipulse_db -f scripts/setup_db_user_grants.sql
-- ============================================================================

