"""
LogiPulse Database Connection Manager
Provides secure, parameterized connections using SQLAlchemy and psycopg2.
Credentials are read strictly from environment variables (.env).
No secrets are logged or exposed.
"""

import os
import logging
from urllib.parse import quote_plus
from dotenv import load_dotenv
import psycopg2
from psycopg2.extensions import connection as Psycopg2Connection
from sqlalchemy import create_engine, Engine
from sqlalchemy.pool import NullPool

# Load environment variables
load_dotenv()

logger = logging.getLogger(__name__)

def get_db_config() -> dict:
    """Retrieve database configuration from environment variables."""
    host = os.getenv("DB_HOST", "localhost")
    port = os.getenv("DB_PORT", "5432")
    db_name = os.getenv("DB_NAME", "logipulse_db")
    user = os.getenv("DB_USER", "logipulse_user")
    password = os.getenv("DB_PASSWORD", "")
    
    return {
        "host": host,
        "port": port,
        "dbname": db_name,
        "user": user,
        "password": password
    }

def get_masked_url() -> str:
    """Return database URL with password masked for safe logging."""
    cfg = get_db_config()
    return f"postgresql://{cfg['user']}:***@{cfg['host']}:{cfg['port']}/{cfg['dbname']}"

def ensure_database_exists() -> None:
    """
    Connect to the default 'postgres' database to check if the target
    database exists, creating it if necessary.
    """
    cfg = get_db_config()
    if not cfg["password"]:
        return

    try:
        conn = psycopg2.connect(
            host=cfg["host"],
            port=cfg["port"],
            dbname="postgres",
            user=cfg["user"],
            password=cfg["password"]
        )
        conn.autocommit = True
        with conn.cursor() as cur:
            cur.execute("SELECT 1 FROM pg_database WHERE datname = %s;", (cfg["dbname"],))
            exists = cur.fetchone()
            if not exists:
                logger.info("Target database '%s' does not exist. Creating it...", cfg["dbname"])
                cur.execute(f'CREATE DATABASE "{cfg["dbname"]}";')
                logger.info("Target database '%s' created successfully.", cfg["dbname"])
        conn.close()
    except Exception as e:
        logger.warning("Could not auto-verify/create database '%s': %s", cfg["dbname"], e)

def get_db_connection() -> Psycopg2Connection:
    """
    Establish a raw psycopg2 connection to the target database.
    Used for high-speed COPY bulk loading and transactional raw ingestion.
    """
    cfg = get_db_config()
    if not cfg["password"]:
        raise ValueError(
            "Database password not configured in .env. "
            "Please create a .env file based on .env.example with your database credentials."
        )

    try:
        conn = psycopg2.connect(
            host=cfg["host"],
            port=cfg["port"],
            dbname=cfg["dbname"],
            user=cfg["user"],
            password=cfg["password"]
        )
        return conn
    except psycopg2.OperationalError as e:
        if "does not exist" in str(e):
            ensure_database_exists()
            return psycopg2.connect(
                host=cfg["host"],
                port=cfg["port"],
                dbname=cfg["dbname"],
                user=cfg["user"],
                password=cfg["password"]
            )
        logger.error("Failed to connect to PostgreSQL at %s: %s", get_masked_url(), type(e).__name__)
        raise
    except Exception as e:
        logger.error("Failed to connect to PostgreSQL at %s: %s", get_masked_url(), type(e).__name__)
        raise

def get_db_engine() -> Engine:
    """
    Create a SQLAlchemy Engine with NullPool.
    Used for schema inspection and analytical queries.
    """
    cfg = get_db_config()
    if not cfg["password"]:
        raise ValueError(
            "Database password not configured in .env. "
            "Please create a .env file based on .env.example with your database credentials."
        )
    encoded_pw = quote_plus(cfg["password"])
    url = f"postgresql+psycopg2://{cfg['user']}:{encoded_pw}@{cfg['host']}:{cfg['port']}/{cfg['dbname']}"
    return create_engine(url, poolclass=NullPool)

def test_connection() -> bool:
    """Validate database connectivity."""
    try:
        conn = get_db_connection()
        with conn.cursor() as cur:
            cur.execute("SELECT 1;")
            result = cur.fetchone()
        conn.close()
        logger.info("Successfully connected to database: %s", get_masked_url())
        return result == (1,)
    except Exception as e:
        logger.warning("Database connection check failed: %s", e)
        return False
