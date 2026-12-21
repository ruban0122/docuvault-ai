"""Runs before any test. Fast tests use the in-memory store, so they must not
connect to Supabase just because DATABASE_URL is in .env. The real-database
tests (test_postgres.py) read TEST_DATABASE_URL instead."""
import os

from dotenv import dotenv_values

os.environ.setdefault("TEST_DATABASE_URL", dotenv_values(".env").get("DATABASE_URL") or "")
os.environ["DATABASE_URL"] = ""  # app.main sees no database and uses MemoryStore
