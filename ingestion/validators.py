"""
LogiPulse Pre-Ingestion Data Validators
Performs structural, schema, and non-empty checks on source CSV files prior to ingestion.
Strictly distinguishes mandatory primary keys from legitimately nullable attributes.
"""

import os
import logging
import pandas as pd
from typing import Dict, List, Tuple

logger = logging.getLogger(__name__)

EXPECTED_SCHEMAS: Dict[str, Dict[str, List[str]]] = {
    "olist_customers_dataset.csv": {
        "mandatory": ["customer_id", "customer_unique_id", "customer_zip_code_prefix", "customer_city", "customer_state"],
        "nullable": []
    },
    "olist_orders_dataset.csv": {
        "mandatory": ["order_id", "customer_id", "order_status", "order_purchase_timestamp", "order_estimated_delivery_date"],
        "nullable": ["order_approved_at", "order_delivered_carrier_date", "order_delivered_customer_date"]
    },
    "olist_order_items_dataset.csv": {
        "mandatory": ["order_id", "order_item_id", "product_id", "seller_id", "shipping_limit_date", "price", "freight_value"],
        "nullable": []
    },
    "olist_products_dataset.csv": {
        "mandatory": ["product_id"],
        "nullable": [
            "product_category_name", "product_name_lenght", "product_description_lenght",
            "product_photos_qty", "product_weight_g", "product_length_cm",
            "product_height_cm", "product_width_cm"
        ]
    },
    "olist_order_payments_dataset.csv": {
        "mandatory": ["order_id", "payment_sequential", "payment_type", "payment_installments", "payment_value"],
        "nullable": []
    },
    "olist_sellers_dataset.csv": {
        "mandatory": ["seller_id", "seller_zip_code_prefix", "seller_city", "seller_state"],
        "nullable": []
    },
    "product_category_name_translation.csv": {
        "mandatory": ["product_category_name", "product_category_name_english"],
        "nullable": []
    }
}

def validate_source_files(raw_dir: str) -> Tuple[bool, List[str]]:
    """Verify all 7 expected CSV files exist and have non-zero size."""
    errors = []
    if not os.path.exists(raw_dir):
        return False, [f"Raw directory does not exist: {raw_dir}"]
    
    for filename in EXPECTED_SCHEMAS:
        filepath = os.path.join(raw_dir, filename)
        if not os.path.exists(filepath):
            errors.append(f"Missing required file: {filename}")
        elif os.path.getsize(filepath) == 0:
            errors.append(f"Source file is empty (0 bytes): {filename}")
            
    is_valid = len(errors) == 0
    return is_valid, errors

def validate_csv_structure(filepath: str, schema_def: Dict[str, List[str]]) -> Tuple[bool, List[str]]:
    """
    Validate that CSV contains required headers and mandatory fields have no nulls.
    Does NOT fail for missing values in legitimately nullable fields.
    """
    errors = []
    filename = os.path.basename(filepath)
    try:
        # Read small sample to verify headers
        header_df = pd.read_csv(filepath, nrows=5)
        expected_cols = schema_def["mandatory"] + schema_def["nullable"]
        missing_cols = set(expected_cols) - set(header_df.columns)
        if missing_cols:
            errors.append(f"{filename}: Missing required columns: {missing_cols}")
            return False, errors

        # Read dataset to verify mandatory non-null constraints
        df = pd.read_csv(filepath)
        for col in schema_def["mandatory"]:
            null_count = df[col].isna().sum()
            if null_count > 0:
                errors.append(f"{filename}: Mandatory column '{col}' contains {null_count:,} null values!")
                
    except Exception as e:
        errors.append(f"{filename}: Failed to read/validate file: {e}")
        return False, errors

    return len(errors) == 0, errors

def validate_all_datasets(raw_dir: str) -> Tuple[bool, Dict[str, List[str]]]:
    """Execute complete validation suite across all 7 source files."""
    report = {}
    overall_valid = True
    
    files_ok, file_errors = validate_source_files(raw_dir)
    if not files_ok:
        report["file_presence"] = file_errors
        return False, report

    for filename, schema_def in EXPECTED_SCHEMAS.items():
        filepath = os.path.join(raw_dir, filename)
        is_valid, errors = validate_csv_structure(filepath, schema_def)
        if not is_valid:
            overall_valid = False
            report[filename] = errors
        else:
            report[filename] = ["VALID"]

    return overall_valid, report

