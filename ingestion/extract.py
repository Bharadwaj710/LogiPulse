"""
LogiPulse Data Extraction Module
Handles reading, chunking, and memory-safe extraction of raw CSV files.
"""

import os
import logging
import pandas as pd
from typing import Dict, Iterator, Optional

logger = logging.getLogger(__name__)

RAW_TABLE_FILE_MAP = {
    "raw.customers": "olist_customers_dataset.csv",
    "raw.orders": "olist_orders_dataset.csv",
    "raw.order_items": "olist_order_items_dataset.csv",
    "raw.products": "olist_products_dataset.csv",
    "raw.payments": "olist_order_payments_dataset.csv",
    "raw.sellers": "olist_sellers_dataset.csv",
    "raw.product_category_translation": "product_category_name_translation.csv"
}

def get_csv_path(raw_dir: str, table_name: str) -> str:
    """Retrieve absolute file path for a raw table name."""
    filename = RAW_TABLE_FILE_MAP.get(table_name)
    if not filename:
        raise ValueError(f"Unknown raw table: {table_name}")
    return os.path.join(raw_dir, filename)

def get_csv_row_count(filepath: str) -> int:
    """Compute exact row count of a CSV file excluding the header."""
    with open(filepath, "r", encoding="utf-8") as f:
        # Count non-empty lines
        return sum(1 for line in f if line.strip()) - 1

def extract_dataframe(filepath: str) -> pd.DataFrame:
    """Load an entire CSV file into a pandas DataFrame."""
    logger.info("Reading dataset into DataFrame: %s", os.path.basename(filepath))
    return pd.read_csv(filepath)

def extract_chunks(filepath: str, chunk_size: int = 25000) -> Iterator[pd.DataFrame]:
    """Memory-safe chunked extraction iterator."""
    logger.info("Yielding chunked DataFrame for: %s (chunk_size=%d)", os.path.basename(filepath), chunk_size)
    for chunk in pd.read_csv(filepath, chunksize=chunk_size):
        yield chunk

