#!/usr/bin/env python3
"""
Test script to verify ClickHouse Cloud connectivity and table existence.
"""
import os
import sys
from pathlib import Path

# Add project root to python path
project_root = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(project_root))

from dotenv import load_dotenv
load_dotenv()

from app.db.clickhouse import get_clickhouse_client, init_clickhouse_schema
from app.config.settings import settings


def main():
    print(f"Connecting to ClickHouse Cloud at {settings.clickhouse_host}...")
    client = get_clickhouse_client()
    
    # 1. Health check SELECT 1
    result = client.query("SELECT 1").result_set
    print(f"✓ ClickHouse SELECT 1 Query Result: {result}")

    # 2. Schema check
    init_clickhouse_schema(client)
    tables = [row[0] for row in client.query("SHOW TABLES").result_set]
    print(f"✓ Tables in ClickHouse database '{settings.clickhouse_database}': {tables}")
    print("✓ ClickHouse Cloud memory layer is ready!")


if __name__ == "__main__":
    main()
