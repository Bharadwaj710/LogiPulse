-- ============================================================================
-- LOGIPULSE DATA PLATFORM — SCHEMA-LEVEL GRANTS FOR logipulse_user
-- Run connected to logipulse_db as postgres superuser:
-- psql -U postgres -h localhost -d logipulse_db -f scripts/setup_db_user_grants.sql
-- ============================================================================

-- Step 4: Grant schema creation rights (needed to CREATE SCHEMA raw/staging/warehouse)
GRANT CREATE ON DATABASE logipulse_db TO logipulse_user;

-- Step 5: Grant rights on schemas (applied after each schema is created)
-- Raw schema grants
CREATE SCHEMA IF NOT EXISTS raw;
GRANT USAGE, CREATE ON SCHEMA raw TO logipulse_user;
ALTER DEFAULT PRIVILEGES IN SCHEMA raw
    GRANT SELECT, INSERT, UPDATE, DELETE, TRUNCATE ON TABLES TO logipulse_user;

-- Staging schema grants (placeholder for Phase 2)
CREATE SCHEMA IF NOT EXISTS staging;
GRANT USAGE, CREATE ON SCHEMA staging TO logipulse_user;
ALTER DEFAULT PRIVILEGES IN SCHEMA staging
    GRANT SELECT, INSERT, UPDATE, DELETE, TRUNCATE ON TABLES TO logipulse_user;

-- Warehouse schema grants (placeholder for Phase 3)
CREATE SCHEMA IF NOT EXISTS warehouse;
GRANT USAGE, CREATE ON SCHEMA warehouse TO logipulse_user;
ALTER DEFAULT PRIVILEGES IN SCHEMA warehouse
    GRANT SELECT, INSERT, UPDATE, DELETE, TRUNCATE ON TABLES TO logipulse_user;

-- Step 6: Explicitly grant sequence usage (required for IDENTITY/SERIAL columns in Phase 3)
ALTER DEFAULT PRIVILEGES IN SCHEMA warehouse
    GRANT USAGE, SELECT ON SEQUENCES TO logipulse_user;

-- ============================================================================
-- VERIFICATION QUERY — expected output: logipulse_user with no superuser flags
-- ============================================================================
SELECT
    rolname,
    rolsuper,
    rolcreatedb,
    rolcreaterole,
    rolcanlogin,
    rolconnlimit
FROM pg_roles
WHERE rolname = 'logipulse_user';

