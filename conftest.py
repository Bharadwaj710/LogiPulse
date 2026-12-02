"""
conftest.py — Add project root to sys.path so pytest can resolve
the ingestion, database, and transformations packages without installation.
"""
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

